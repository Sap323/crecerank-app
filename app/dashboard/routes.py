"""
Dashboard routes: run scan (background), panel data, Ahrefs, raw prompts, evolution.
"""
import logging
from collections import defaultdict
from datetime import datetime, timezone

logger = logging.getLogger(__name__)
from typing import List, Optional, Tuple
import threading

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import desc, func
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from pydantic import BaseModel, Field

from app.database import get_db
from app.auth.routes import get_current_user, get_real_actor_user
from app.auth.service import user_has_any_completed_scan
from app.auth.access import require_active_trial_or_paid
from app.auth.native_client import is_ios_companion, is_native_free_client, max_prompt_slots_for_context
from app.auth.models import User
from app.setup.models import Brand, AnalysisPrompt
from app.dashboard.models import Scan, ScanResult, RawResponse
from app.setup.context import (
    get_active_brand,
    ensure_brand_accessible,
    list_accessible_brands,
    list_variation_strings_for_brand_id,
)
from app.setup.brand_access import (
    ROLE_OWNER,
    brand_role_for_user,
    can_edit_brand_config,
    can_run_scans,
    user_for_plan_limits,
)
from app.dashboard.scan_queue import order_active_scans_query, scan_pending_clause, try_start_next_queued_scan
from app.dashboard.llm_scan_config import (
    cloro_providers_for_brand,
    get_brand_runs_per_llm,
    runs_per_llm_for_scan,
)
from app.dashboard.run_scan import (
    BLOCKING_CANCELLED_BY_ADMIN,
    QUEUE_CANCELLED_BY_ADMIN,
    abandon_stale_in_progress_scans_for_brand,
    analysis_prompt_snapshot_from_brand,
    append_prompt_background_task,
    append_prompts_background_task,
    count_prompt_slots_used_for_dashboard,
    is_brand_append_busy,
    is_brand_prompt_recalc_busy,
    prompts_for_scan_execution,
)
from app.prompt_limits import prompt_text_validation_error
from app.plans import (
    PLAN_ADMIN,
    PLAN_PRUEBA,
    can_export_white_label_analysis_pdf,
    effective_plan,
    is_platform_admin,
    max_prompt_slots_for_user,
    stored_plan,
    user_eligible_for_weekly_auto_scan,
)
from app.audit.service import record_audit_event
from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    ahrefs_placeholder_until_scan,
)
from app.dashboard.dataforseo_client import (
    configured as dataforseo_api_configured,
    read_dataforseo_panel_cache_for_display,
)
from app.dashboard.sources_panel import load_or_build_sources_panel
from app.setup.brand_display import brand_display_name
from app.setup.analysis_provider_pref import get_brand_analysis_providers
from app.dashboard.provider_filter import (
    apply_panel_providers_filter,
    filter_prompts_raw_payload,
    filter_scan_results,
    filter_sources_payload,
    parse_view_providers_query,
    prune_prompts_raw_empty_runs,
    visibility_pct_from_summary_by_provider,
)
from app.dashboard.geo_recommendations import _primary_brand_name, enrich_stored_geo_cache
from app.dashboard.geo_playbook import (
    _citation_sources_from_scan,
    apply_ios_companion_playbook,
    build_playbook_payload,
    cached_dated_playbook,
    digest_run_to_playbook_inputs,
    geo_actionables_done_map,
    geo_actionables_notes_map,
    get_playbook_state,
    slim_dated_playbook_for_storage,
)
from app.dashboard.brand_mention_jev import mention_views_for_responses
from app.dashboard.daily_auto_scan import (
    next_auto_scan_local_label,
    next_auto_scan_utc,
    next_auto_scan_utc_for_brand,
)

router = APIRouter(dependencies=[Depends(require_active_trial_or_paid)])


def _require_brand_owner_role(db: Session, user: User, brand: Brand) -> None:
    if brand_role_for_user(db, user.id, brand.id) != ROLE_OWNER:
        raise HTTPException(
            status_code=403,
            detail="Solo el dueño de la marca puede hacer esto.",
        )


def _require_can_run_scans_role(db: Session, user: User, brand: Brand) -> None:
    r = brand_role_for_user(db, user.id, brand.id)
    if not r or not can_run_scans(r):
        raise HTTPException(
            status_code=403,
            detail="Solo el dueño de la marca o un dueño invitado pueden ejecutar un análisis.",
        )


def _require_brand_editor_role(db: Session, user: User, brand: Brand) -> None:
    r = brand_role_for_user(db, user.id, brand.id)
    if not r or not can_edit_brand_config(r):
        raise HTTPException(status_code=403, detail="No tenés permiso para editar esta marca.")


def _completed_scans_for_selector(
    db: Session,
    brand_id: str,
    *,
    prompt_set: str = "primary",
) -> list[dict]:
    """Solo análisis terminados sin error del set, más recientes primero (dropdown del dashboard)."""
    from app.dashboard.prompt_sets import prompt_set_column_equals

    scans = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, prompt_set),
        )
        .order_by(Scan.started_at.desc())
        .all()
    )
    out: list[dict] = []
    for s in scans:
        sm = s.summary if isinstance(s.summary, dict) else {}
        if sm.get("error"):
            continue
        out.append(
            {
                "scan_id": s.id,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "finished_at": s.finished_at.isoformat() if s.finished_at else None,
                "visibility_pct": s.visibility_pct,
            }
        )
    live = _active_fast_scan(db, brand_id, prompt_set=prompt_set)
    if live and live.id not in {p["scan_id"] for p in out}:
        out.insert(
            0,
            {
                "scan_id": live.id,
                "started_at": live.started_at.isoformat() if live.started_at else None,
                "finished_at": None,
                "visibility_pct": live.visibility_pct,
                "live": True,
            },
        )
    return out


def _panel_schedule_fields(
    plan_user: User,
    db: Optional[Session] = None,
    brand_id: Optional[str] = None,
) -> dict:
    """Próxima ventana del cron semanal (vie/sáb/dom de noche, 01:00 UY, según el shard de la marca)."""
    if not user_eligible_for_weekly_auto_scan(plan_user):
        return {
            "next_auto_scan_at": None,
            "auto_scan_timezone": None,
            "auto_scan_local_time": None,
        }
    if db is not None and brand_id:
        n = next_auto_scan_utc_for_brand(db, brand_id)
    else:
        n = next_auto_scan_utc()
    return {
        "next_auto_scan_at": n.isoformat(),
        "auto_scan_timezone": "America/Montevideo",
        "auto_scan_local_time": next_auto_scan_local_label(),
    }


class RunScanBody(BaseModel):
    brand_id: str
    fast_scan: bool = False
    prompt_set: Optional[str] = None


class AppendPromptBody(BaseModel):
    text: str = ""
    prompt_set: Optional[str] = None


class AppendPromptsBody(BaseModel):
    texts: List[str] = Field(default_factory=list)
    prompt_set: Optional[str] = None


class VisibilityNoteBody(BaseModel):
    scan_id: str
    text: str = ""


class GeoActionableDoneBody(BaseModel):
    check_id: str
    done: bool = True
    brand_id: str = ""


class GeoActionableNoteBody(BaseModel):
    check_id: str
    note: str = ""


def _geo_actionables_done_map(brand: Optional[Brand]) -> dict[str, bool]:
    if not brand:
        return {}
    raw = getattr(brand, "geo_actionables_done", None)
    if not isinstance(raw, dict):
        return {}
    out: dict[str, bool] = {}
    for k, v in raw.items():
        if not k or not isinstance(k, str):
            continue
        if v is True or v == "true" or v == 1:
            out[str(k)[:220]] = True
        elif v is False or v == "false" or v == 0:
            out[str(k)[:220]] = False
    return out


def _geo_actionables_notes_map(brand: Optional[Brand]) -> dict[str, str]:
    if not brand:
        return {}
    raw = getattr(brand, "geo_actionables_notes", None)
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        if v is None or not isinstance(k, str) or not k.strip():
            continue
        s = str(v).strip()
        if s:
            out[k.strip()[:220]] = s[:2000]
    return out


def _visibility_notes_map(brand: Brand) -> dict[str, str]:
    raw = getattr(brand, "visibility_notes", None) or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        if v is None:
            continue
        s = str(v).strip()
        if s:
            out[str(k)] = s[:500]
    return out


def _attach_notes_to_visibility_history(history: list, notes_map: dict[str, str]) -> None:
    for p in history:
        sid = p.get("scan_id")
        p["note"] = notes_map.get(sid) if sid else None


def _upsert_visibility_history_point(
    history: list,
    scan: Scan,
    visibility_pct,
) -> list:
    """Incluye el scan actual en la serie (también fast_scan en curso, sin finished_at)."""
    if visibility_pct is None:
        return list(history or [])
    try:
        vp = round(float(visibility_pct), 1)
    except (TypeError, ValueError):
        return list(history or [])
    hist = [dict(p) for p in (history or [])]
    point = {
        "scan_id": scan.id,
        "started_at": scan.started_at.isoformat() if scan.started_at else None,
        "visibility_pct": vp,
        "note": next((p.get("note") for p in hist if p.get("scan_id") == scan.id), None),
    }
    for i, p in enumerate(hist):
        if p.get("scan_id") == scan.id:
            hist[i] = {**p, **point}
            return hist
    hist.append(point)
    hist.sort(key=lambda p: (p.get("started_at") or "", p["scan_id"]))
    return hist


def _resolve_finished_scan(
    db: Session,
    brand_id: str,
    scan_id: Optional[str],
    *,
    prompt_set: str = "primary",
):
    """Scan elegido del set o, por defecto, el último terminado sin error de ese set."""
    from app.dashboard.prompt_sets import normalize_prompt_set, prompt_set_column_equals

    wanted = normalize_prompt_set(prompt_set)
    scan = None
    if scan_id:
        chosen = (
            db.query(Scan)
            .filter(
                Scan.id == scan_id,
                Scan.brand_id == brand_id,
                Scan.finished_at.isnot(None),
            )
            .first()
        )
        if chosen:
            scan = chosen
    if not scan:
        candidates = (
            db.query(Scan)
            .filter(
                Scan.brand_id == brand_id,
                Scan.finished_at.isnot(None),
                prompt_set_column_equals(Scan.prompt_set, prompt_set),
            )
            .order_by(Scan.started_at.desc())
            .all()
        )
        for cand in candidates:
            sm = cand.summary if isinstance(cand.summary, dict) else {}
            if not sm.get("error"):
                scan = cand
                break
        if not scan and candidates:
            scan = candidates[0]
    return scan


def _active_fast_scan(
    db: Session,
    brand_id: str,
    *,
    prompt_set: str = "primary",
) -> Optional[Scan]:
    from app.dashboard.prompt_sets import prompt_set_column_equals

    return (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand_id,
            Scan.fast_scan.is_(True),
            Scan.finished_at.is_(None),
            Scan.execution_status.in_(("queued", "running", "finalizing")),
            prompt_set_column_equals(Scan.prompt_set, prompt_set),
        )
        .order_by(Scan.started_at.desc())
        .first()
    )


def _resolve_panel_scan(
    db: Session,
    brand_id: str,
    scan_id: Optional[str],
    *,
    prompt_set: str = "primary",
):
    """Scan del set: prioriza fast_scan en curso; un scan_id de otro set se ignora."""
    from app.dashboard.prompt_sets import normalize_prompt_set, prompt_set_of

    wanted = normalize_prompt_set(prompt_set)
    sid = (scan_id or "").strip() or None
    if sid:
        chosen = db.query(Scan).filter(Scan.id == sid, Scan.brand_id == brand_id).first()
        if chosen and prompt_set_of(chosen) == wanted:
            if chosen.finished_at is not None:
                return chosen
            if getattr(chosen, "fast_scan", False) and chosen.finished_at is None:
                return chosen
    live = _active_fast_scan(db, brand_id, prompt_set=wanted)
    if live:
        return live
    return _resolve_finished_scan(db, brand_id, None, prompt_set=wanted)


def _ensure_one_retry_for_latest_failed_scan(db: Session, brand: Brand) -> None:
    """Reintenta una vez el último scan fallido de cada set (primario y secundario)."""
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY

    for prompt_set in (PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY):
        _retry_latest_failed_scan_in_set(db, brand, prompt_set)


def _retry_latest_failed_scan_in_set(db: Session, brand: Brand, prompt_set: str) -> None:
    """Si el último scan de este set terminó con error, encola un solo reintento."""
    from app.dashboard.prompt_sets import prompt_set_column_equals

    latest = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, prompt_set),
        )
        .order_by(Scan.started_at.desc())
        .first()
    )
    if not latest:
        return
    latest_summary = latest.summary if isinstance(latest.summary, dict) else {}
    if not latest_summary.get("error"):
        return
    if latest_summary.get("admin_cancelled"):
        return
    err_txt = str(latest_summary.get("error") or "")
    if err_txt in (QUEUE_CANCELLED_BY_ADMIN, BLOCKING_CANCELLED_BY_ADMIN):
        return
    if latest_summary.get("auto_retry_triggered") or latest_summary.get("auto_retry_attempted"):
        return

    try:
        prompts_for_scan_execution(db, brand, prompt_set=prompt_set)
    except ValueError:
        return

    active = (
        order_active_scans_query(
            db.query(Scan).filter(
                Scan.brand_id == brand.id,
                Scan.finished_at.is_(None),
                scan_pending_clause(),
                prompt_set_column_equals(Scan.prompt_set, prompt_set),
            )
        )
        .first()
    )
    if active:
        return

    retry_scan = Scan(
        brand_id=brand.id,
        brand_url_at_scan=(brand.url or "").strip() or None,
        analysis_prompt_text_at_scan=analysis_prompt_snapshot_from_brand(
            db, brand, prompt_set=prompt_set
        ),
        execution_status="queued",
        summary={"auto_retry_parent_scan_id": latest.id},
        fast_scan=bool(getattr(latest, "fast_scan", False)),
        prompt_set=prompt_set,
    )
    db.add(retry_scan)
    db.flush()
    latest_summary = dict(latest_summary)
    latest_summary["auto_retry_triggered"] = True
    latest_summary["auto_retry_scan_id"] = retry_scan.id
    latest.summary = latest_summary
    flag_modified(latest, "summary")
    db.commit()
    try_start_next_queued_scan()


def _brand_display_name_for_panel(db: Session, brand: Brand, scan: Optional[Scan]) -> str:
    """Nombre para competidores / tooltips / sidebar (delegado a brand_display_name)."""
    return brand_display_name(db, brand, scan)


def _patch_competitors_own_brand_name(competitors: list, display_name: str) -> list:
    if not display_name or not competitors:
        return competitors
    out = []
    for row in competitors:
        if isinstance(row, dict) and row.get("is_own_brand"):
            out.append({**row, "name": display_name})
        else:
            out.append(row)
    return out


def _set_own_competitor_visibility(competitors: list, visibility_pct) -> list:
    out = []
    for row in competitors or []:
        if isinstance(row, dict) and row.get("is_own_brand"):
            out.append({**row, "visibility_pct": visibility_pct})
        else:
            out.append(row)
    return out


def _scan_is_current_prompt_set_view(db: Session, scan: Scan) -> bool:
    """El % del último análisis del set (o uno en curso) sigue el set actual de cada prompt."""
    if scan.finished_at is None:
        return True
    from app.audit.prompt_activity import latest_completed_scan_id
    from app.dashboard.prompt_sets import prompt_set_of

    latest = latest_completed_scan_id(db, scan.brand_id, prompt_set=prompt_set_of(scan))
    return latest == scan.id


def _prompts_pending_in_set(
    db: Session,
    brand: Brand,
    scan: Optional[Scan],
    visible_rows: list,
    prompt_set: str,
) -> list[dict]:
    """
    Prompts del set que este análisis no corrió, pero que sí tienen resultados en otro.
    Sirve para mostrarlos al moverlos de set, sin listar prompts nuevos nunca analizados.
    """
    from app.dashboard.prompt_sets import normalize_prompt_set, prompt_set_of
    from app.setup.models import AnalysisPrompt

    if scan is not None and not _scan_is_current_prompt_set_view(db, scan):
        return []
    wanted = normalize_prompt_set(prompt_set)
    present = {
        str(row.get("prompt_id"))
        for row in (visible_rows or [])
        if isinstance(row, dict) and row.get("prompt_id")
    }
    prompts = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.brand_id == brand.id, AnalysisPrompt.deleted_at.is_(None))
        .order_by(AnalysisPrompt.order)
        .all()
    )
    candidates = [
        p
        for p in prompts
        if (p.text or "").strip() and prompt_set_of(p) == wanted and str(p.id) not in present
    ]
    if not candidates:
        return []
    cand_ids = [p.id for p in candidates]
    q = (
        db.query(ScanResult.prompt_id)
        .join(Scan, Scan.id == ScanResult.scan_id)
        .filter(Scan.brand_id == brand.id, ScanResult.prompt_id.in_(cand_ids))
    )
    if scan is not None:
        q = q.filter(Scan.id != scan.id)
    analyzed = {row[0] for row in q.distinct().all()}
    return [
        {"prompt_id": p.id, "prompt_text": (p.text or "").strip()}
        for p in candidates
        if p.id in analyzed
    ]


def _patch_prompt_rows_own_brand_name(prompt_rows: list, display_name: str) -> list:
    if not display_name or not prompt_rows:
        return prompt_rows
    patched = []
    for pr in prompt_rows:
        if not isinstance(pr, dict):
            patched.append(pr)
            continue
        comps = pr.get("competitors")
        if isinstance(comps, list):
            patched.append({**pr, "competitors": _patch_competitors_own_brand_name(comps, display_name)})
        else:
            patched.append(pr)
    return patched


PROVIDER_ORDER = ("chatgpt", "aioverview", "gemini", "perplexity", "bingaimode", "copilot", "aimode", "claude")


def _normalize_provider(p: str) -> str:
    """
    Unifica aliases (Cloro/legacy) bajo el id usado en UI y tareas.
    """
    if not p or not isinstance(p, str):
        return p if isinstance(p, str) else ""
    s = p.strip().lower()
    if s in ("ai_mode",):
        return "aimode"
    if s in ("bing_aimode", "bing-aimode", "bing_ai_mode", "bingaimode"):
        return "bingaimode"
    if s in ("google", "google_ai_overview", "ai_overview", "aio"):
        return "aioverview"
    return p.strip()


def _latest_completed_scan_id_for_brand(db: Session, brand_id: str) -> Optional[str]:
    return (
        db.query(Scan.id)
        .filter(Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
        .order_by(desc(Scan.started_at))
        .limit(1)
        .scalar()
    )


def _panel_visibility_tuple(db: Session, brand: Brand, scan: Optional[Scan]) -> Tuple[Optional[float], Optional[float], bool]:
    """
    Visibilidad mostrada en el panel vs el análisis mostrado.
    Override manual (plan Admin) solo aplica al último análisis completado; si el usuario elige otro scan en el selector, se ve el % real de ese scan.
    Returns (effective_pct, scan_pct, override_active).
    """
    raw_ov = getattr(brand, "dashboard_visibility_override_pct", None)
    scan_pct: Optional[float] = None
    if scan is not None and scan.visibility_pct is not None:
        try:
            scan_pct = round(float(scan.visibility_pct), 1)
        except (TypeError, ValueError):
            scan_pct = None

    if scan is None:
        if raw_ov is not None:
            try:
                eff = round(float(raw_ov), 1)
                eff = max(0.0, min(100.0, eff))
                return eff, None, True
            except (TypeError, ValueError):
                pass
        return None, None, False

    latest_id = _latest_completed_scan_id_for_brand(db, brand.id)
    use_override = raw_ov is not None and latest_id is not None and scan.id == latest_id
    if use_override:
        try:
            eff = round(float(raw_ov), 1)
            eff = max(0.0, min(100.0, eff))
            return eff, scan_pct, True
        except (TypeError, ValueError):
            pass
    return scan_pct, scan_pct, False


def _distribute_int_across_weights(total: int, weights: list) -> list:
    """Reparte `total` en enteros >=0 proporcional a weights (>=0)."""
    n = len(weights)
    if n == 0:
        return []
    if total <= 0:
        return [0] * n
    w = [max(0, int(x)) for x in weights]
    s = sum(w)
    if s <= 0:
        base, rem = divmod(total, n)
        return [base + (1 if i < rem else 0) for i in range(n)]
    raw = [total * wi / s for wi in w]
    floors = [int(x) for x in raw]
    rem = total - sum(floors)
    order = sorted(range(n), key=lambda i: raw[i] - floors[i], reverse=True)
    for k in range(rem):
        floors[order[k % n]] += 1
    return floors


def _synthetic_avg_position_for_target_pct(target_pct: float) -> float:
    """Mayor visibilidad → posición más baja (mejor) en listas tipo ranking."""
    return round(max(1.0, min(10.0, 10.0 - (target_pct / 100.0) * 8.5)), 1)


def _coerce_panel_for_visibility_override(
    summary_out: Optional[dict],
    prompt_rows: list,
    competitors: list,
    providers: list,
    target_pct: float,
    scan_pct: Optional[float],
    expected_providers: list,
    runs_per_llm: int,
) -> tuple:
    """
    Ajusta summary (by_provider, tarjetas), filas por prompt y competidor propio
    para alinear métricas con el % de visibilidad forzado (plan Admin).
    """
    out_sum = dict(summary_out) if isinstance(summary_out, dict) else {}
    syn_pos = _synthetic_avg_position_for_target_pct(target_pct)

    bp = out_sum.get("by_provider")
    if not isinstance(bp, dict) or not bp:
        bp = {p: {"mentioned": 0, "total": runs_per_llm} for p in providers}
    else:
        bp = {k: dict(v) if isinstance(v, dict) else {"mentioned": 0, "total": 0} for k, v in bp.items()}
    for ep in providers:
        if ep not in bp:
            bp[ep] = {"mentioned": 0, "total": runs_per_llm}

    keys = _sorted_providers(bp.keys())
    totals = [int(bp[k].get("total") or 0) for k in keys]
    mentions = [int(bp[k].get("mentioned") or 0) for k in keys]
    total_queries = int(out_sum.get("total_queries") or 0) or sum(totals)
    if total_queries <= 0:
        total_queries = max(1, sum(totals))

    target_mentions = max(0, min(total_queries, int(round(target_pct / 100.0 * total_queries))))
    if sum(mentions) > 0:
        new_mentions = _distribute_int_across_weights(target_mentions, mentions)
    else:
        new_mentions = _distribute_int_across_weights(target_mentions, [1] * len(keys))

    new_bp = {}
    for i, k in enumerate(keys):
        tot = totals[i] if i < len(totals) else int(bp[k].get("total") or runs_per_llm)
        if tot <= 0:
            tot = runs_per_llm
        m = new_mentions[i] if i < len(new_mentions) else 0
        new_bp[k] = {"mentioned": min(tot, max(0, m)), "total": tot}

    out_sum["by_provider"] = new_bp
    out_sum["mentions_count"] = target_mentions
    out_sum["total_queries"] = total_queries
    out_sum["avg_position"] = syn_pos

    tp = int(out_sum.get("total_prompts") or 0) or len(prompt_rows)
    if tp > 0:
        out_sum["total_prompts"] = tp
        out_sum["prompts_with_mention"] = max(0, min(tp, int(round(target_pct / 100.0 * tp))))

    tq = total_queries
    sources_syn = max(0, min(999, int(round(target_pct / 100.0 * max(8, tq) * 0.22))))

    factor = None
    if scan_pct is not None and float(scan_pct) > 0:
        factor = float(target_pct) / float(scan_pct)

    new_rows = []
    for row in prompt_rows:
        if not isinstance(row, dict):
            continue
        cells_in = row.get("cells") or {}
        new_cells = {}
        for p, cell in cells_in.items():
            if not isinstance(cell, dict):
                continue
            total = int(cell.get("total") or 0)
            mc = int(cell.get("mentioned_count") or 0)
            if factor is not None:
                nmc = min(total, max(0, int(round(mc * factor))))
            else:
                nmc = min(total, max(0, int(round(total * target_pct / 100.0))))
            new_cells[p] = {
                **cell,
                "mentioned_count": nmc,
            }
        row_total = sum(int((new_cells[c].get("total") or 0)) for c in new_cells)
        row_m = sum(int((new_cells[c].get("mentioned_count") or 0)) for c in new_cells)
        new_vis = round(100.0 * row_m / row_total, 1) if row_total else round(target_pct, 1)
        new_rows.append(
            {
                **row,
                "cells": new_cells,
                "visibility_pct": new_vis,
                "avg_position": syn_pos,
            }
        )

    new_comp = []
    for row in competitors:
        if isinstance(row, dict) and row.get("is_own_brand"):
            new_comp.append({**row, "visibility_pct": target_pct, "avg_position": syn_pos})
        else:
            new_comp.append(dict(row) if isinstance(row, dict) else row)

    return out_sum, new_rows, new_comp, sources_syn


def _merge_by_provider_counts(by_raw: dict) -> dict:
    """Suma menciones/totales si había claves duplicadas o aliases antes de normalizar."""
    out: dict = {}
    for k, v in (by_raw or {}).items():
        if not isinstance(v, dict):
            continue
        nk = _normalize_provider(str(k))
        if nk not in out:
            out[nk] = {"mentioned": 0, "total": 0}
        try:
            out[nk]["mentioned"] += int(v.get("mentioned") or 0)
        except (TypeError, ValueError):
            pass
        try:
            out[nk]["total"] += int(v.get("total") or 0)
        except (TypeError, ValueError):
            pass
    return out


def _sorted_providers(providers_iterable):
    normalized = [_normalize_provider(p) for p in providers_iterable]
    return sorted(
        {x for x in normalized if x},
        key=lambda p: (PROVIDER_ORDER.index(p) if p in PROVIDER_ORDER else 99, p),
    )


def _aggregate_prompt_visibility_from_scan_results(rows: list) -> dict:
    """
    Misma lógica que una fila de results_by_prompt en get_panel, para un solo prompt en un scan.
    rows: lista de ScanResult con el mismo scan_id y prompt_id.
    """
    if not rows:
        return {"visibility_pct": None, "avg_position": None, "row_mentioned": 0, "row_total": 0}
    by_p: dict = defaultdict(lambda: {"mentioned": [], "position": None})
    for r in rows:
        p = _normalize_provider(r.provider)
        by_p[p]["mentioned"].append(r.brand_mentioned)
        if r.brand_mentioned and r.position and (
            by_p[p]["position"] is None or r.position < by_p[p]["position"]
        ):
            by_p[p]["position"] = r.position
    providers = _sorted_providers(by_p.keys())
    row_mentioned = 0
    row_total = 0
    positions_for_avg: list = []
    for p in providers:
        m = by_p[p]["mentioned"]
        pos = by_p[p]["position"]
        total = len(m)
        mentioned_count = sum(1 for x in m if x)
        row_mentioned += mentioned_count
        row_total += total
        if pos is not None:
            positions_for_avg.append(pos)
    visibility_pct = round(100.0 * row_mentioned / row_total, 1) if row_total else None
    avg_pos = None
    if positions_for_avg:
        avg_pos = round(sum(positions_for_avg) / len(positions_for_avg), 1)
    return {
        "visibility_pct": visibility_pct,
        "avg_position": avg_pos,
        "row_mentioned": row_mentioned,
        "row_total": row_total,
    }


def _prompt_visibility_map_for_scan(db: Session, scan: Scan) -> dict:
    """Mapa prompt_id → visibility_pct para un scan terminado."""
    results = db.query(ScanResult).filter(ScanResult.scan_id == scan.id).all()
    if not results:
        return {}
    by_prompt: dict = defaultdict(list)
    for r in results:
        by_prompt[r.prompt_id].append(r)
    out: dict = {}
    for pid, rows in by_prompt.items():
        vp = _aggregate_prompt_visibility_from_scan_results(rows).get("visibility_pct")
        if vp is not None:
            out[str(pid)] = float(vp)
    return out


def _visibility_change_vs_previous(
    current_pct: Optional[float],
    previous_pct: Optional[float],
) -> tuple[Optional[float], Optional[str]]:
    """Delta en puntos porcentuales vs informe anterior (ej. +12.5, -3.0)."""
    if current_pct is None or previous_pct is None:
        return None, None
    try:
        diff = round(float(current_pct) - float(previous_pct), 1)
    except (TypeError, ValueError):
        return None, None
    label = f"+{diff}%" if diff > 0 else f"{diff}%"
    return diff, label


def _competitors_for_prompt_row(
    brand: Brand,
    visibility_pct: Optional[float],
    avg_position: Optional[float],
    others_from_summary: Optional[list],
    brand_domain_rating: Optional[float],
    own_brand_name: Optional[str] = None,
) -> list:
    """Fila propia + competidores extraídos solo para ese prompt (summary.competitors_by_prompt)."""
    own_row = {
        "name": (own_brand_name or "").strip() or _primary_brand_name(brand),
        "visibility_pct": visibility_pct,
        "avg_position": avg_position,
        "is_own_brand": True,
        "domain_rating": brand_domain_rating,
    }
    others = [dict(x) for x in (others_from_summary or []) if isinstance(x, dict)]
    # Dominios vienen del último análisis (extract + enrich en scan); no re-enriquecer aquí (evita N× OpenAI/DB por prompt).
    return [own_row, *others]


def _norm_url_evolution(u: Optional[str]) -> str:
    u = (u or "").strip().lower().rstrip("/")
    if u.startswith("http://"):
        u = "https://" + u[7:]
    return u


def _norm_prompt_snapshot_key(s: Optional[str]) -> str:
    if not s:
        return ""
    parts = s.split("||")
    return "||".join(" ".join(part.split()) for part in parts)


def _scan_url_and_prompt_keys(scan: Scan) -> tuple[str, str]:
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    url = (getattr(scan, "brand_url_at_scan", None) or sm.get("brand_url") or "").strip()
    prompt = (
        getattr(scan, "analysis_prompt_text_at_scan", None) or sm.get("analysis_prompt_text_at_scan") or ""
    ).strip()
    return _norm_url_evolution(url), _norm_prompt_snapshot_key(prompt or None)


def _build_visibility_history_for_brand(
    db: Session,
    brand: Brand,
    *,
    prompt_set: str = "primary",
) -> list[dict]:
    """
    Puntos (fecha + visibilidad) de análisis completados para esta marca con la misma URL de sitio
    (normalizada) que la marca actual. No exige que el snapshot de prompts coincida con el de hoy:
    si borrás o cambiás prompts, la serie sigue mostrando todos los análisis previos; solo el o los
    scans recalculados actualizan su % en BD.
    """
    from app.dashboard.prompt_sets import prompt_set_column_equals

    cur_url = _norm_url_evolution(brand.url or "")
    if not cur_url:
        return []

    scans = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            Scan.finished_at.isnot(None),
            Scan.visibility_pct.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, prompt_set),
        )
        .order_by(Scan.started_at.asc())
        .all()
    )
    out: list[dict] = []
    for s in scans:
        sm = s.summary if isinstance(s.summary, dict) else {}
        if sm.get("error"):
            continue
        su, _ = _scan_url_and_prompt_keys(s)
        if su != cur_url:
            continue
        try:
            vp = round(float(s.visibility_pct), 1)
        except (TypeError, ValueError):
            continue
        out.append(
            {
                "scan_id": s.id,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "visibility_pct": vp,
            }
        )
    return out


@router.get("/scan-settings")
def get_scan_settings(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        plan = effective_plan(user)
        return {
            "scan_max_prompts": max_prompt_slots_for_context(request, user),
            "plan": plan,
        }
    plan_user = user_for_plan_limits(db, user, brand)
    plan = effective_plan(plan_user)
    return {
        "scan_max_prompts": max_prompt_slots_for_context(request, plan_user),
        "plan": plan,
    }


@router.get("/scan-running")
def get_scan_running(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Ligero: indica si hay un análisis en curso en cualquier marca del usuario (sidebar al cambiar de marca)."""
    accessible = list_accessible_brands(db, user.id)
    brands = [x.brand for x in accessible]
    ab = get_active_brand(db, user)
    prompt_recalc_busy = is_brand_prompt_recalc_busy(ab.id) if ab else False
    if not brands:
        return {
            "scan_running": False,
            "scan_running_id": None,
            "scan_running_brand_id": None,
            "scan_running_brand_url": None,
            "prompt_recalc_busy": prompt_recalc_busy,
        }
    brand_ids = [b.id for b in brands]
    for b in brands:
        try:
            abandon_stale_in_progress_scans_for_brand(db, b.id)
        except Exception:
            logger.exception("abandon_stale (scan-running) falló brand_id=%s", b.id)
            try:
                db.rollback()
            except Exception:
                pass
    scan_running = order_active_scans_query(
        db.query(Scan).filter(
            Scan.brand_id.in_(brand_ids),
            Scan.finished_at.is_(None),
            scan_pending_clause(),
        )
    ).first()
    if not scan_running:
        return {
            "scan_running": False,
            "scan_running_id": None,
            "scan_running_brand_id": None,
            "scan_running_brand_url": None,
            "prompt_recalc_busy": prompt_recalc_busy,
        }
    row = db.query(Brand).filter(Brand.id == scan_running.brand_id).first()
    burl = (row.url or "").strip() if row else ""
    return {
        "scan_running": True,
        "scan_running_id": scan_running.id,
        "scan_running_brand_id": scan_running.brand_id,
        "scan_running_brand_url": burl,
        "prompt_recalc_busy": prompt_recalc_busy,
    }


@router.get("/simple-summary")
def get_dashboard_simple_summary(
    scan_id: Optional[str] = Query(None),
    regenerate: bool = Query(False, description="Regenera el texto aunque exista en caché del análisis"),
    lang: Optional[str] = Query(None, description="Idioma de la UI: es | en | pt"),
    prompt_set: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Resumen general del análisis en lenguaje sencillo (misma lógica que admin testing)."""
    from app.dashboard.ai_visibility_lead import build_ai_visibility_lead_for_scan
    from app.dashboard.prompt_sets import prompt_set_for_request

    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No hay marca configurada")
    sid = scan_id.strip() if scan_id and str(scan_id).strip() else None
    # Llamadas directas (MCP) pasan str|None. El default de FastAPI es un Query.
    raw_set = prompt_set if isinstance(prompt_set, str) or prompt_set is None else None
    view_prompt_set = prompt_set_for_request(user, raw_set)
    scan = _resolve_finished_scan(db, brand.id, sid, prompt_set=view_prompt_set)
    if not scan:
        raise HTTPException(
            status_code=404,
            detail="No hay un análisis completado. Ejecuta un análisis primero.",
        )
    out = build_ai_visibility_lead_for_scan(
        db,
        brand,
        scan,
        regenerate=regenerate,
        persist=True,
        lang=lang or "es",
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "No se pudo generar el resumen")
    return {
        "paragraph": out.get("paragraph") or "",
        "cached": bool(out.get("cached")),
        "scan_id": scan.id,
        "lang": out.get("lang") or "es",
        "prompt_set": view_prompt_set,
    }


@router.get("/geo-recommendations")
def get_geo_recommendations(
    scan_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    db.refresh(brand)
    done_map = _geo_actionables_done_map(brand)
    sid = scan_id.strip() if scan_id and str(scan_id).strip() else None
    scan = _resolve_finished_scan(db, brand.id, sid)
    cached = getattr(scan, "geo_recommendations_cache", None) if scan else None
    notes_map = _geo_actionables_notes_map(brand)
    scans_sel = _completed_scans_for_selector(db, brand.id)
    resolved_id = scan.id if scan else None
    if isinstance(cached, dict):
        return {
            **enrich_stored_geo_cache(cached),
            "geo_actionables_done": done_map,
            "geo_actionables_notes": notes_map,
            "completed_scans_select": scans_sel,
            "geo_resolved_scan_id": resolved_id,
        }
    return {
        "url": brand.url or "",
        "domain": "",
        "brand_name_used": None,
        "dataforseo_configured": dataforseo_api_configured(),
        "checks": [],
        "geo_pending": True,
        "message": "Las recomendaciones GEO se arman cuando generás accionables a mano.",
        "geo_actionables_done": done_map,
        "geo_actionables_notes": notes_map,
        "completed_scans_select": scans_sel,
        "geo_resolved_scan_id": resolved_id,
        "audit_summary": {"pillars": [], "overall": 0},
        "ai_crawler_access": [],
    }


@router.get("/geo-playbook")
def get_geo_playbook(
    request: Request,
    brand_id: str = Query("", max_length=64),
    scan_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Programa playbook GEO por fechas, armado a mano desde el digest de oportunidades."""
    return _dated_playbook_for_user(request, db, user, brand_id=brand_id, scan_id=scan_id)


@router.post("/geo-playbook/generate")
def generate_geo_playbook(
    request: Request,
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Genera (o regenera) el plan por fechas a partir del último digest GEO."""
    brand = _playbook_brand(db, user, brand_id)
    from app.dashboard import geo_digest_service as digest_svc

    latest = digest_svc.for_user_payload(digest_svc.latest_run(db, brand))
    if not latest or latest.get("status") != digest_svc.STATUS_DONE:
        raise HTTPException(status_code=400, detail="Generá primero las oportunidades GEO")
    geo_cache, content_plan = digest_run_to_playbook_inputs(latest)
    state = get_playbook_state(brand)
    state["digest_source"] = {
        "run_id": latest.get("id"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "geo_cache": geo_cache,
        "content_plan": content_plan,
    }
    brand.geo_playbook_state = state
    flag_modified(brand, "geo_playbook_state")
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return _dated_playbook_for_user(request, db, user, brand_id=str(brand.id), scan_id=None, rebuild=True)


def materialize_dated_playbook(db: Session, brand: Brand, latest: Optional[dict] = None) -> None:
    """Arma y guarda el plan por fechas a partir de un digest ya generado (botón de accionables)."""
    from app.dashboard import geo_digest_service as digest_svc

    payload = latest if isinstance(latest, dict) else digest_svc.for_user_payload(digest_svc.latest_run(db, brand))
    payload = digest_svc.for_user_payload(payload) if isinstance(payload, dict) else None
    if not isinstance(payload, dict) or not payload.get("items"):
        return
    owner = db.query(User).filter(User.id == brand.user_id).first()
    if not owner:
        return
    geo_cache, content_plan = digest_run_to_playbook_inputs(payload)
    state = get_playbook_state(brand)
    state["digest_source"] = {
        "run_id": payload.get("id"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "geo_cache": geo_cache,
        "content_plan": content_plan,
    }
    brand.geo_playbook_state = state
    flag_modified(brand, "geo_playbook_state")
    db.add(brand)
    db.commit()
    db.refresh(brand)
    _dated_playbook_for_user(None, db, owner, brand_id=str(brand.id), scan_id=None, rebuild=True)


def _playbook_brand(db: Session, user: User, brand_id: str) -> Brand:
    bid = (brand_id or "").strip()
    brand = ensure_brand_accessible(db, user.id, bid) if bid else get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    db.refresh(brand)
    return brand


def _dated_playbook_for_user(
    request: Request,
    db: Session,
    user: User,
    *,
    brand_id: str,
    scan_id: Optional[str],
    rebuild: bool = False,
) -> dict:
    brand = _playbook_brand(db, user, brand_id)
    sid = scan_id.strip() if scan_id and str(scan_id).strip() else None
    scan = _resolve_finished_scan(db, brand.id, sid)

    plan_user = user_for_plan_limits(db, user, brand)
    access = "trial" if effective_plan(plan_user) == PLAN_PRUEBA else "paid"
    done_map = geo_actionables_done_map(brand)
    notes_map = geo_actionables_notes_map(brand)
    state = get_playbook_state(brand)
    digest_source = state.get("digest_source") if isinstance(state.get("digest_source"), dict) else None

    from app.dashboard import geo_digest_service as digest_svc

    if not rebuild and digest_source:
        cached = cached_dated_playbook(state, done_map=done_map, notes_map=notes_map, access=access)
        if cached is not None:
            cached["digest_run_id"] = digest_source.get("run_id")
            cached["has_scan"] = scan is not None
            cached["has_geo_cache"] = isinstance(digest_source.get("geo_cache"), dict) and bool(
                (digest_source.get("geo_cache") or {}).get("checks")
            )
            cached["has_content_plan"] = isinstance(digest_source.get("content_plan"), dict) and bool(
                (digest_source.get("content_plan") or {}).get("ideas")
            )
            if is_ios_companion(request):
                cached = apply_ios_companion_playbook(cached)
            return cached

    has_digest = digest_svc.brand_has_done_digest(db, brand)

    vis_pct: Optional[float] = None
    if scan is not None and scan.visibility_pct is not None:
        try:
            vis_pct = round(float(scan.visibility_pct), 1)
        except (TypeError, ValueError):
            vis_pct = None

    dr_val: Optional[float] = None
    cache = getattr(brand, "ahrefs_cache", None)
    if isinstance(cache, dict) and cache.get("domain_rating") is not None:
        try:
            dr_val = round(float(cache["domain_rating"]), 1)
        except (TypeError, ValueError):
            dr_val = None

    from app.dashboard.ahrefs_client import domain_from_brand_url

    citation_sources = _citation_sources_from_scan(scan)
    brand_domain = domain_from_brand_url(getattr(brand, "url", "") or "") or ""

    if not digest_source or not isinstance(digest_source.get("geo_cache"), dict):
        empty = {
            "months": [],
            "needs_generate": True,
            "has_digest": has_digest,
            "digest_run_id": None,
            "simulate_access": access,
            "geo_actionables_done": done_map,
            "geo_actionables_notes": notes_map,
            "warnings": [],
            "learn_by_task_type": {},
            "has_scan": scan is not None,
            "has_geo_cache": False,
            "has_content_plan": False,
        }
        if is_ios_companion(request):
            empty = apply_ios_companion_playbook(empty)
        return empty

    latest = digest_svc.for_user_payload(digest_svc.latest_run(db, brand))
    if latest and latest.get("status") == digest_svc.STATUS_DONE:
        remapped_geo, remapped_plan = digest_run_to_playbook_inputs(latest)
        digest_source["run_id"] = latest.get("id")
        digest_source["geo_cache"] = remapped_geo
        digest_source["content_plan"] = remapped_plan
        state["digest_source"] = digest_source

    geo_cache = digest_source.get("geo_cache")
    content_plan = digest_source.get("content_plan")
    payload = build_playbook_payload(
        brand_id=str(brand.id),
        scan_id=str(scan.id) if scan else None,
        geo_cache=geo_cache if isinstance(geo_cache, dict) else None,
        content_plan=content_plan if isinstance(content_plan, dict) else None,
        done_map=done_map,
        notes_map=notes_map,
        access=access,
        playbook_state=state,
        admin_preview=False,
        brand=brand,
        persist_state=True,
        db=db,
        visibility_pct=vis_pct,
        domain_rating=dr_val,
        citation_sources=citation_sources,
        brand_domain=brand_domain,
    )
    payload["needs_generate"] = False
    payload["has_digest"] = has_digest
    payload["digest_run_id"] = digest_source.get("run_id")
    payload["has_scan"] = scan is not None
    payload["has_geo_cache"] = isinstance(geo_cache, dict) and bool(geo_cache.get("checks"))
    payload["has_content_plan"] = isinstance(content_plan, dict) and bool(content_plan.get("ideas"))
    payload["warnings"] = []

    state = get_playbook_state(brand)
    src = state.get("digest_source") if isinstance(state.get("digest_source"), dict) else None
    if isinstance(src, dict):
        src["dated_payload"] = slim_dated_playbook_for_storage(payload)
        state["digest_source"] = src
        brand.geo_playbook_state = state
        flag_modified(brand, "geo_playbook_state")
        db.add(brand)
        db.commit()

    if is_ios_companion(request):
        payload = apply_ios_companion_playbook(payload)
    return payload


@router.get("/playbook-content-brief")
def get_playbook_content_brief_route(
    brand_id: str = Query("", max_length=64),
    task_id: str = Query("", max_length=200),
    channel: str = Query("", max_length=40),
    fortnight_id: str = Query("", max_length=40),
    playbook_slot: str = Query("", max_length=40),
    fortnight_title: str = Query("", max_length=200),
    regenerate: bool = Query(False),
    idea_context: str = Query("", max_length=12000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Brief de contenido del playbook para la marca accesible del usuario."""
    import json

    brand = _resolve_brand_for_geo_actionable(db, user, brand_id)
    ctx: Optional[dict] = None
    raw_ctx = (idea_context or "").strip()
    if raw_ctx:
        try:
            parsed = json.loads(raw_ctx)
            if isinstance(parsed, dict):
                ctx = parsed
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="idea_context debe ser JSON válido")
    from app.dashboard.playbook_content_brief import get_playbook_content_brief

    out = get_playbook_content_brief(
        db,
        brand=brand,
        task_id=task_id,
        channel=channel,
        fortnight_id=fortnight_id,
        playbook_slot=playbook_slot,
        idea_context=ctx,
        fortnight_title=fortnight_title,
        regenerate=regenerate,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "Error al generar brief")
    return out


@router.get("/playbook-reddit-thread")
def get_playbook_reddit_thread_route(
    brand_id: str = Query("", max_length=64),
    task_id: str = Query("", max_length=200),
    idea_context: str = Query("", max_length=12000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Resuelve lazy el hilo Reddit recomendado para una tarea del playbook."""
    import json

    from app.dashboard.geo_playbook import citation_sources_for_brand
    from app.dashboard.playbook_content_brief import resolve_playbook_reddit_thread

    brand = _resolve_brand_for_geo_actionable(db, user, brand_id)
    citation_sources = citation_sources_for_brand(db, str(brand.id))
    ctx: Optional[dict] = None
    raw_ctx = (idea_context or "").strip()
    if raw_ctx:
        try:
            parsed = json.loads(raw_ctx)
            if isinstance(parsed, dict):
                ctx = parsed
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="idea_context debe ser JSON válido")
    out = resolve_playbook_reddit_thread(db, brand, task_id=task_id, idea=ctx, citation_sources=citation_sources)
    if not out.get("ok"):
        raise HTTPException(status_code=404, detail=out.get("error") or "Hilo no encontrado")
    return out


def _resolve_brand_for_geo_actionable(db: Session, user: User, brand_id: str = "") -> Brand:
    bid = (brand_id or "").strip()
    if bid:
        brand = ensure_brand_accessible(db, user.id, bid)
        if not brand:
            raise HTTPException(status_code=404, detail="Marca no encontrada")
    else:
        brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    return brand


@router.put("/geo-actionable-done")
def put_geo_actionable_done(
    body: GeoActionableDoneBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = _resolve_brand_for_geo_actionable(db, user, body.brand_id)
    _require_brand_editor_role(db, user, brand)
    cid = (body.check_id or "").strip()
    if not cid or len(cid) > 220:
        raise HTTPException(status_code=400, detail="check_id inválido")
    base = dict(brand.geo_actionables_done) if isinstance(brand.geo_actionables_done, dict) else {}
    if body.done:
        base[cid] = True
    else:
        base[cid] = False
    brand.geo_actionables_done = base
    flag_modified(brand, "geo_actionables_done")
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return {"geo_actionables_done": _geo_actionables_done_map(brand)}


@router.post("/geo-actionable-done")
def post_geo_actionable_done(
    body: GeoActionableDoneBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Igual que PUT; algunos proxies bloquean PUT desde el navegador."""
    return put_geo_actionable_done(body, db, user)


@router.put("/geo-actionable-note")
def put_geo_actionable_note(
    body: GeoActionableNoteBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    _require_brand_editor_role(db, user, brand)
    cid = (body.check_id or "").strip()
    if not cid or len(cid) > 220:
        raise HTTPException(status_code=400, detail="check_id inválido")
    note = (body.note or "").strip()
    base = dict(brand.geo_actionables_notes) if isinstance(brand.geo_actionables_notes, dict) else {}
    if not note:
        base.pop(cid, None)
    else:
        base[cid] = note[:2000]
    brand.geo_actionables_notes = base
    flag_modified(brand, "geo_actionables_notes")
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return {"geo_actionables_notes": _geo_actionables_notes_map(brand)}


@router.post("/geo-actionable-note")
def post_geo_actionable_note(
    body: GeoActionableNoteBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return put_geo_actionable_note(body, db, user)


@router.post("/run")
def execute_analysis(
    body: RunScanBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    real: User = Depends(get_real_actor_user),
):
    from app.dashboard.enqueue_scan import enqueue_brand_analysis_sets, enqueue_brand_scan
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, PROMPT_SET_SECONDARY, prompt_set_for_request, prompt_set_of

    brand = db.query(Brand).filter(Brand.id == body.brand_id).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Brand not found")
    native_free = is_native_free_client(request)
    if body.prompt_set:
        scans = [
            enqueue_brand_scan(
                db,
                user=user,
                real=real,
                brand=brand,
                native_free=native_free,
                fast_scan=True,
                prompt_set=prompt_set_for_request(user, body.prompt_set),
            )
        ]
    else:
        scans = enqueue_brand_analysis_sets(
            db,
            user=user,
            real=real,
            brand=brand,
            native_free=native_free,
            fast_scan=True,
        )
    try_start_next_queued_scan()
    for queued in scans:
        db.refresh(queued)
    scan = next((s for s in scans if prompt_set_of(s) == PROMPT_SET_PRIMARY), scans[0])
    secondary = next((s for s in scans if prompt_set_of(s) == PROMPT_SET_SECONDARY), None)
    owner_plan_user = user_for_plan_limits(db, user, brand)
    return {
        "scan_id": scan.id,
        "secondary_scan_id": secondary.id if secondary else None,
        "scan_ids": [s.id for s in scans],
        "status": scan.execution_status or "queued",
        "fast_scan": bool(getattr(scan, "fast_scan", False)),
        "message": "Análisis iniciado. Podés cerrar esta ventana; te avisamos por correo al terminar.",
        "scan_max_prompts": max_prompt_slots_for_context(request, owner_plan_user),
    }


def _append_prompts_unlimited(plan_user: User) -> bool:
    """Plan admin no tiene tope de prompts (el scan ya corre todos los incluidos)."""
    return effective_plan(plan_user) == PLAN_ADMIN


def _allocate_append_prompt_slot(
    db: Session,
    brand: Brand,
    user: User,
    text: str,
    max_slots: int,
    *,
    prompt_set: str = "primary",
    unlimited: bool = False,
) -> Tuple[AnalysisPrompt, str, Optional[str]]:
    """
    Crea o rellena una fila AnalysisPrompt para el flujo append. No hace commit.
    Devuelve (prompt, slot_reuse, admin_excluded_prev_text).
    """
    from app.dashboard.prompt_sets import normalize_prompt_set, prompt_set_column_equals

    del user
    wanted = normalize_prompt_set(prompt_set)
    slot_reuse = "new"
    admin_excluded_prev_text: Optional[str] = None

    empty_filters = (
        AnalysisPrompt.brand_id == brand.id,
        AnalysisPrompt.deleted_at.is_(None),
        func.trim(AnalysisPrompt.text) == "",
    )
    empty_slot = (
        db.query(AnalysisPrompt)
        .filter(*empty_filters, prompt_set_column_equals(AnalysisPrompt.prompt_set, wanted))
        .order_by(AnalysisPrompt.order.asc())
        .first()
    )
    if not empty_slot:
        # Las filas vacías del otro set (el setup rellena hasta el tope) no son cupo usado.
        empty_slot = (
            db.query(AnalysisPrompt)
            .filter(*empty_filters)
            .order_by(AnalysisPrompt.order.asc())
            .first()
        )
    if empty_slot:
        empty_slot.text = text
        empty_slot.included_in_scan = True
        empty_slot.prompt_set = wanted
        db.add(empty_slot)
        prompt = empty_slot
        slot_reuse = "empty"
    else:
        excluded_slot = (
            db.query(AnalysisPrompt)
            .filter(
                AnalysisPrompt.brand_id == brand.id,
                AnalysisPrompt.deleted_at.is_(None),
                AnalysisPrompt.included_in_scan.is_(False),
                func.trim(AnalysisPrompt.text) != "",
                prompt_set_column_equals(AnalysisPrompt.prompt_set, wanted),
            )
            .order_by(AnalysisPrompt.order.asc())
            .first()
        )
        if excluded_slot:
            admin_excluded_prev_text = excluded_slot.text
            excluded_slot.text = text
            excluded_slot.included_in_scan = True
            excluded_slot.prompt_set = wanted
            db.add(excluded_slot)
            prompt = excluded_slot
            slot_reuse = "admin_excluded"
        else:
            total_rows = (
                db.query(AnalysisPrompt)
                .filter(AnalysisPrompt.brand_id == brand.id, AnalysisPrompt.deleted_at.is_(None))
                .count()
            )
            if not unlimited and total_rows >= max_slots:
                raise HTTPException(
                    status_code=400,
                    detail="No hay cupo libre para otro prompt en esta marca.",
                )
            next_order_row = (
                db.query(func.max(AnalysisPrompt.order)).filter(AnalysisPrompt.brand_id == brand.id).scalar()
            )
            next_order = int(next_order_row) + 1 if next_order_row is not None else 0
            prompt = AnalysisPrompt(
                brand_id=brand.id,
                text=text,
                order=next_order,
                included_in_scan=True,
                prompt_set=wanted,
            )
            db.add(prompt)
            slot_reuse = "new"
    return prompt, slot_reuse, admin_excluded_prev_text


_APPEND_PROMPTS_BATCH_MAX = 50


def _active_scan_in_set(db: Session, brand_id: str, prompt_set: str):
    from app.dashboard.prompt_sets import prompt_set_column_equals

    return (
        order_active_scans_query(
            db.query(Scan).filter(
                Scan.brand_id == brand_id,
                Scan.finished_at.is_(None),
                scan_pending_clause(),
                prompt_set_column_equals(Scan.prompt_set, prompt_set),
            )
        )
        .first()
    )


def _scan_ready_for_append(scan: Optional[Scan]) -> bool:
    if not scan or getattr(scan, "execution_status", None) != "completed":
        return False
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    return not bool(sm.get("error"))


def _enqueue_prompt_set_scan(db: Session, user: User, real: User, brand: Brand, prompt_set: str) -> Scan:
    from app.dashboard.enqueue_scan import enqueue_brand_scan

    scan = enqueue_brand_scan(
        db,
        user=user,
        real=real,
        brand=brand,
        fast_scan=True,
        prompt_set=prompt_set,
    )
    try_start_next_queued_scan()
    db.refresh(scan)
    return scan


@router.post("/append-prompt")
def post_append_prompt(
    body: AppendPromptBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    real: User = Depends(get_real_actor_user),
):
    """
    Agrega un prompt a la marca y ejecuta solo ese prompt contra el último análisis completado,
    fusionando resultados (visibilidad, fuentes, competidores).
    """
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    _require_can_run_scans_role(db, user, brand)
    from app.dashboard.prompt_sets import prompt_set_for_request

    plan_user = user_for_plan_limits(db, user, brand)
    wanted_set = prompt_set_for_request(user, body.prompt_set)
    text = (body.text or "").strip()
    err_txt = prompt_text_validation_error(text)
    if err_txt:
        raise HTTPException(status_code=400, detail=err_txt)

    max_slots = max_prompt_slots_for_context(request, plan_user)
    unlimited = _append_prompts_unlimited(plan_user)
    used_slots = count_prompt_slots_used_for_dashboard(db, brand.id, plan_user)
    if not unlimited and used_slots >= max_slots:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Ya alcanzaste {max_slots} prompt(s) incluido(s) en el análisis con texto para esta marca."
            ),
        )

    try:
        abandon_stale_in_progress_scans_for_brand(db, brand.id)
    except Exception:
        logger.exception("abandon_stale (append-prompt) brand_id=%s", brand.id)
        try:
            db.rollback()
        except Exception:
            pass

    active = _active_scan_in_set(db, brand.id, wanted_set)
    if active:
        raise HTTPException(
            status_code=409,
            detail="Hay un análisis en curso. Esperá a que termine antes de agregar un prompt.",
        )
    if is_brand_append_busy(brand.id):
        raise HTTPException(
            status_code=409,
            detail="Ya se está procesando un prompt adicional para esta marca.",
        )
    if is_brand_prompt_recalc_busy(brand.id):
        raise HTTPException(
            status_code=409,
            detail="Se están actualizando las métricas del análisis. Esperá unos segundos e intentá de nuevo.",
        )

    if not list_variation_strings_for_brand_id(db, brand.id):
        raise HTTPException(status_code=400, detail="No brand variations configured")

    prompt, slot_reuse, admin_excluded_prev_text = _allocate_append_prompt_slot(
        db, brand, user, text, max_slots, prompt_set=wanted_set, unlimited=unlimited
    )
    db.commit()
    db.refresh(prompt)

    scan = _resolve_finished_scan(db, brand.id, None, prompt_set=wanted_set)
    if not _scan_ready_for_append(scan):
        queued = _enqueue_prompt_set_scan(db, user, real, brand, wanted_set)
        return JSONResponse(
            status_code=202,
            content={
                "status": "queued",
                "scan_id": queued.id,
                "prompt_id": prompt.id,
                "prompt_set": wanted_set,
                "message": "No había un análisis de este set. Se encoló un análisis completo.",
                "scan_max_prompts": max_slots,
            },
        )

    actor_email = (getattr(real, "email", None) or "").strip() or None
    prev_for_thread = admin_excluded_prev_text
    reuse_for_thread = slot_reuse
    t = threading.Thread(
        target=lambda: append_prompt_background_task(
            scan.id,
            prompt.id,
            actor_email,
            slot_reuse=reuse_for_thread,
            admin_excluded_prev_text=prev_for_thread,
        ),
        daemon=True,
        name=f"append-prompt-{prompt.id[:8]}",
    )
    t.start()

    record_audit_event(
        category="scan",
        action="scan.append_prompt_started",
        actor_user_id=real.id,
        subject_user_id=user.id,
        resource_type="scan",
        resource_id=scan.id,
        detail={"prompt_id": prompt.id, "brand_id": brand.id},
    )

    return JSONResponse(
        status_code=202,
        content={
            "status": "started",
            "scan_id": scan.id,
            "prompt_id": prompt.id,
            "message": "Se está analizando el nuevo prompt. Podés seguir navegando; te avisamos por correo al terminar.",
            "scan_max_prompts": max_slots,
        },
    )


@router.post("/append-prompts")
def post_append_prompts(
    body: AppendPromptsBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    real: User = Depends(get_real_actor_user),
):
    """
    Agrega varios prompts (uno por línea) al último análisis completado.
    Cloro corre solo para esos prompts; el agregado global es ligero (fuentes en background).
    """
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    from app.dashboard.prompt_sets import prompt_set_for_request

    _require_can_run_scans_role(db, user, brand)
    plan_user = user_for_plan_limits(db, user, brand)
    wanted_set = prompt_set_for_request(user, body.prompt_set)

    raw_lines = body.texts if isinstance(body.texts, list) else []
    texts = [ln.strip() for ln in raw_lines if isinstance(ln, str) and ln.strip()]
    if not texts:
        raise HTTPException(status_code=400, detail="Agregá al menos un prompt (una línea por prompt).")
    if len(texts) > _APPEND_PROMPTS_BATCH_MAX:
        raise HTTPException(
            status_code=400,
            detail=f"Podés agregar como máximo {_APPEND_PROMPTS_BATCH_MAX} prompts a la vez.",
        )
    for i, t in enumerate(texts):
        err_ln = prompt_text_validation_error(t, line_index_1based=i + 1)
        if err_ln:
            raise HTTPException(status_code=400, detail=err_ln)

    max_slots = max_prompt_slots_for_context(request, plan_user)
    unlimited = _append_prompts_unlimited(plan_user)
    used_slots = count_prompt_slots_used_for_dashboard(db, brand.id, plan_user)
    if not unlimited and used_slots + len(texts) > max_slots:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Ya alcanzaste {max_slots} prompt(s) incluido(s) en el análisis con texto para esta marca "
                f"(intentás agregar {len(texts)}; quedan {max(0, max_slots - used_slots)} cupo(s))."
            ),
        )

    try:
        abandon_stale_in_progress_scans_for_brand(db, brand.id)
    except Exception:
        logger.exception("abandon_stale (append-prompts) brand_id=%s", brand.id)
        try:
            db.rollback()
        except Exception:
            pass

    active = _active_scan_in_set(db, brand.id, wanted_set)
    if active:
        raise HTTPException(
            status_code=409,
            detail="Hay un análisis en curso. Esperá a que termine antes de agregar prompts.",
        )
    if is_brand_append_busy(brand.id):
        raise HTTPException(
            status_code=409,
            detail="Ya se está procesando un prompt adicional para esta marca.",
        )
    if is_brand_prompt_recalc_busy(brand.id):
        raise HTTPException(
            status_code=409,
            detail="Se están actualizando las métricas del análisis. Esperá unos segundos e intentá de nuevo.",
        )

    if not list_variation_strings_for_brand_id(db, brand.id):
        raise HTTPException(status_code=400, detail="No brand variations configured")

    jobs: List[dict] = []
    for text in texts:
        prompt, slot_reuse, admin_excluded_prev_text = _allocate_append_prompt_slot(
            db, brand, user, text, max_slots, prompt_set=wanted_set, unlimited=unlimited
        )
        db.flush()
        jobs.append(
            {
                "prompt_id": prompt.id,
                "slot_reuse": slot_reuse,
                "admin_excluded_prev_text": admin_excluded_prev_text,
            }
        )

    db.commit()

    scan = _resolve_finished_scan(db, brand.id, None, prompt_set=wanted_set)
    prompt_ids = [str(j["prompt_id"]) for j in jobs if j.get("prompt_id")]
    if not _scan_ready_for_append(scan):
        queued = _enqueue_prompt_set_scan(db, user, real, brand, wanted_set)
        return JSONResponse(
            status_code=202,
            content={
                "status": "queued",
                "scan_id": queued.id,
                "prompt_ids": prompt_ids,
                "count": len(prompt_ids),
                "prompt_set": wanted_set,
                "message": "No había un análisis de este set. Se encoló un análisis completo.",
                "scan_max_prompts": max_slots,
            },
        )

    actor_email = (getattr(real, "email", None) or "").strip() or None
    prompt_ids = [str(j["prompt_id"]) for j in jobs if j.get("prompt_id")]
    jobs_for_thread = [
        {
            "prompt_id": str(j["prompt_id"]),
            "slot_reuse": j.get("slot_reuse") or "new",
            "admin_excluded_prev_text": j.get("admin_excluded_prev_text"),
        }
        for j in jobs
        if j.get("prompt_id")
    ]
    scan_id_for_thread = scan.id
    t = threading.Thread(
        target=lambda sid=scan_id_for_thread, jlist=jobs_for_thread, em=actor_email: append_prompts_background_task(
            sid,
            jlist,
            em,
            light_aggregate=True,
        ),
        daemon=True,
        name=f"append-prompts-{scan.id[:8]}",
    )
    t.start()

    record_audit_event(
        category="scan",
        action="scan.append_prompts_started",
        actor_user_id=real.id,
        subject_user_id=user.id,
        resource_type="scan",
        resource_id=scan.id,
        detail={"prompt_ids": prompt_ids, "count": len(prompt_ids), "brand_id": brand.id},
    )

    return JSONResponse(
        status_code=202,
        content={
            "status": "started",
            "scan_id": scan.id,
            "prompt_ids": prompt_ids,
            "count": len(prompt_ids),
            "message": "Se están analizando los nuevos prompts en segundo plano. Podés seguir usando la plataforma; te avisamos por correo al terminar.",
            "scan_max_prompts": max_slots,
        },
    )


@router.get("/scan/{scan_id}")
def get_scan_status(
    scan_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scan0 = db.query(Scan).filter(Scan.id == scan_id).first()
    if not scan0:
        raise HTTPException(status_code=404, detail="Scan not found")
    brand = ensure_brand_accessible(db, user.id, scan0.brand_id)
    if not brand:
        raise HTTPException(status_code=404, detail="Scan not found")
    scan = db.query(Scan).filter(Scan.id == scan_id, Scan.brand_id == brand.id).first()
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    try:
        abandon_stale_in_progress_scans_for_brand(db, brand.id)
    except Exception:
        logger.exception("abandon_stale (scan status) falló brand_id=%s", brand.id)
        try:
            db.rollback()
        except Exception:
            pass
    db.refresh(scan)
    err = None
    if isinstance(scan.summary, dict):
        err = scan.summary.get("error")
    ex = getattr(scan, "execution_status", None)
    if ex == "queued":
        st = "queued"
    elif scan.finished_at is None:
        st = "running"
    elif err:
        st = "failed"
    else:
        st = "completed"

    queue_index = None
    if st == "queued":
        queued_ids = [
            row[0]
            for row in (
                db.query(Scan.id)
                .filter(Scan.execution_status == "queued")
                .order_by(
                    func.coalesce(Scan.queue_ready_at, Scan.started_at).asc(),
                    Scan.started_at.asc(),
                )
                .all()
            )
        ]
        try:
            queue_index = queued_ids.index(scan.id)
        except ValueError:
            queue_index = None

    from app.dashboard.prompt_sets import prompt_set_of

    return {
        "scan_id": scan.id,
        "status": st,
        "fast_scan": bool(getattr(scan, "fast_scan", False)),
        "prompt_set": prompt_set_of(scan),
        "progressive": (scan.summary or {}).get("progressive") if isinstance(scan.summary, dict) else None,
        "visibility_pct": scan.visibility_pct,
        "summary": scan.summary,
        "finished_at": scan.finished_at.isoformat() if scan.finished_at else None,
        "error": err,
        "queue_index": queue_index,
    }


@router.delete("/scan/{scan_id}")
def delete_completed_scan(
    scan_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    real: User = Depends(get_real_actor_user),
):
    """
    Elimina un análisis terminado (o fallido ya cerrado) de la marca activa.
    No aplica a análisis en cola o en ejecución.
    """
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    _require_brand_owner_role(db, user, brand)
    sid = (scan_id or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="scan_id required")
    scan = db.query(Scan).filter(Scan.id == sid, Scan.brand_id == brand.id).first()
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    if scan.finished_at is None:
        raise HTTPException(
            status_code=400,
            detail="No se puede eliminar un análisis en cola o en ejecución.",
        )
    deleted_id = scan.id
    notes = dict(brand.visibility_notes or {}) if isinstance(brand.visibility_notes, dict) else {}
    if deleted_id in notes:
        notes.pop(deleted_id, None)
        brand.visibility_notes = notes
        flag_modified(brand, "visibility_notes")
    db.delete(scan)
    db.commit()
    record_audit_event(
        category="scan",
        action="scan.deleted_by_user",
        actor_user_id=real.id,
        subject_user_id=user.id,
        resource_type="scan",
        resource_id=deleted_id,
        detail={"brand_id": brand.id},
    )
    return {"ok": True, "deleted_scan_id": deleted_id}


@router.get("/panel")
def get_panel(
    request: Request,
    scan_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    plan_user = user_for_plan_limits(db, user, brand)
    role = brand_role_for_user(db, user.id, brand.id)
    brand_access_payload = {
        "brand_access_role": role,
        "brand_can_edit": bool(role and can_edit_brand_config(role)),
        "brand_can_run_scans": bool(role and can_run_scans(role)),
    }
    db.refresh(brand)
    try:
        abandon_stale_in_progress_scans_for_brand(db, brand.id)
    except Exception:
        logger.exception("abandon_stale_in_progress_scans_for_brand falló (brand_id=%s)", brand.id)
        try:
            db.rollback()
        except Exception:
            pass
        db.refresh(brand)
    try:
        _ensure_one_retry_for_latest_failed_scan(db, brand)
    except Exception:
        logger.exception("auto retry de scan fallido falló (brand_id=%s)", brand.id)
        try:
            db.rollback()
        except Exception:
            pass
        db.refresh(brand)

    _ahrefs_cache = brand.ahrefs_cache
    if isinstance(_ahrefs_cache, dict) and _ahrefs_cache:
        ahrefs = _ahrefs_cache
    elif ahrefs_api_configured():
        ahrefs = ahrefs_placeholder_until_scan(brand.url or "")
    else:
        ahrefs = {
            "configured": False,
            "message": "Configurá AHREFS_API_KEY en el servidor para ver DR y keywords.",
        }
    dataforseo = read_dataforseo_panel_cache_for_display(brand)

    from app.dashboard.prompt_sets import prompt_set_column_equals, prompt_set_for_request

    view_prompt_set = prompt_set_for_request(user, request.query_params.get("prompt_set"))

    scan_running = order_active_scans_query(
        db.query(Scan).filter(
            Scan.brand_id == brand.id,
            Scan.finished_at.is_(None),
            scan_pending_clause(),
            prompt_set_column_equals(Scan.prompt_set, view_prompt_set),
        )
    ).first()

    max_slots_panel = max_prompt_slots_for_context(request, plan_user)
    prompt_slots_used = count_prompt_slots_used_for_dashboard(db, brand.id, plan_user)
    append_prompt_busy = is_brand_append_busy(brand.id)
    prompt_recalc_busy = is_brand_prompt_recalc_busy(brand.id)

    sid = scan_id.strip() if scan_id and str(scan_id).strip() else None
    scan = _resolve_panel_scan(db, brand.id, sid, prompt_set=view_prompt_set)
    geo_trial_locked = False

    notes_map = _visibility_notes_map(brand)

    def _brand_dr_from_ahrefs_bundle(bundle) -> Optional[float]:
        if not isinstance(bundle, dict):
            return None
        v = bundle.get("domain_rating")
        if v is None:
            return None
        try:
            return round(float(v), 1)
        except (TypeError, ValueError):
            return None

    if not scan:
        db.refresh(brand)
        brand_variations = list_variation_strings_for_brand_id(db, brand.id)
        _bd = _brand_dr_from_ahrefs_bundle(ahrefs)
        vis_eff, vis_scan, vis_ov = _panel_visibility_tuple(db, brand, None)
        return {
            "brand_id": brand.id,
            "scan": None,
            "scan_id": None,
            "visibility_pct": vis_eff,
            "visibility_pct_scan": vis_scan,
            "visibility_override_active": vis_ov,
            "summary": None,
            "results_by_prompt": [],
            "providers": [],
            "competitors": [
                {
                    "name": _brand_display_name_for_panel(db, brand, None),
                    "visibility_pct": None,
                    "avg_position": None,
                    "is_own_brand": True,
                    "domain_rating": _bd,
                }
            ],
            "ahrefs": ahrefs,
            "dataforseo": dataforseo,
            "geo_recommendations": None,
            "geo_actionables_done": _geo_actionables_done_map(brand),
            "geo_trial_locked": geo_trial_locked,
            "scan_running": scan_running is not None,
            "scan_running_id": scan_running.id if scan_running else None,
            "scan_max_prompts": max_slots_panel,
            "prompt_slots_used": prompt_slots_used,
            "append_prompt_busy": append_prompt_busy,
            "prompt_recalc_busy": prompt_recalc_busy,
            "visibility_history": [],
            "visibility_notes": notes_map,
            "brand_display_name": _brand_display_name_for_panel(db, brand, None),
            "brand_url": (brand.url or "").strip(),
            "can_export_analysis_pdf": can_export_white_label_analysis_pdf(plan_user),
            "brand_variations": brand_variations,
            "prompt_set": view_prompt_set,
            "prompts_pending_in_set": _prompts_pending_in_set(
                db, brand, None, [], view_prompt_set
            ),
            "completed_scans_select": _completed_scans_for_selector(
                db, brand.id, prompt_set=view_prompt_set
            ),
            "runs_per_llm": get_brand_runs_per_llm(
                brand,
                plan=effective_plan(plan_user) if plan_user else None,
                db=db,
            ),
            "sources_naming_brand_synthetic": None,
            **brand_access_payload,
            **_panel_schedule_fields(plan_user, db, brand.id),
        }

    from app.dashboard.panel_cache import (
        align_summary_to_visible_prompt_rows,
        drop_prompt_rows_by_id,
        load_or_build_panel_scan_core,
        visibility_pct_from_prompt_rows,
    )

    core = load_or_build_panel_scan_core(db, brand, scan, ahrefs)
    summary_out = core["summary"]
    trend = core["trend_vs_previous"]
    prompt_rows = core["results_by_prompt"]
    providers = core["providers"]
    competitors = core["competitors"]
    expected_providers = core["expected_providers"]

    scan_live = bool(getattr(scan, "fast_scan", False) and scan.finished_at is None)
    progressive = None
    if scan_live:
        from app.dashboard.fast_scan_persist import apply_live_prompt_placeholders
        from app.setup.analysis_provider_pref import get_brand_scan_providers

        sm_live = scan.summary if isinstance(scan.summary, dict) else {}
        progressive = sm_live.get("progressive") if isinstance(sm_live.get("progressive"), dict) else {}
        expected_providers = list(progressive.get("expected_providers") or expected_providers or get_brand_scan_providers(db, brand))
        prompt_ids = [str(x) for x in (progressive.get("prompt_ids") or [])]
        prompt_specs = []
        by_id = {p.id: p for p in (brand.analysis_prompts or [])}
        for pid in prompt_ids:
            p = by_id.get(pid)
            prompt_specs.append({"id": pid, "text": (p.text if p else "") or ""})
        if not prompt_specs:
            try:
                from app.dashboard.run_scan import prompts_for_scan_execution

                prompt_specs = [
                    {"id": p.id, "text": p.text or ""}
                    for p in prompts_for_scan_execution(db, brand, prompt_set=view_prompt_set)
                ]
            except Exception:
                prompt_specs = []
        pending = progressive.get("pending_providers") or expected_providers
        cloro_done = bool(progressive.get("cloro_done"))
        prompt_rows, providers = apply_live_prompt_placeholders(
            prompt_rows,
            prompt_specs=prompt_specs,
            expected_providers=expected_providers,
            pending_providers=pending,
            cloro_done=cloro_done,
        )

    visibility_history = _build_visibility_history_for_brand(
        db, brand, prompt_set=view_prompt_set
    )
    visibility_history = _upsert_visibility_history_point(
        visibility_history, scan, scan.visibility_pct
    )
    _attach_notes_to_visibility_history(visibility_history, notes_map)

    brand_variations = list_variation_strings_for_brand_id(db, brand.id)
    db.refresh(brand)

    vis_eff, vis_scan, vis_ov = _panel_visibility_tuple(db, brand, scan)

    scan_providers = list(providers or [])
    view_providers_active = None
    view_filter = parse_view_providers_query(
        request.query_params.get("view_providers"),
        scan_providers,
        sorted_providers_fn=_sorted_providers,
    )
    if view_filter and len(view_filter) < len(scan_providers):
        filtered = apply_panel_providers_filter(
            db,
            brand,
            scan,
            core,
            view_filter,
            ahrefs,
            norm_url_fn=_norm_url_evolution,
            scan_url_keys_fn=_scan_url_and_prompt_keys,
            aggregate_prompt_visibility_fn=_aggregate_prompt_visibility_from_scan_results,
            competitors_for_prompt_row_fn=_competitors_for_prompt_row,
            merge_by_provider_counts_fn=_merge_by_provider_counts,
            sorted_providers_fn=_sorted_providers,
            visibility_change_vs_previous_fn=_visibility_change_vs_previous,
            brand_dr_from_ahrefs_fn=_brand_dr_from_ahrefs_bundle,
            brand_display_name_fn=brand_display_name,
        )
        summary_out = filtered["summary"]
        trend = filtered["trend_vs_previous"]
        prompt_rows = filtered["results_by_prompt"]
        competitors = filtered["competitors"]
        visibility_history = filtered["visibility_history"]
        _attach_notes_to_visibility_history(visibility_history, notes_map)
        vis_scan = filtered.get("visibility_pct_scan")
        if vis_scan is not None:
            vis_eff = vis_scan if not vis_ov else vis_eff
        view_providers_active = view_filter

    display_providers = view_providers_active if view_providers_active else scan_providers

    if vis_eff is not None:
        visibility_history = _upsert_visibility_history_point(visibility_history, scan, vis_eff)
        _attach_notes_to_visibility_history(visibility_history, notes_map)

    # Un prompt que ya no pertenece a este set se oculta en el último análisis.
    # El % guardado lo actualiza el recálculo. Si al moverlo se copiaron respuestas
    # ya medidas, esas filas entran en este análisis y en la visibilidad.
    from app.dashboard.prompt_sets import load_prompt_ids_outside_scan_set, prompt_set_of

    outside_ids = load_prompt_ids_outside_scan_set(
        db,
        [row.get("prompt_id") for row in prompt_rows if isinstance(row, dict)],
        prompt_set_of(scan),
    )
    membership_vis = None
    if outside_ids:
        prompt_rows = drop_prompt_rows_by_id(prompt_rows, outside_ids)
        if not vis_ov and _scan_is_current_prompt_set_view(db, scan):
            derived = visibility_pct_from_prompt_rows(prompt_rows)
            if derived is None and scan.finished_at is not None:
                derived = 0.0
            if derived is not None:
                membership_vis = derived
                vis_eff = derived
                vis_scan = derived
                visibility_history = _upsert_visibility_history_point(
                    visibility_history, scan, vis_eff
                )
                _attach_notes_to_visibility_history(visibility_history, notes_map)
                competitors = _set_own_competitor_visibility(competitors, derived)

    sources_syn = None
    if vis_ov and vis_eff is not None:
        summary_out, prompt_rows, competitors, sources_syn = _coerce_panel_for_visibility_override(
            summary_out,
            prompt_rows,
            competitors,
            scan_providers,
            float(vis_eff),
            vis_scan,
            expected_providers,
            runs_per_llm_for_scan(scan, brand, db=db),
        )

    brand_display = _brand_display_name_for_panel(db, brand, scan)
    competitors = _patch_competitors_own_brand_name(competitors, brand_display)
    prompt_rows = _patch_prompt_rows_own_brand_name(prompt_rows, brand_display)

    if prompt_rows and display_providers:
        summary_out = align_summary_to_visible_prompt_rows(
            summary_out, prompt_rows, display_providers
        )

    panel_payload = {
        "brand_id": brand.id,
        "scan_id": scan.id,
        "scan_started_at": core.get("scan_started_at")
        or (scan.started_at.isoformat() if scan.started_at else None),
        "visibility_pct": vis_eff,
        "visibility_pct_scan": vis_scan,
        "visibility_override_active": vis_ov,
        "sources_naming_brand_synthetic": sources_syn,
        "summary": summary_out,
        "trend_vs_previous": trend,
        "results_by_prompt": prompt_rows,
        "providers": display_providers,
        "scan_providers": scan_providers,
        "competitors": competitors,
        "ahrefs": ahrefs,
        "dataforseo": dataforseo,
        # Trial: /accionables-geo sigue en paywall, pero el dashboard muestra resumen GEO en “Resumen rápido”.
        "geo_recommendations": enrich_stored_geo_cache(getattr(scan, "geo_recommendations_cache", None)),
        "geo_actionables_done": _geo_actionables_done_map(brand),
        "geo_trial_locked": geo_trial_locked,
        "scan_running": scan_running is not None,
        "scan_running_id": scan_running.id if scan_running else None,
        "scan_max_prompts": max_slots_panel,
        "prompt_slots_used": prompt_slots_used,
        "append_prompt_busy": append_prompt_busy,
        "prompt_recalc_busy": prompt_recalc_busy,
        "visibility_history": visibility_history,
        "visibility_notes": notes_map,
        "brand_display_name": _brand_display_name_for_panel(db, brand, scan),
        "brand_url": (brand.url or "").strip(),
        "can_export_analysis_pdf": can_export_white_label_analysis_pdf(plan_user),
        "brand_variations": brand_variations,
        "prompt_set": view_prompt_set,
        "prompts_pending_in_set": _prompts_pending_in_set(
            db, brand, scan, prompt_rows, view_prompt_set
        ),
        "completed_scans_select": _completed_scans_for_selector(
            db, brand.id, prompt_set=view_prompt_set
        ),
        "runs_per_llm": runs_per_llm_for_scan(scan, brand, db=db),
        "scan_live": bool(getattr(scan, "fast_scan", False) and scan.finished_at is None),
        "fast_scan": bool(getattr(scan, "fast_scan", False)),
        "progressive": (scan.summary or {}).get("progressive") if isinstance(scan.summary, dict) else None,
        **brand_access_payload,
        **_panel_schedule_fields(plan_user, db, brand.id),
    }
    if view_providers_active:
        panel_payload["analysis_providers_active"] = view_providers_active
        if len(view_providers_active) == 1:
            panel_payload["analysis_provider_active"] = view_providers_active[0]
    if membership_vis is not None:
        for item in panel_payload["completed_scans_select"]:
            if item.get("scan_id") == scan.id:
                item["visibility_pct"] = membership_vis
                break
    return panel_payload


def _apply_visibility_note(body: VisibilityNoteBody, db: Session, user: User) -> dict:
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    _require_brand_editor_role(db, user, brand)
    sid = (body.scan_id or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="scan_id requerido")
    scan = (
        db.query(Scan)
        .filter(
            Scan.id == sid,
            Scan.brand_id == brand.id,
            Scan.finished_at.isnot(None),
        )
        .first()
    )
    if not scan:
        raise HTTPException(status_code=404, detail="Análisis no encontrado")
    text = (body.text or "").strip()[:500]
    base = dict(brand.visibility_notes or {}) if isinstance(brand.visibility_notes, dict) else {}
    if text:
        base[sid] = text
    else:
        base.pop(sid, None)
    brand.visibility_notes = base
    flag_modified(brand, "visibility_notes")
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return {"visibility_notes": _visibility_notes_map(brand)}


@router.put("/visibility-note")
def put_visibility_note(
    body: VisibilityNoteBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _apply_visibility_note(body, db, user)


@router.post("/visibility-note")
def post_visibility_note(
    body: VisibilityNoteBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Igual que PUT; algunos entornos/proxies bloquean PUT desde el navegador."""
    return _apply_visibility_note(body, db, user)


@router.get("/scans")
def list_scans(
    prompt_set: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.dashboard.prompt_sets import prompt_set_column_equals, prompt_set_for_request, prompt_set_of

    brand = get_active_brand(db, user)
    if not brand:
        return {"scans": []}
    view_prompt_set = prompt_set_for_request(user, prompt_set)
    scans = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            prompt_set_column_equals(Scan.prompt_set, view_prompt_set),
        )
        .order_by(Scan.started_at.desc())
        .all()
    )

    def _scan_status(s) -> str:
        err0 = s.summary.get("error") if isinstance(s.summary, dict) else None
        if s.finished_at is None:
            return "running"
        return "failed" if err0 else "completed"

    # Punto amarillo en el selector: scans completados cuyo set de prompts difiere del
    # scan completado inmediatamente anterior (prompts agregados o quitados).
    prompts_by_scan: dict = defaultdict(set)
    scan_ids = [s.id for s in scans]
    if scan_ids:
        for row in (
            db.query(ScanResult.scan_id, ScanResult.prompt_id)
            .filter(ScanResult.scan_id.in_(scan_ids))
            .distinct()
            .all()
        ):
            prompts_by_scan[row[0]].add(str(row[1]))
    prompts_changed_by_scan: dict = {}
    prev_set = None
    for s in reversed(scans):  # ascendente cronológico
        if _scan_status(s) != "completed":
            continue
        cur_set = prompts_by_scan.get(s.id, set())
        prompts_changed_by_scan[s.id] = prev_set is not None and cur_set != prev_set
        prev_set = cur_set

    out = []
    for s in scans:
        err = None
        if isinstance(s.summary, dict):
            err = s.summary.get("error")
        st = _scan_status(s)
        col_url = (getattr(s, "brand_url_at_scan", None) or "").strip()
        json_url = ""
        if isinstance(s.summary, dict):
            json_url = (s.summary.get("brand_url") or "").strip()
        # Columna al crear el scan > summary del análisis; nunca la URL actual de la marca (evita datos falsos)
        display_url = col_url or json_url
        out.append(
            {
                "scan_id": s.id,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "finished_at": s.finished_at.isoformat() if s.finished_at else None,
                "visibility_pct": s.visibility_pct,
                "brand_url": display_url,
                "brand_url_known": bool(display_url),
                "status": st,
                "error": err,
                "prompts_changed": bool(prompts_changed_by_scan.get(s.id, False)),
                "prompt_set": prompt_set_of(s),
            }
        )
    return {"scans": out, "prompt_set": view_prompt_set}


@router.get("/prompts")
def get_prompts_raw(
    scan_id: Optional[str] = Query(None),
    view_providers: Optional[str] = Query(None),
    prompt_set: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.dashboard.prompt_sets import prompt_set_for_request

    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    variations = list_variation_strings_for_brand_id(db, brand.id)
    view_prompt_set = prompt_set_for_request(user, prompt_set)
    sid = scan_id.strip() if scan_id and str(scan_id).strip() else None
    scan = _resolve_panel_scan(db, brand.id, sid, prompt_set=view_prompt_set)
    if not scan:
        return {
            "scan_id": None,
            "variations": variations,
            "country_iso": brand.country_iso,
            "prompts": [],
        }

    raw = (
        db.query(RawResponse)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan.id)
        .all()
    )
    mention_rows = mention_views_for_responses(
        [
            (r.response_text or "", bool(r.scan_result.brand_mentioned), r.scan_result.position)
            for r in raw
        ],
        variations,
    )
    by_prompt = defaultdict(lambda: defaultdict(list))
    for r, (hits, mentioned, position) in zip(raw, mention_rows):
        sr = r.scan_result
        prompt_id = sr.prompt_id
        p = _normalize_provider(sr.provider)
        by_prompt[prompt_id][p].append({
            "run_index": sr.run_index,
            "response_text": r.response_text,
            "sources": r.sources,
            "cloro_extracts": getattr(r, "cloro_extracts", None),
            "brand_mentioned": mentioned,
            "position": position,
            "variation_hits": hits,
        })
    keys_from_data = set().union(*(pdata.keys() for pdata in by_prompt.values())) if by_prompt else set()
    progressive = {}
    if getattr(scan, "fast_scan", False) and scan.finished_at is None:
        sm = scan.summary if isinstance(scan.summary, dict) else {}
        progressive = sm.get("progressive") if isinstance(sm.get("progressive"), dict) else {}
    expected_providers = {
        _normalize_provider(p)
        for p in (progressive.get("expected_providers") or [])
        if p
    }
    all_providers = _sorted_providers(keys_from_data | expected_providers)
    result_prompt_ids = {
        str(r[0])
        for r in db.query(ScanResult.prompt_id).filter(ScanResult.scan_id == scan.id).distinct().all()
        if r and r[0]
    }
    wanted_ids = set(by_prompt.keys()) | result_prompt_ids | {
        str(x) for x in (progressive.get("prompt_ids") or []) if x
    }
    prompts_list = []
    for prompt in sorted(brand.analysis_prompts, key=lambda p: p.order):
        pid = prompt.id
        if pid not in wanted_ids:
            continue
        providers_data = dict(by_prompt.get(pid, {}))
        ordered = {p: providers_data.get(p, []) for p in all_providers}
        prompts_list.append({
            "prompt_id": pid,
            "prompt_text": prompt.text,
            "by_provider": ordered,
        })
    prompts_list = prune_prompts_raw_empty_runs(prompts_list)
    view_filter = parse_view_providers_query(
        view_providers,
        all_providers,
        sorted_providers_fn=_sorted_providers,
    )
    if view_filter:
        prompts_list = filter_prompts_raw_payload(prompts_list, view_filter)
    return {
        "scan_id": scan.id,
        "scan_live": bool(getattr(scan, "fast_scan", False) and scan.finished_at is None),
        "scan_started_at": scan.started_at.isoformat() if scan.started_at else None,
        "variations": variations,
        "country_iso": brand.country_iso,
        "prompts": prompts_list,
    }


@router.get("/evolution")
def get_evolution(
    prompt_set: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.dashboard.prompt_sets import prompt_set_column_equals, prompt_set_for_request

    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    view_prompt_set = prompt_set_for_request(user, prompt_set)
    scans = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, view_prompt_set),
        )
        .order_by(Scan.started_at.asc())
        .all()
    )
    points = [
        {
            "date": s.started_at.strftime("%Y-%m-%d"),
            "visibility_pct": s.visibility_pct,
            "summary": s.summary,
        }
        for s in scans
    ]
    return {"points": points}


@router.get("/prompt-visibility-history")
def get_prompt_visibility_history(
    prompt_id: str = Query(..., min_length=1),
    limit: int = Query(30, ge=1, le=120),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Serie temporal de visibilidad (%) solo para este prompt, en análisis completados previos.
    """
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    pid = (prompt_id or "").strip()
    prompt_ids = {p.id for p in brand.analysis_prompts}
    if pid not in prompt_ids:
        raise HTTPException(status_code=404, detail="Prompt no pertenece a esta marca")

    analysis_providers = get_brand_analysis_providers(db, brand)

    scans = (
        db.query(Scan)
        .filter(Scan.brand_id == brand.id, Scan.finished_at.isnot(None))
        .order_by(Scan.started_at.asc())
        .all()
    )
    points: list[dict] = []
    for scan in scans:
        rows = (
            db.query(ScanResult)
            .filter(ScanResult.scan_id == scan.id, ScanResult.prompt_id == pid)
            .all()
        )
        if analysis_providers:
            rows = filter_scan_results(rows, analysis_providers)
        if not rows:
            continue
        stats = _aggregate_prompt_visibility_from_scan_results(rows)
        if stats["visibility_pct"] is None:
            continue
        points.append(
            {
                "scan_id": scan.id,
                "started_at": scan.started_at.isoformat() if scan.started_at else None,
                "visibility_pct": stats["visibility_pct"],
            }
        )
    if len(points) > limit:
        points = points[-limit:]
    avg_visibility_pct = None
    if points:
        avg_visibility_pct = round(sum(p["visibility_pct"] for p in points) / len(points), 1)
    return {
        "prompt_id": pid,
        "points": points,
        "avg_visibility_pct": avg_visibility_pct,
        "n_points": len(points),
    }


@router.get("/prompts/{prompt_id}/extras")
def get_prompt_detail_extras_route(
    prompt_id: str,
    scan_id: Optional[str] = Query(None),
    prompt_set: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Fan-out Cloro (ChatGPT/Perplexity) y términos repetidos para un prompt."""
    from app.dashboard.prompt_detail_extras import get_prompt_detail_extras

    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    pid = (prompt_id or "").strip()
    prompt = next((p for p in brand.analysis_prompts if p.id == pid), None)
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt no pertenece a esta marca")
    from app.dashboard.prompt_sets import prompt_set_for_request, prompt_set_of

    wanted = prompt_set_for_request(user, prompt_set) if prompt_set else prompt_set_of(prompt)
    if scan_id:
        scan = _resolve_panel_scan(db, brand.id, scan_id, prompt_set=wanted)
    else:
        scan = _resolve_panel_scan(db, brand.id, None, prompt_set=wanted)
    sid = scan.id if scan else None
    return get_prompt_detail_extras(
        db,
        brand,
        prompt_id=pid,
        prompt_text=(prompt.text or "").strip(),
        scan_id=sid,
    )


@router.get("/analysis.pdf")
def download_analysis_pdf(
    request: Request,
    scan_id: Optional[str] = Query(None),
    lang: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """PDF del análisis con la marca del cliente. Solo planes Agencia y Admin."""
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No hay marca configurada")
    plan_user = user_for_plan_limits(db, user, brand)
    if not can_export_white_label_analysis_pdf(plan_user):
        raise HTTPException(
            status_code=403,
            detail="La descarga en PDF está disponible en los planes Agencia y Admin.",
        )
    panel = get_panel(request, scan_id, db, user)
    if not isinstance(panel, dict) or not panel.get("scan_id"):
        raise HTTPException(status_code=404, detail="No hay un análisis para descargar.")
    sources: list = []
    scan = db.query(Scan).filter(Scan.id == panel["scan_id"], Scan.brand_id == brand.id).first()
    if scan:
        try:
            payload = load_or_build_sources_panel(db, brand, scan, http_stale_fast_path=True)
            if isinstance(payload, dict):
                sources = list(payload.get("sources") or [])
        except Exception:
            logger.exception("PDF de análisis: no se pudieron cargar las fuentes")
    from app.dashboard.analysis_pdf import build_white_label_analysis_pdf, pdf_download_filename

    pdf = build_white_label_analysis_pdf(
        panel,
        sources,
        lang=lang,
        country_iso=brand.country_iso or "",
        agency_name=(getattr(plan_user, "white_label_name", None) or "").strip(),
        agency_logo=bytes(plan_user.white_label_logo) if getattr(plan_user, "white_label_logo", None) else None,
    )
    filename = pdf_download_filename(panel.get("brand_display_name") or "")
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/sources")
def get_sources(
    scan_id: Optional[str] = Query(None),
    view_providers: Optional[str] = Query(None),
    prompt_set: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.dashboard.prompt_sets import prompt_set_for_request

    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    view_prompt_set = prompt_set_for_request(user, prompt_set)
    sid = scan_id.strip() if scan_id and str(scan_id).strip() else None
    scan = _resolve_panel_scan(db, brand.id, sid, prompt_set=view_prompt_set)
    if not scan:
        return {"scan_id": None, "sources": [], "by_prompt": [], "sources_rebuilding": False, "brand_mentions_pending": False}
    payload = load_or_build_sources_panel(db, brand, scan, http_stale_fast_path=True)
    if isinstance(payload, dict):
        scan_provider_rows = (
            db.query(ScanResult.provider)
            .filter(ScanResult.scan_id == scan.id)
            .distinct()
            .all()
        )
        scan_providers = _sorted_providers(
            {_normalize_provider(r[0]) for r in scan_provider_rows if r and r[0]}
        )
        view_filter = parse_view_providers_query(
            view_providers,
            scan_providers,
            sorted_providers_fn=_sorted_providers,
        )
        if view_filter:
            payload = filter_sources_payload(payload, db, scan, view_filter)
    return payload


@router.get("/domain-relevance-history")
def get_domain_relevance_history(
    max_scans: int = Query(10, ge=1, le=10),
    view_providers: Optional[str] = Query(None),
    prompt_set: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Últimos análisis de la marca activa: citas, URLs y relevancia por dominio."""
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    from app.dashboard.admin_domain_relevance_history import (
        build_domain_relevance_history,
        parse_view_providers,
    )

    from app.dashboard.prompt_sets import prompt_set_for_request

    return build_domain_relevance_history(
        db,
        brand,
        max_scans=max_scans,
        view_providers=parse_view_providers(view_providers),
        prompt_set=prompt_set_for_request(user, prompt_set),
    )
