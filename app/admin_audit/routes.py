"""
Rutas solo para administradores de plataforma: auditoría y resumen de actividad.
Lectura predominante; excepciones operativas: reconciliar cola, cancelar queued, forzar fallo en running/finalizing y completar Perplexity en un análisis ya cerrado.
"""
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import case, func, nulls_last, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth.routes import get_real_actor_user
from app.auth.models import User
from app.setup.models import AnalysisPrompt, Brand
from app.dashboard.models import Scan, ScanResult, RawResponse
from app.dashboard.provider_backfill import perplexity_backfill_background_task, prepare_perplexity_backfill
from app.dashboard.recalc_mentions import recalculate_brand_mentions_for_single_prompt
from app.plans import is_platform_admin
from app.audit.models import AuditEvent
from app.audit.memory import memory_limit_mb
from app.audit.service import audit_event_memory_fields, list_audit_events_admin
from app.audit.prompt_activity import PROMPT_SCAN_AUDIT_ACTIONS, prompt_activity_by_scan_ids

router = APIRouter()


def _summary_int(sm: Any, key: str) -> Optional[int]:
    if not isinstance(sm, dict):
        return None
    v = sm.get(key)
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _summary_float(sm: Any, key: str) -> Optional[float]:
    if not isinstance(sm, dict):
        return None
    v = sm.get(key)
    if v is None:
        return None
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _api_costs_payload(sm: Any) -> Optional[dict]:
    if not isinstance(sm, dict):
        return None
    ac = sm.get("api_costs")
    return ac if isinstance(ac, dict) else None


def _api_costs_total_usd(sm: Any) -> Optional[float]:
    ac = _api_costs_payload(sm)
    if not ac:
        return None
    v = ac.get("total_usd_estimate")
    if v is None:
        return None
    try:
        return round(float(v), 6)
    except (TypeError, ValueError):
        return None


def _competitor_count(sm: Any) -> Optional[int]:
    if not isinstance(sm, dict):
        return None
    c = sm.get("competitors")
    if isinstance(c, list):
        return len(c)
    return None


def _prompts_with_visibility(db: Session, scan: Scan) -> List[dict]:
    """Texto de cada prompt del análisis + % de visibilidad (mismo criterio que el panel)."""
    raw = getattr(scan, "panel_cache", None)
    if isinstance(raw, dict):
        core = raw.get("core")
        if isinstance(core, dict):
            cached = core.get("results_by_prompt")
            if isinstance(cached, list) and cached:
                out_cached: List[dict] = []
                for row in cached:
                    if not isinstance(row, dict):
                        continue
                    text = (row.get("prompt_text") or "").strip()
                    vp = row.get("visibility_pct")
                    try:
                        vp_out = round(float(vp), 1) if vp is not None else None
                    except (TypeError, ValueError):
                        vp_out = None
                    out_cached.append(
                        {
                            "prompt_id": row.get("prompt_id"),
                            "prompt_text": text,
                            "visibility_pct": vp_out,
                        }
                    )
                if out_cached:
                    return out_cached

    results = db.query(ScanResult).filter(ScanResult.scan_id == scan.id).all()
    if not results:
        snap = (getattr(scan, "analysis_prompt_text_at_scan", None) or "").strip()
        if not snap:
            return []
        return [
            {"prompt_id": None, "prompt_text": part, "visibility_pct": None}
            for part in (p.strip() for p in snap.split("||"))
            if part
        ]

    by_prompt: dict = defaultdict(list)
    for r in results:
        pid = (r.prompt_id or "").strip()
        if pid:
            by_prompt[pid].append(r)

    prompt_ids = list(by_prompt.keys())
    ordered = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.id.in_(prompt_ids))
        .order_by(AnalysisPrompt.order.asc())
        .all()
        if prompt_ids
        else []
    )
    text_by_id = {p.id: (p.text or "").strip() for p in ordered}
    ordered_ids = [p.id for p in ordered]
    for pid in prompt_ids:
        if pid not in ordered_ids:
            ordered_ids.append(pid)

    out: List[dict] = []
    for pid in ordered_ids:
        rows = by_prompt.get(pid) or []
        mentioned = sum(1 for r in rows if r.brand_mentioned)
        total = len(rows)
        vis = round(100.0 * mentioned / total, 1) if total else None
        out.append(
            {
                "prompt_id": pid,
                "prompt_text": text_by_id.get(pid) or "",
                "visibility_pct": vis,
            }
        )
    return out


def _by_provider_metrics(sm: Any, db: Session, scan_id: str) -> dict:
    """Apariciones / total y % de visibilidad por LLM para el detalle admin."""
    out: dict = {}
    bp = sm.get("by_provider") if isinstance(sm, dict) else None
    if isinstance(bp, dict) and bp:
        for prov, row in bp.items():
            if not isinstance(row, dict):
                continue
            key = str(prov or "").strip().lower()
            if not key:
                continue
            try:
                mentioned = int(row.get("mentioned") or 0)
                total = int(row.get("total") or 0)
            except (TypeError, ValueError):
                continue
            out[key] = {
                "mentioned": mentioned,
                "total": total,
                "visibility_pct": round(100.0 * mentioned / total, 1) if total > 0 else None,
            }
        if out:
            return out
    rows = (
        db.query(
            ScanResult.provider,
            func.coalesce(func.sum(case((ScanResult.brand_mentioned.is_(True), 1), else_=0)), 0),
            func.count(ScanResult.id),
        )
        .filter(ScanResult.scan_id == scan_id)
        .group_by(ScanResult.provider)
        .all()
    )
    for prov, mentioned, total in rows:
        key = str(prov or "").strip().lower()
        if not key:
            continue
        m = int(mentioned or 0)
        t = int(total or 0)
        out[key] = {
            "mentioned": m,
            "total": t,
            "visibility_pct": round(100.0 * m / t, 1) if t > 0 else None,
        }
    return out


def _duration_seconds(scan: Scan) -> Optional[int]:
    if not scan.finished_at:
        return None
    t0 = getattr(scan, "run_started_at", None) or scan.started_at
    if not t0:
        return None
    try:
        delta = scan.finished_at - t0
        return int(delta.total_seconds())
    except Exception:
        return None


def _require_admin(real: User = Depends(get_real_actor_user)) -> User:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores de plataforma")
    return real


@router.get("/audit-events", response_model=dict)
def admin_list_audit_events(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=50_000),
    category: Optional[str] = Query(None, max_length=32),
    high_memory_only: bool = Query(False, description="Solo eventos con RAM ≥90% o memory.pressure"),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    rows: List[AuditEvent] = list_audit_events_admin(
        db,
        limit=limit,
        offset=offset,
        category=category,
        high_memory_only=high_memory_only,
    )
    items = []
    for e in rows:
        detail = e.detail if isinstance(e.detail, dict) else None
        mem = audit_event_memory_fields(detail)
        items.append(
            {
                "id": e.id,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "category": e.category,
                "action": e.action,
                "actor_user_id": e.actor_user_id,
                "subject_user_id": e.subject_user_id,
                "resource_type": e.resource_type,
                "resource_id": e.resource_id,
                "detail": detail,
                "rss_mb": mem.get("rss_mb"),
                "memory_pct": mem.get("memory_pct"),
                "memory_limit_mb": mem.get("memory_limit_mb"),
                "trigger_action": mem.get("trigger_action"),
                "high_memory": bool(
                    e.action == "memory.pressure"
                    or (isinstance(mem.get("memory_pct"), (int, float)) and int(mem["memory_pct"]) >= 90)
                ),
            }
        )
    return {
        "items": items,
        "limit": limit,
        "offset": offset,
        "high_memory_only": high_memory_only,
        "memory_limit_mb": memory_limit_mb(),
        "notice": "Uso interno. Contiene datos personales de cuentas; no reenviar. Los detalles omiten secretos. "
        "En acciones scan/system se registra rss_mb y memory_pct (vs MEMORY_LIMIT_MB en Render). "
        "Filtrá «RAM ≥90%» para alinear con picos del dashboard de Render.",
    }


def _scan_search_like(raw: str) -> str:
    text = (raw or "").strip()
    text = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{text}%"


def recent_scans_query(db: Session, q: str = ""):
    """Análisis de toda la plataforma, filtrados por web, nombre de marca o mail."""
    stmt = (
        db.query(Scan, Brand, User)
        .join(Brand, Scan.brand_id == Brand.id)
        .join(User, Brand.user_id == User.id)
    )
    term = (q or "").strip()
    if term:
        like = _scan_search_like(term)
        stmt = stmt.filter(
            or_(
                User.email.ilike(like, escape="\\"),
                Brand.url.ilike(like, escape="\\"),
                Brand.official_name.ilike(like, escape="\\"),
                Scan.brand_url_at_scan.ilike(like, escape="\\"),
            )
        )
    return stmt.order_by(Scan.started_at.desc())


@router.get("/activity/recent-scans", response_model=dict)
def admin_recent_scans(
    limit: int = Query(40, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10_000),
    q: str = Query("", max_length=200),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """
    Resumen de análisis recientes en toda la plataforma (sin texto crudo de LLM).
    `q` busca en la URL, el nombre de la marca y el mail del dueño.
    """
    rows = recent_scans_query(db, q).offset(offset).limit(min(100, limit)).all()
    scan_ids = [scan.id for scan, _brand, _owner in rows]
    prompt_activity_map = prompt_activity_by_scan_ids(db, scan_ids)
    items = []
    for scan, brand, owner in rows:
        err = None
        if isinstance(scan.summary, dict):
            err = scan.summary.get("error")
        ex = getattr(scan, "execution_status", None)
        if ex == "queued":
            status = "queued"
        elif scan.finished_at is None:
            status = "running"
        elif err:
            status = "failed"
        else:
            status = "completed"
        url = (getattr(scan, "brand_url_at_scan", None) or brand.url or "").strip()
        sm = scan.summary if isinstance(scan.summary, dict) else {}
        items.append(
            {
                "scan_id": scan.id,
                "brand_id": brand.id,
                "country_iso": (brand.country_iso or "").strip() or None,
                "started_at": scan.started_at.isoformat() if scan.started_at else None,
                "run_started_at": scan.run_started_at.isoformat() if scan.run_started_at else None,
                "finished_at": scan.finished_at.isoformat() if scan.finished_at else None,
                "status": status,
                "visibility_pct": round(float(scan.visibility_pct), 1) if scan.visibility_pct is not None else None,
                "duration_seconds": _duration_seconds(scan),
                "total_prompts": _summary_int(sm, "total_prompts"),
                "prompts_with_mention": _summary_int(sm, "prompts_with_mention"),
                "avg_position": _summary_float(sm, "avg_position"),
                "competitor_count": _competitor_count(sm),
                "owner_user_id": owner.id,
                "owner_email": owner.email,
                "brand_url": url[:300],
                "error_preview": (str(err)[:300] if err else None),
                "has_geo_cache": bool(getattr(scan, "geo_recommendations_cache", None)),
                "has_sources_cache": bool(getattr(scan, "sources_analysis_cache", None)),
                "api_costs_total_usd": _api_costs_total_usd(sm),
                "api_costs": _api_costs_payload(sm),
                "prompt_activity": prompt_activity_map.get(scan.id) or [],
            }
        )
    return {
        "items": items,
        "limit": limit,
        "offset": offset,
        "q": (q or "").strip(),
        "notice": "Solo metadatos y resultados agregados; no se incluyen respuestas completas de modelos. "
        "Los eventos de prompts agregados (append o configuración sin análisis nuevo) aparecen en Extras y en el detalle.",
    }


def _admin_scan_queue_payload(db: Session) -> dict:
    """Cola global: un scan que bloquea el worker (running o finalizing) + esperando."""
    now = datetime.now(timezone.utc)
    running_row = (
        db.query(Scan, Brand, User)
        .join(Brand, Scan.brand_id == Brand.id)
        .join(User, Brand.user_id == User.id)
        .filter(
            Scan.execution_status.in_(("running", "finalizing")),
            Scan.finished_at.is_(None),
        )
        .order_by(
            case((Scan.execution_status == "running", 0), else_=1),
            nulls_last(Scan.run_started_at.desc()),
            Scan.started_at.desc(),
        )
        .first()
    )
    queued_rows = (
        db.query(Scan, Brand, User)
        .join(Brand, Scan.brand_id == Brand.id)
        .join(User, Brand.user_id == User.id)
        .filter(Scan.execution_status == "queued")
        .order_by(
            func.coalesce(Scan.queue_ready_at, Scan.started_at).asc(),
            Scan.started_at.asc(),
        )
        .all()
    )

    def _scan_out(scan: Scan, brand: Brand, owner: User, position: Optional[int] = None) -> dict:
        url = (getattr(scan, "brand_url_at_scan", None) or brand.url or "").strip()
        ex = (getattr(scan, "execution_status", None) or "").strip() or None
        return {
            "position": position,
            "scan_id": scan.id,
            "owner_user_id": owner.id,
            "owner_email": owner.email,
            "brand_id": brand.id,
            "brand_url": url[:300] if url else None,
            "started_at": scan.started_at.isoformat() if scan.started_at else None,
            "queue_ready_at": scan.queue_ready_at.isoformat() if scan.queue_ready_at else None,
            "run_started_at": scan.run_started_at.isoformat() if scan.run_started_at else None,
            "source": getattr(scan, "source", None),
            "phase": ex,
        }

    running_out = None
    if running_row:
        scan, brand, owner = running_row
        running_out = _scan_out(scan, brand, owner, position=0)

    queued_out = []
    for i, (scan, brand, owner) in enumerate(queued_rows, start=1):
        queued_out.append(_scan_out(scan, brand, owner, position=i))

    return {
        "running": running_out,
        "queued": queued_out,
        "queued_count": len(queued_out),
        "as_of": now.isoformat(),
    }


@router.get("/activity/scan-queue", response_model=dict)
def admin_scan_queue(
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """Cola global: running/finalizing (bloquean worker) y el resto en orden de salida."""
    return _admin_scan_queue_payload(db)


@router.get("/activity/cloro-async", response_model=dict)
def admin_cloro_async_queue(
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """Cola Cloro.dev async (org + tareas por scan en curso). Requiere CLORO_API_KEY."""
    from app.dashboard.cloro_async_activity import build_admin_cloro_async_payload

    return build_admin_cloro_async_payload(db)


@router.post("/activity/scan-queue/reconcile", response_model=dict)
def admin_scan_queue_reconcile(
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """
    Marca como fallidos scans running/finalizing colgados (umbrales SCAN_STALE_*)
    y fuerza un intento de arrancar el siguiente en cola. Útil si la UI muestra cola atascada.
    """
    from app.dashboard.scan_queue import reconcile_stalled_scan_queue, try_start_next_queued_scan

    stats = reconcile_stalled_scan_queue(db, aggressive_abandon=False)
    try_start_next_queued_scan()
    out = _admin_scan_queue_payload(db)
    out["ok"] = True
    out["stale_abandoned_count"] = stats.get("stale_abandoned_count", 0)
    out["queue_ready_unstuck_count"] = stats.get("queue_ready_unstuck_count", 0)
    return out


@router.post("/activity/scan-queue/queued/{scan_id}/cancel", response_model=dict)
def admin_scan_queue_cancel_queued(
    scan_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """Quita un scan en estado queued (no toca running/finalizing)."""
    from app.dashboard.run_scan import QUEUE_CANCELLED_BY_ADMIN, mark_scan_failed
    from app.dashboard.scan_queue import try_start_next_queued_scan

    sid = (scan_id or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="scan_id inválido")
    scan = db.query(Scan).filter(Scan.id == sid).first()
    if not scan:
        raise HTTPException(status_code=404, detail="Análisis no encontrado")
    if scan.execution_status != "queued":
        raise HTTPException(
            status_code=400,
            detail="Solo se pueden cancelar scans en cola (queued). El actual en ejecución no se detiene desde acá.",
        )
    if scan.finished_at is not None:
        raise HTTPException(status_code=400, detail="El análisis ya finalizó")
    mark_scan_failed(db, sid, QUEUE_CANCELLED_BY_ADMIN)
    try_start_next_queued_scan()
    return {"ok": True, "scan_id": sid}


@router.post("/activity/scan-queue/blocking/{scan_id}/cancel", response_model=dict)
def admin_scan_queue_cancel_blocking(
    scan_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """
    Marca como fallido un scan que bloquea el worker (running o finalizing).
    No interrumpe llamadas ya en curso a APIs externas; al terminar, el hilo respeta el fallo y no sobrescribe.
    """
    from app.dashboard.run_scan import BLOCKING_CANCELLED_BY_ADMIN, mark_scan_failed
    from app.dashboard.scan_queue import schedule_queue_wakeup_if_stalled, try_start_next_queued_scan

    sid = (scan_id or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="scan_id inválido")
    scan = db.query(Scan).filter(Scan.id == sid).first()
    if not scan:
        raise HTTPException(status_code=404, detail="Análisis no encontrado")
    if scan.finished_at is not None:
        raise HTTPException(status_code=400, detail="El análisis ya finalizó")
    if getattr(scan, "execution_status", None) not in ("running", "finalizing"):
        raise HTTPException(
            status_code=400,
            detail="Solo se puede forzar detención sobre un análisis en ejecución o finalizando (no sobre cola o ya cerrado).",
        )
    mark_scan_failed(db, sid, BLOCKING_CANCELLED_BY_ADMIN)
    try_start_next_queued_scan()
    schedule_queue_wakeup_if_stalled()
    return {"ok": True, "scan_id": sid}


@router.get("/activity/scans/{scan_id}", response_model=dict)
def admin_scan_detail(
    scan_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """Detalle de un análisis (admin): metadatos, resumen numérico, proveedores; sin texto crudo de LLM."""
    sid = (scan_id or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="scan_id inválido")
    row = (
        db.query(Scan, Brand, User)
        .join(Brand, Scan.brand_id == Brand.id)
        .join(User, Brand.user_id == User.id)
        .filter(Scan.id == sid)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Análisis no encontrado")
    scan, brand, owner = row
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    err = sm.get("error")
    ex = getattr(scan, "execution_status", None)
    if ex == "queued":
        st = "queued"
    elif scan.finished_at is None:
        st = "running"
    elif err:
        st = "failed"
    else:
        st = "completed"
    url = (getattr(scan, "brand_url_at_scan", None) or brand.url or "").strip()
    prov_rows = (
        db.query(ScanResult.provider, func.count(ScanResult.id))
        .filter(ScanResult.scan_id == scan.id)
        .group_by(ScanResult.provider)
        .all()
    )
    providers_breakdown = {str(p): int(n) for p, n in prov_rows}
    apt = (getattr(scan, "analysis_prompt_text_at_scan", None) or "").strip()
    apt_preview = (apt[:800] + "…") if len(apt) > 800 else apt if apt else None
    append_events = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.resource_id == scan.id,
            AuditEvent.resource_type == "scan",
            AuditEvent.action.in_(PROMPT_SCAN_AUDIT_ACTIONS),
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(30)
        .all()
    )
    append_prompt_activity = [
        {
            "created_at": e.created_at.isoformat() if e.created_at else None,
            "action": e.action,
            "detail": e.detail if isinstance(e.detail, dict) else None,
        }
        for e in append_events
    ]
    cloro_runs = [
        {
            "provider": prov,
            "run_index": ri,
            "prompt_id": pid,
            "cloro_task_id": tid,
            "cloro_request_id": rid,
        }
        for prov, ri, pid, tid, rid in (
            db.query(
                ScanResult.provider,
                ScanResult.run_index,
                ScanResult.prompt_id,
                RawResponse.cloro_task_id,
                RawResponse.cloro_request_id,
            )
            .join(RawResponse, RawResponse.scan_result_id == ScanResult.id)
            .filter(ScanResult.scan_id == scan.id)
            .order_by(ScanResult.prompt_id, ScanResult.provider, ScanResult.run_index)
            .all()
        )
    ]
    by_provider = _by_provider_metrics(sm, db, scan.id)
    prompts_visibility = _prompts_with_visibility(db, scan)
    return {
        "scan_id": scan.id,
        "brand_id": brand.id,
        "country_iso": (brand.country_iso or "").strip() or None,
        "started_at": scan.started_at.isoformat() if scan.started_at else None,
        "run_started_at": scan.run_started_at.isoformat() if scan.run_started_at else None,
        "finished_at": scan.finished_at.isoformat() if scan.finished_at else None,
        "status": st,
        "source": (getattr(scan, "source", None) or "").strip() or None,
        "visibility_pct": round(float(scan.visibility_pct), 1) if scan.visibility_pct is not None else None,
        "duration_seconds": _duration_seconds(scan),
        "total_prompts": _summary_int(sm, "total_prompts"),
        "prompts_with_mention": _summary_int(sm, "prompts_with_mention"),
        "avg_position": _summary_float(sm, "avg_position"),
        "competitor_count": _competitor_count(sm),
        "owner_user_id": owner.id,
        "owner_email": owner.email,
        "brand_url": url[:512],
        "error_preview": (str(err)[:500] if err else None),
        "has_geo_cache": bool(getattr(scan, "geo_recommendations_cache", None)),
        "has_sources_cache": bool(getattr(scan, "sources_analysis_cache", None)),
        "citation_map_keys_count": len(scan.citation_brand_map) if isinstance(scan.citation_brand_map, dict) else None,
        "by_provider": by_provider,
        "prompts": prompts_visibility,
        "providers_breakdown": providers_breakdown,
        "result_rows_total": sum(providers_breakdown.values()) if providers_breakdown else 0,
        "analysis_prompt_text_preview": apt_preview,
        "summary_keys": sorted(sm.keys()) if isinstance(sm, dict) else [],
        "append_prompt_activity": append_prompt_activity,
        "cloro_async": sm.get("cloro_async") if isinstance(sm.get("cloro_async"), dict) else None,
        "phase_timings": sm.get("phase_timings") if isinstance(sm.get("phase_timings"), dict) else None,
        "phase_timings_recorded_at": sm.get("phase_timings_recorded_at"),
        "cloro_runs": cloro_runs,
        "api_costs": _api_costs_payload(sm),
        "api_costs_total_usd": _api_costs_total_usd(sm),
        "provider_backfill": sm.get("provider_backfill") if isinstance(sm.get("provider_backfill"), dict) else None,
        "notice": "Sin respuestas completas de modelos ni payloads GEO completos.",
    }


@router.post("/scans/{scan_id}/prompts/{prompt_id}/recalculate-brand-mentions", response_model=dict)
def admin_recalculate_prompt_brand_mentions(
    scan_id: str,
    prompt_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    """
    Solo admin: vuelve a ejecutar la detección de marca (modelo OPENAI_ANALYTICS_MODEL + reglas literales)
    únicamente para los resultados guardados de ese prompt en ese scan. No re-llama a Cloro.
    """
    sid = (scan_id or "").strip()
    pid = (prompt_id or "").strip()
    out = recalculate_brand_mentions_for_single_prompt(db, sid, pid)
    err = out.get("error")
    if err == "missing_ids":
        raise HTTPException(status_code=400, detail="scan_id o prompt_id inválido")
    if err in ("scan_not_found", "brand_not_found", "prompt_not_found"):
        raise HTTPException(status_code=404, detail="Scan o prompt no encontrado")
    if err == "scan_not_finished":
        raise HTTPException(status_code=400, detail="El análisis no está terminado")
    if err == "no_variations":
        raise HTTPException(status_code=400, detail="La marca no tiene variaciones configuradas")
    if err == "no_results_for_prompt":
        raise HTTPException(status_code=404, detail="No hay resultados guardados para ese prompt en este análisis")
    if err == "batch_len_mismatch":
        raise HTTPException(status_code=500, detail="Error interno al procesar menciones")
    if err:
        raise HTTPException(status_code=400, detail=str(err))

    try:
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=500, detail="No se pudieron guardar los cambios")

    return {"ok": True, **{k: v for k, v in out.items() if k != "error"}}


_BACKFILL_ERRORS = {
    "missing_scan_id": (400, "scan_id inválido"),
    "scan_not_found": (404, "Análisis no encontrado"),
    "brand_not_found": (404, "Marca no encontrada"),
    "scan_not_completed": (400, "El análisis tiene que estar terminado"),
    "no_variations": (400, "La marca no tiene variaciones configuradas"),
    "no_prompts": (400, "Este análisis no tiene prompts guardados"),
    "already_running": (409, "Perplexity ya se está completando en este análisis"),
    "perplexity_not_dataforseo": (400, "Perplexity no está usando DataForSEO"),
}


@router.post("/scans/{scan_id}/backfill-perplexity", response_model=dict)
def admin_backfill_scan_perplexity(
    scan_id: str,
    db: Session = Depends(get_db),
    actor: User = Depends(_require_admin),
):
    """
    Solo admin: consulta Perplexity (DataForSEO) para los prompts de este análisis
    y guarda las respuestas en el mismo scan. No crea un análisis nuevo.
    """
    from app.audit.service import record_audit_event

    sid = (scan_id or "").strip()
    out = prepare_perplexity_backfill(db, sid)
    err = out.get("error")
    if err:
        status, detail = _BACKFILL_ERRORS.get(err, (400, str(err)))
        raise HTTPException(status_code=status, detail=detail)

    actor_id = actor.id
    thread = threading.Thread(
        target=perplexity_backfill_background_task,
        args=(sid, actor_id),
        daemon=True,
        name=f"perplexity-backfill-{sid[:8]}",
    )
    thread.start()
    record_audit_event(
        category="scan",
        action="scan.perplexity_backfill_started",
        actor_user_id=actor_id,
        resource_type="scan",
        resource_id=sid,
        detail={
            "provider": "perplexity",
            "prompts": out.get("prompts"),
            "runs_per_llm": out.get("runs_per_llm"),
            "tasks": out.get("tasks"),
            "brand_id": out.get("brand_id"),
        },
    )
    return JSONResponse(status_code=202, content=out)


@router.get("/mcp/calls", response_model=dict)
def admin_mcp_calls(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=50_000),
    tool: Optional[str] = Query(None, max_length=96),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    from sqlalchemy import func

    from app.mcp.models import McpToolCall, McpUserGrant

    q = db.query(McpToolCall)
    if tool:
        q = q.filter(McpToolCall.tool_name == tool)
    total = q.count()
    rows = q.order_by(McpToolCall.created_at.desc()).offset(offset).limit(limit).all()
    by_tool = (
        db.query(McpToolCall.tool_name, func.count(McpToolCall.id), func.avg(McpToolCall.latency_ms))
        .group_by(McpToolCall.tool_name)
        .all()
    )
    grants = db.query(func.count(McpUserGrant.id)).scalar() or 0
    return {
        "total": total,
        "connected_grants": int(grants),
        "by_tool": [
            {"tool": name, "count": int(c or 0), "avg_latency_ms": round(float(avg or 0), 1)}
            for name, c, avg in by_tool
        ],
        "calls": [
            {
                "id": r.id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "user_id": r.user_id,
                "client_id": r.client_id,
                "tool_name": r.tool_name,
                "ok": r.ok,
                "error_code": r.error_code,
                "latency_ms": r.latency_ms,
            }
            for r in rows
        ],
    }
