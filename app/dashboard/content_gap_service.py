"""Admin content-gap pipeline: independent steps, Postgres persistence, background threads."""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set
from urllib.parse import urlparse

from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard import dataforseo_client as dfs
from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    domain_from_brand_url,
    fetch_current_domain_rating,
    fetch_keywords_explorer_overview,
)
from app.dashboard.content_gap_extract import (
    DEFAULT_MAX_CANDIDATES,
    extract_candidates_for_brand,
    fold_keyword,
)
from app.dashboard.content_gap_ideas import generate_blueprints
from app.dashboard.content_gap_scoring import (
    IDEA_OPPORTUNITIES,
    TOP_IDEAS_N,
    TOP_VOLUME_N,
    apply_volume_metrics,
    opportunity_from_top10,
    rank_by_combined_volume,
    select_top_for_ideas,
    select_top_for_serp,
)
from app.dashboard.models import ContentGapIdea, ContentGapKeyword, ContentGapRun, ContentGapSerpAnalysis
from app.dashboard.scan_api_costs import pricing_config
from app.setup.models import Brand, active_analysis_prompts

logger = logging.getLogger(__name__)

STATUS_EXTRACTED = "extracted"
STATUS_VOLUME_RUNNING = "volume_running"
STATUS_VOLUME_DONE = "volume_done"
STATUS_SERP_RUNNING = "serp_running"
STATUS_SERP_DONE = "serp_done"
STATUS_IDEAS_RUNNING = "ideas_running"
STATUS_IDEAS_DONE = "ideas_done"
STATUS_FAILED = "failed"

RUNNING = frozenset({STATUS_VOLUME_RUNNING, STATUS_SERP_RUNNING, STATUS_IDEAS_RUNNING})

_MAX_RUNS_STORED = 40
_thread_guard = threading.Lock()
_active_run_ids: Set[str] = set()
_cancel_ids: Set[str] = set()
STOP_MESSAGE = "Detenido."


class _Cancelled(Exception):
    """Admin requested stop; unwind the background step without marking it failed."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _max_candidates() -> int:
    try:
        return max(20, min(int(os.getenv("CONTENT_GAP_MAX_CANDIDATES", str(DEFAULT_MAX_CANDIDATES))), 800))
    except ValueError:
        return DEFAULT_MAX_CANDIDATES


def providers_status() -> Dict[str, bool]:
    openai_ok = bool((os.getenv("OPENAI_API_KEY") or "").strip())
    return {
        "dataforseo": dfs.configured(),
        "ahrefs": ahrefs_api_configured(),
        "openai": openai_ok,
    }


def _ahrefs_usd_from_units(units: float) -> float:
    cfg = pricing_config()
    credits = float(cfg.get("ahrefs_plan_credits") or 0) or 1.0
    plan = float(cfg.get("ahrefs_plan_usd") or 0)
    return round((plan / credits) * max(0.0, float(units or 0)), 6)


def empty_cost() -> Dict[str, Any]:
    return {
        "dfseo_usd": 0.0,
        "dfseo_volume_usd": 0.0,
        "dfseo_serp_usd": 0.0,
        "dfseo_bulk_ranks_usd": 0.0,
        "ahrefs_units": 0.0,
        "ahrefs_usd_est": 0.0,
        "ahrefs_volume_units": 0.0,
        "ahrefs_dr_units": 0.0,
        "openai_calls": 0,
    }


def _merge_cost(run: ContentGapRun, patch: Dict[str, Any], *, replace: bool = False) -> Dict[str, Any]:
    base = dict(empty_cost())
    if isinstance(run.cost_summary, dict):
        base.update(run.cost_summary)
    for k, v in patch.items():
        if k in ("dfseo_usd", "ahrefs_units", "ahrefs_usd_est"):
            continue
        if isinstance(v, (int, float)) and not replace:
            base[k] = round(float(base.get(k) or 0) + float(v), 6)
        else:
            base[k] = v
    base["dfseo_usd"] = round(
        float(base.get("dfseo_volume_usd") or 0)
        + float(base.get("dfseo_serp_usd") or 0)
        + float(base.get("dfseo_bulk_ranks_usd") or 0),
        6,
    )
    base["ahrefs_units"] = round(
        float(base.get("ahrefs_volume_units") or 0) + float(base.get("ahrefs_dr_units") or 0),
        4,
    )
    base["ahrefs_usd_est"] = _ahrefs_usd_from_units(float(base["ahrefs_units"]))
    return base


def _trim_old_runs(db: Session, brand_id: str) -> None:
    rows = (
        db.query(ContentGapRun.id)
        .filter(ContentGapRun.brand_id == brand_id)
        .order_by(ContentGapRun.created_at.desc().nullslast())
        .offset(_MAX_RUNS_STORED)
        .all()
    )
    ids = [r[0] for r in rows]
    if ids:
        db.query(ContentGapRun).filter(ContentGapRun.id.in_(ids)).delete(synchronize_session=False)


def _load_run(db: Session, run_id: str) -> Optional[ContentGapRun]:
    return (
        db.query(ContentGapRun)
        .options(
            selectinload(ContentGapRun.keywords).selectinload(ContentGapKeyword.serp),
            selectinload(ContentGapRun.keywords).selectinload(ContentGapKeyword.idea),
        )
        .filter(ContentGapRun.id == (run_id or "").strip())
        .first()
    )


def _require_run(db: Session, run_id: str) -> ContentGapRun:
    run = _load_run(db, run_id)
    if not run:
        raise ValueError("Corrida no encontrada")
    return run


def serialize_keyword(kw: ContentGapKeyword) -> Dict[str, Any]:
    serp = kw.serp
    idea = kw.idea
    return {
        "id": kw.id,
        "keyword": kw.keyword,
        "keyword_norm": kw.keyword_norm,
        "origins": list(kw.origins or []),
        "origin_examples": kw.origin_examples if isinstance(kw.origin_examples, dict) else {},
        "approved": bool(kw.approved),
        "selected_for_serp": bool(kw.selected_for_serp),
        "selected_for_ideas": bool(kw.selected_for_ideas),
        "dfseo_volume": kw.dfseo_volume,
        "dfseo_cpc": kw.dfseo_cpc,
        "dfseo_competition": kw.dfseo_competition,
        "dfseo_cost_usd": kw.dfseo_cost_usd,
        "ahrefs_volume": kw.ahrefs_volume,
        "ahrefs_cpc": kw.ahrefs_cpc,
        "ahrefs_units": kw.ahrefs_units,
        "combined_volume": kw.combined_volume,
        "volume_delta_pct": kw.volume_delta_pct,
        "rank_in_volume": kw.rank_in_volume,
        "serp": None
        if not serp
        else {
            "id": serp.id,
            "top_10_urls": serp.top_10_urls or [],
            "avg_dr": serp.avg_dr,
            "min_dr": serp.min_dr,
            "weak_domains_count": serp.weak_domains_count,
            "easy_opportunity_flag": bool(serp.easy_opportunity_flag),
            "opportunity_status": serp.opportunity_status,
            "dfseo_serp_cost_usd": serp.dfseo_serp_cost_usd,
            "ahrefs_units": serp.ahrefs_units,
        },
        "idea": None
        if not idea
        else {
            "id": idea.id,
            "blog": idea.blog,
            "video": idea.video,
            "carousel": idea.carousel,
            "model": idea.model,
            "generated_at": _iso(idea.generated_at),
        },
    }


def serialize_run(run: ContentGapRun, *, brand: Optional[Brand] = None) -> Dict[str, Any]:
    kws = list(run.keywords or [])
    return {
        "id": run.id,
        "brand_id": run.brand_id,
        "brand_label": (getattr(brand, "official_name", None) or getattr(brand, "url", None) or "") if brand else None,
        "admin_user_id": run.admin_user_id,
        "country_iso": run.country_iso,
        "status": run.status,
        "current_step": run.current_step,
        "error_message": run.error_message,
        "extra_seed_keywords": list(run.extra_seed_keywords or []),
        "cost_summary": run.cost_summary if isinstance(run.cost_summary, dict) else empty_cost(),
        "step_progress": run.step_progress if isinstance(run.step_progress, dict) else {},
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
        "keyword_count": len(kws),
        "approved_count": sum(1 for k in kws if k.approved),
        "serp_count": sum(1 for k in kws if k.selected_for_serp),
        "ideas_count": sum(1 for k in kws if k.selected_for_ideas),
        "keywords": [serialize_keyword(k) for k in kws],
        "providers": providers_status(),
        "running": run.status in RUNNING,
        "stopping": str(run.error_message or "").startswith("Deteniendo"),
    }


def serialize_run_list_item(run: ContentGapRun) -> Dict[str, Any]:
    return {
        "id": run.id,
        "brand_id": run.brand_id,
        "country_iso": run.country_iso,
        "status": run.status,
        "current_step": run.current_step,
        "error_message": run.error_message,
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
        "cost_summary": run.cost_summary if isinstance(run.cost_summary, dict) else empty_cost(),
        "running": run.status in RUNNING,
    }


def _request_cancel(run_id: str) -> None:
    with _thread_guard:
        _cancel_ids.add(run_id)


def _clear_cancel(run_id: str) -> None:
    with _thread_guard:
        _cancel_ids.discard(run_id)


def _cancelled(run_id: str) -> bool:
    with _thread_guard:
        return run_id in _cancel_ids


def _raise_if_cancelled(run_id: str) -> None:
    if _cancelled(run_id):
        raise _Cancelled()


def resume_status_after_stop(status: str) -> str:
    if status == STATUS_VOLUME_RUNNING:
        return STATUS_EXTRACTED
    if status == STATUS_SERP_RUNNING:
        return STATUS_VOLUME_DONE
    if status == STATUS_IDEAS_RUNNING:
        return STATUS_SERP_DONE
    return STATUS_EXTRACTED


def _step_key_for_status(status: str) -> str:
    if status == STATUS_VOLUME_RUNNING:
        return "volume"
    if status == STATUS_SERP_RUNNING:
        return "serp"
    if status == STATUS_IDEAS_RUNNING:
        return "ideas"
    return "extract"


def _apply_stop(run: ContentGapRun, *, message: str = STOP_MESSAGE) -> None:
    key = _step_key_for_status(run.status)
    run.status = resume_status_after_stop(run.status)
    run.error_message = message[:800]
    run.updated_at = _now()
    prog = dict(run.step_progress or {}) if isinstance(run.step_progress, dict) else {}
    cur = dict(prog.get(key) or {})
    cur["status"] = "stopped"
    cur["updated_at"] = _now().isoformat()
    prog[key] = cur
    run.step_progress = prog
    flag_modified(run, "step_progress")


def _age_seconds(dt: Optional[datetime]) -> float:
    if dt is None:
        return 10_000.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (_now() - dt).total_seconds())


def _job_stale_seconds() -> float:
    """Must exceed one SERP live call; 8s was reaping in-flight keywords as hung."""
    try:
        return max(90.0, float(os.getenv("CONTENT_GAP_JOB_STALE_SEC", "180")))
    except ValueError:
        return 180.0


def _serp_results_ready(run: ContentGapRun) -> bool:
    kws = list(run.keywords or [])
    targets = [k for k in kws if k.selected_for_serp]
    if not targets:
        targets = [k for k in kws if getattr(k, "serp", None)]
    if not targets:
        return False
    return all(getattr(k, "serp", None) and k.serp.opportunity_status for k in targets)


def _ideas_ready(run: ContentGapRun) -> bool:
    kws = [k for k in (run.keywords or []) if k.selected_for_ideas]
    if not kws:
        kws = [k for k in (run.keywords or []) if getattr(k, "idea", None)]
    if not kws:
        return False
    return all(getattr(k, "idea", None) for k in kws)


def _volume_ready(run: ContentGapRun) -> bool:
    kws = [k for k in (run.keywords or []) if k.approved]
    if not kws:
        return False
    return any(k.dfseo_volume is not None or k.ahrefs_volume is not None for k in kws)


def _recover_completed_step(run: ContentGapRun) -> bool:
    """Promote a run whose worker died after persisting results."""
    hung = (run.error_message or "").startswith("El proceso se reinició")
    changed = False
    if _serp_results_ready(run):
        if run.status in (STATUS_SERP_RUNNING, STATUS_VOLUME_DONE, STATUS_FAILED, STATUS_EXTRACTED):
            run.status = STATUS_SERP_DONE
            run.current_step = 3
            changed = True
        if hung:
            run.error_message = None
            changed = True
    elif run.status == STATUS_IDEAS_RUNNING and _ideas_ready(run):
        run.status = STATUS_IDEAS_DONE
        run.current_step = 4
        if hung:
            run.error_message = None
        changed = True
    elif run.status == STATUS_VOLUME_RUNNING and _volume_ready(run):
        run.status = STATUS_VOLUME_DONE
        run.current_step = 2
        if hung:
            run.error_message = None
        changed = True
    if changed:
        run.updated_at = _now()
    return changed


def _reap_orphaned_run(db: Session, run: ContentGapRun) -> ContentGapRun:
    """Unblock dead workers without clobbering finished SERP/volume rows."""
    if _recover_completed_step(run):
        db.commit()
        db.refresh(run)
        return run
    if run.status not in RUNNING:
        return run
    with _thread_guard:
        alive = run.id in _active_run_ids
    if alive or _age_seconds(run.updated_at) < _job_stale_seconds():
        return run
    _apply_stop(run, message="El proceso se reinició o quedó colgado. Volvé a correr el paso.")
    db.commit()
    db.refresh(run)
    return run


def list_runs(db: Session, brand_id: str, *, limit: int = 20) -> List[Dict[str, Any]]:
    rows = (
        db.query(ContentGapRun)
        .filter(ContentGapRun.brand_id == brand_id)
        .order_by(ContentGapRun.created_at.desc())
        .limit(max(1, min(int(limit), 50)))
        .all()
    )
    out = []
    for r in rows:
        _reap_orphaned_run(db, r)
        out.append(serialize_run_list_item(r))
    return out


def get_run_payload(db: Session, run_id: str, brand: Optional[Brand] = None) -> Dict[str, Any]:
    run = _require_run(db, run_id)
    _reap_orphaned_run(db, run)
    if brand is None:
        brand = db.query(Brand).filter(Brand.id == run.brand_id).first()
    return serialize_run(run, brand=brand)


def _touch_progress(run: ContentGapRun, step: str, payload: Dict[str, Any]) -> None:
    prog = dict(run.step_progress or {}) if isinstance(run.step_progress, dict) else {}
    prog[step] = {**payload, "updated_at": _now().isoformat()}
    run.step_progress = prog
    flag_modified(run, "step_progress")
    run.updated_at = _now()


def step1_extract(
    db: Session,
    brand: Brand,
    *,
    admin_user_id: str,
    country_iso: Optional[str] = None,
    extra_keywords: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    db.refresh(brand)
    cc = (country_iso or brand.country_iso or "US").strip().upper()[:2]
    extras = [str(x).strip() for x in (extra_keywords or []) if str(x).strip()]
    rows, stats = extract_candidates_for_brand(
        brand, extras, max_candidates=_max_candidates(), country_iso=cc
    )
    run = ContentGapRun(
        brand_id=brand.id,
        admin_user_id=admin_user_id,
        country_iso=cc,
        status=STATUS_EXTRACTED,
        current_step=1,
        extra_seed_keywords=extras,
        cost_summary=empty_cost(),
        step_progress={"extract": {"stats": stats}},
    )
    db.add(run)
    db.flush()
    for row in rows:
        db.add(
            ContentGapKeyword(
                run_id=run.id,
                keyword=row["keyword"],
                keyword_norm=row["keyword_norm"],
                origins=row["origins"],
                origin_examples=row.get("origin_examples") or {},
                approved=True,
            )
        )
    _trim_old_runs(db, brand.id)
    db.commit()
    run = _require_run(db, run.id)
    return serialize_run(run, brand=brand)


def patch_keyword_flags(
    db: Session,
    run: ContentGapRun,
    *,
    approved_ids: Optional[Sequence[str]] = None,
    selected_serp_ids: Optional[Sequence[str]] = None,
    selected_idea_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    if run.status in RUNNING:
        raise ValueError("Esperá a que termine el paso en curso")
    kws = list(run.keywords or [])
    if approved_ids is not None:
        want = {str(x) for x in approved_ids}
        for kw in kws:
            kw.approved = kw.id in want
    if selected_serp_ids is not None:
        want = {str(x) for x in selected_serp_ids}
        for kw in kws:
            kw.selected_for_serp = kw.id in want
    if selected_idea_ids is not None:
        want = {str(x) for x in selected_idea_ids}
        for kw in kws:
            kw.selected_for_ideas = kw.id in want
    run.updated_at = _now()
    db.commit()
    return serialize_run(run)


def _index_by_fold(items: Sequence[Dict[str, Any]], key_field: str = "keyword") -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for it in items:
        k = fold_keyword(str(it.get(key_field) or ""))
        if k and k not in out:
            out[k] = it
    return out


def _execute_step2(run_id: str) -> None:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        run = _require_run(db, run_id)
        kws = [k for k in (run.keywords or []) if k.approved]
        texts = [k.keyword for k in kws]
        _touch_progress(run, "volume", {"status": "running", "total": len(texts), "done": 0})
        db.commit()

        _raise_if_cancelled(run_id)
        dfs_out = dfs.fetch_google_ads_search_volume(texts, run.country_iso)
        _raise_if_cancelled(run_id)
        ah_out = fetch_keywords_explorer_overview(texts, run.country_iso)
        _raise_if_cancelled(run_id)
        dfs_map = _index_by_fold(dfs_out.get("items") or [])
        ah_map = _index_by_fold(ah_out.get("items") or [])
        n = max(len(kws), 1)
        dfs_cost = float(dfs_out.get("cost_usd") or 0)
        ah_units = float(ah_out.get("units") or 0)
        per_dfs = dfs_cost / n
        per_ah = ah_units / n

        payload_rows = []
        for kw in kws:
            d = dfs_map.get(kw.keyword_norm) or dfs_map.get(fold_keyword(kw.keyword)) or {}
            a = ah_map.get(kw.keyword_norm) or ah_map.get(fold_keyword(kw.keyword)) or {}
            kw.dfseo_volume = d.get("search_volume")
            kw.dfseo_cpc = d.get("cpc")
            kw.dfseo_competition = d.get("competition")
            kw.dfseo_cost_usd = round(per_dfs, 6)
            kw.ahrefs_volume = a.get("volume")
            kw.ahrefs_cpc = a.get("cpc")
            kw.ahrefs_units = round(float(a.get("units") or per_ah), 4)
            metrics = apply_volume_metrics(
                {"dfseo_volume": kw.dfseo_volume, "ahrefs_volume": kw.ahrefs_volume}
            )
            kw.combined_volume = metrics["combined_volume"]
            kw.volume_delta_pct = metrics["volume_delta_pct"]
            payload_rows.append(
                {
                    "id": kw.id,
                    "keyword": kw.keyword,
                    "keyword_norm": kw.keyword_norm,
                    "dfseo_volume": kw.dfseo_volume,
                    "ahrefs_volume": kw.ahrefs_volume,
                    "combined_volume": kw.combined_volume,
                }
            )

        ranked = rank_by_combined_volume(payload_rows)
        rank_by_id = {r["id"]: r["rank_in_volume"] for r in ranked}
        top_ids = {r["id"] for r in select_top_for_serp(ranked, limit=TOP_VOLUME_N)}
        for kw in run.keywords or []:
            kw.rank_in_volume = rank_by_id.get(kw.id)
            kw.selected_for_serp = kw.id in top_ids

        run.cost_summary = _merge_cost(
            run,
            {"dfseo_volume_usd": dfs_cost, "ahrefs_volume_units": ah_units},
            replace=True,
        )
        flag_modified(run, "cost_summary")
        warnings = [m for m in (dfs_out.get("error"), ah_out.get("error")) if m]
        ads_zero = [
            kw.keyword
            for kw in kws
            if kw.dfseo_volume is not None and int(kw.dfseo_volume) == 0
        ]
        if ads_zero:
            sample = ", ".join(ads_zero[:8])
            extra = f" (+{len(ads_zero) - 8})" if len(ads_zero) > 8 else ""
            warnings.append(
                "Google Ads no publica volumen para "
                f"{len(ads_zero)} keyword(s): {sample}{extra}. "
                "Ahrefs sí puede estimar; DFS Labs tampoco las tiene."
            )
        _touch_progress(
            run,
            "volume",
            {
                "status": "done",
                "total": len(texts),
                "done": len(texts),
                "warnings": warnings,
                "dfseo_configured": dfs.configured(),
                "ahrefs_configured": ahrefs_api_configured(),
                "dfseo_rows": len(dfs_out.get("items") or []),
                "dfseo_zero_volume": len(ads_zero),
            },
        )
        run.status = STATUS_VOLUME_DONE
        run.current_step = 2
        run.error_message = None
        db.commit()
    except _Cancelled:
        logger.info("content-gap step2 stopped run=%s", run_id)
        _commit_stop(db, run_id)
    except Exception as e:
        logger.exception("content-gap step2 failed run=%s", run_id)
        db.rollback()
        try:
            run = db.query(ContentGapRun).filter(ContentGapRun.id == run_id).first()
            if run:
                run.status = STATUS_FAILED
                run.error_message = str(e)[:800]
                run.updated_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _thread_guard:
            _active_run_ids.discard(run_id)
        _clear_cancel(run_id)


def _commit_stop(db: Session, run_id: str) -> None:
    try:
        db.rollback()
    except Exception:
        pass
    try:
        run = db.query(ContentGapRun).filter(ContentGapRun.id == run_id).first()
        if run and run.status in RUNNING:
            _apply_stop(run)
            db.commit()
    except Exception:
        logger.exception("content-gap stop persist failed run=%s", run_id)
        db.rollback()


def _host(url: str) -> str:
    host = domain_from_brand_url(url)
    if host:
        return host
    try:
        p = urlparse(url)
        h = (p.netloc or "").lower()
        if h.startswith("www."):
            h = h[4:]
        return h
    except Exception:
        return ""


def _execute_step3(run_id: str) -> None:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        run = _require_run(db, run_id)
        targets = [k for k in (run.keywords or []) if k.selected_for_serp]
        if not targets:
            ranked = rank_by_combined_volume(
                [
                    {
                        "id": k.id,
                        "keyword": k.keyword,
                        "keyword_norm": k.keyword_norm,
                        "dfseo_volume": k.dfseo_volume,
                        "ahrefs_volume": k.ahrefs_volume,
                        "combined_volume": k.combined_volume,
                    }
                    for k in (run.keywords or [])
                    if k.approved
                ]
            )
            top_ids = {r["id"] for r in select_top_for_serp(ranked, limit=TOP_VOLUME_N)}
            targets = [k for k in (run.keywords or []) if k.id in top_ids]
            for k in run.keywords or []:
                k.selected_for_serp = k.id in top_ids

        loc, lang = dfs.ads_location_language(run.country_iso)
        serp_n = len(targets)
        sec_per_kw = float(os.getenv("CONTENT_GAP_SERP_SEC_PER_KW", "12"))
        started_at = _now()
        _touch_progress(
            run,
            "serp",
            {
                "status": "running",
                "total": serp_n,
                "done": 0,
                "started_at": started_at.isoformat(),
                "sec_per_kw": sec_per_kw,
                "eta_seconds": int(max(0, serp_n * sec_per_kw)),
            },
        )
        db.commit()

        organic_by_kw: Dict[str, List[Dict[str, Any]]] = {}
        serp_cost = 0.0
        for i, kw in enumerate(targets):
            _raise_if_cancelled(run_id)
            serp = dfs.serp_google_organic(
                kw.keyword,
                loc,
                lang,
                depth=10,
                timeout_s=float(os.getenv("CONTENT_GAP_SERP_TIMEOUT", "90")),
            )
            # serp_google_organic already records DFS cost via _post_json; we still
            # approximate from pricing if the live payload wasn't captured here.
            organic_by_kw[kw.id] = dfs.extract_organic_top10(serp)
            if serp is not None:
                serp_cost += float(pricing_config().get("dataforseo_serp_usd_per_request") or 0.002)
            done = i + 1
            elapsed = (_now() - started_at).total_seconds()
            observed = elapsed / max(done, 1)
            _touch_progress(
                run,
                "serp",
                {
                    "status": "running",
                    "total": serp_n,
                    "done": done,
                    "started_at": started_at.isoformat(),
                    "sec_per_kw": round(observed, 1),
                    "elapsed_seconds": int(elapsed),
                    "eta_seconds": int(max(0, observed * (serp_n - done))),
                },
            )
            db.commit()

        _raise_if_cancelled(run_id)
        domains: List[str] = []
        seen_d: Set[str] = set()
        for rows in organic_by_kw.values():
            for row in rows:
                d = (row.get("domain") or _host(row.get("url") or "")).lower()
                if d and d not in seen_d:
                    seen_d.add(d)
                    domains.append(d)

        bulk = dfs.fetch_bulk_ranks(domains)
        dfs_ranks = {k.lower(): v for k, v in (bulk.get("ranks") or {}).items()}
        bulk_cost = float(bulk.get("cost_usd") or 0)

        dr_cache: Dict[str, Optional[float]] = {}
        dr_calls = 0
        fetch_ur = (os.getenv("CONTENT_GAP_FETCH_UR") or "").strip().lower() in ("1", "true", "yes")
        for d in domains:
            _raise_if_cancelled(run_id)
            dr_cache[d] = fetch_current_domain_rating(d)
            dr_calls += 1

        dr_units = dr_calls * float(pricing_config().get("ahrefs_credits_per_request") or 50)

        existing = {
            row.keyword_id: row
            for row in db.query(ContentGapSerpAnalysis).filter(ContentGapSerpAnalysis.run_id == run.id).all()
        }
        idea_candidates = []
        for kw in targets:
            urls = []
            auths = []
            for row in organic_by_kw.get(kw.id) or []:
                domain = (row.get("domain") or _host(row.get("url") or "")).lower()
                dr = dr_cache.get(domain)
                dfs_rank = dfs_ranks.get(domain)
                item = {
                    **row,
                    "domain": domain,
                    "dr": dr,
                    "ur": None,
                    "dfs_rank": dfs_rank,
                }
                urls.append(item)
                auths.append({"dr": dr, "dfs_rank": dfs_rank})
            scored = opportunity_from_top10(auths)
            rec = existing.get(kw.id)
            if rec is None:
                rec = ContentGapSerpAnalysis(run_id=run.id, keyword_id=kw.id)
                db.add(rec)
            rec.top_10_urls = urls
            rec.avg_dr = scored["avg_dr"]
            rec.min_dr = scored["min_dr"]
            rec.weak_domains_count = scored["weak_domains_count"]
            rec.easy_opportunity_flag = scored["easy_opportunity_flag"]
            rec.opportunity_status = scored["opportunity_status"]
            rec.dfseo_serp_cost_usd = round(serp_cost / max(len(targets), 1), 6)
            rec.ahrefs_units = round(dr_units / max(len(domains), 1), 4) if domains else 0.0
            idea_candidates.append(
                {
                    "id": kw.id,
                    "keyword": kw.keyword,
                    "keyword_norm": kw.keyword_norm,
                    "combined_volume": kw.combined_volume,
                    "opportunity_status": scored["opportunity_status"],
                }
            )

        top_idea_ids = {r["id"] for r in select_top_for_ideas(idea_candidates, limit=TOP_IDEAS_N)}
        for kw in run.keywords or []:
            kw.selected_for_ideas = kw.id in top_idea_ids

        run.cost_summary = _merge_cost(
            run,
            {
                "dfseo_serp_usd": serp_cost,
                "dfseo_bulk_ranks_usd": bulk_cost,
                "ahrefs_dr_units": dr_units,
            },
            replace=True,
        )
        flag_modified(run, "cost_summary")
        _touch_progress(
            run,
            "serp",
            {
                "status": "done",
                "total": len(targets),
                "done": len(targets),
                "domains": len(domains),
                "url_rating": fetch_ur,
                "warnings": [bulk.get("error")] if bulk.get("error") else [],
            },
        )
        run.status = STATUS_SERP_DONE
        run.current_step = 3
        run.error_message = None
        db.commit()
    except _Cancelled:
        logger.info("content-gap step3 stopped run=%s", run_id)
        _commit_stop(db, run_id)
    except Exception as e:
        logger.exception("content-gap step3 failed run=%s", run_id)
        db.rollback()
        try:
            run = db.query(ContentGapRun).filter(ContentGapRun.id == run_id).first()
            if run:
                run.status = STATUS_FAILED
                run.error_message = str(e)[:800]
                run.updated_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _thread_guard:
            _active_run_ids.discard(run_id)
        _clear_cancel(run_id)


def _execute_step4(run_id: str) -> None:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        run = _require_run(db, run_id)
        brand = db.query(Brand).filter(Brand.id == run.brand_id).first()
        targets = [
            k
            for k in (run.keywords or [])
            if k.selected_for_ideas
            and str(getattr(k.serp, "opportunity_status", None) or "").strip().lower() in IDEA_OPPORTUNITIES
        ]
        if not targets:
            packed = []
            for k in run.keywords or []:
                if not k.serp:
                    continue
                packed.append(
                    {
                        "id": k.id,
                        "keyword": k.keyword,
                        "keyword_norm": k.keyword_norm,
                        "combined_volume": k.combined_volume,
                        "opportunity_status": k.serp.opportunity_status,
                        "avg_dr": k.serp.avg_dr,
                    }
                )
            top_ids = {r["id"] for r in select_top_for_ideas(packed, limit=TOP_IDEAS_N)}
            targets = [k for k in (run.keywords or []) if k.id in top_ids]
            for k in run.keywords or []:
                k.selected_for_ideas = k.id in top_ids
        _touch_progress(run, "ideas", {"status": "running", "total": len(targets), "done": 0})
        db.commit()

        prompts = [p.text for p in active_analysis_prompts(brand)] if brand else []
        payload = [
            {
                "id": k.id,
                "keyword": k.keyword,
                "combined_volume": k.combined_volume,
                "opportunity_status": k.serp.opportunity_status if k.serp else None,
                "avg_dr": k.serp.avg_dr if k.serp else None,
            }
            for k in targets
        ]
        _raise_if_cancelled(run_id)
        ideas = generate_blueprints(
            payload,
            brand_name=(getattr(brand, "official_name", None) or domain_from_brand_url(getattr(brand, "url", "") or "") or "marca"),
            country_iso=run.country_iso,
            prompt_texts=prompts,
        )
        existing = {
            row.keyword_id: row
            for row in db.query(ContentGapIdea).filter(ContentGapIdea.run_id == run.id).all()
        }
        used_openai = False
        for idea in ideas:
            kid = idea.get("keyword_id")
            rec = existing.get(kid)
            if rec is None:
                rec = ContentGapIdea(run_id=run.id, keyword_id=kid)
                db.add(rec)
            rec.blog = { **(idea.get("blog") or {}), "intent": idea.get("intent") }
            rec.video = idea.get("video")
            rec.carousel = idea.get("carousel")
            rec.model = idea.get("model")
            rec.generated_at = _now()
            if idea.get("copy_source") == "openai":
                used_openai = True

        run.cost_summary = _merge_cost(run, {"openai_calls": 1 if used_openai else 0})
        flag_modified(run, "cost_summary")
        _touch_progress(run, "ideas", {"status": "done", "total": len(targets), "done": len(targets)})
        run.status = STATUS_IDEAS_DONE
        run.current_step = 4
        run.error_message = None
        db.commit()
    except _Cancelled:
        logger.info("content-gap step4 stopped run=%s", run_id)
        _commit_stop(db, run_id)
    except Exception as e:
        logger.exception("content-gap step4 failed run=%s", run_id)
        db.rollback()
        try:
            run = db.query(ContentGapRun).filter(ContentGapRun.id == run_id).first()
            if run:
                run.status = STATUS_FAILED
                run.error_message = str(e)[:800]
                run.updated_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _thread_guard:
            _active_run_ids.discard(run_id)
        _clear_cancel(run_id)


def _spawn(run_id: str, target) -> None:
    with _thread_guard:
        if run_id in _active_run_ids:
            raise ValueError("Esta corrida ya tiene un paso en ejecución")
        _active_run_ids.add(run_id)
        _cancel_ids.discard(run_id)
    t = threading.Thread(target=target, args=(run_id,), daemon=True, name=f"content-gap-{run_id[:8]}")
    t.start()


def stop_run(db: Session, run: ContentGapRun) -> Dict[str, Any]:
    """Stop a running step. If the worker is already dead, unblocks immediately."""
    if run.status not in RUNNING:
        return serialize_run(run)
    _request_cancel(run.id)
    with _thread_guard:
        alive = run.id in _active_run_ids
    if not alive:
        _apply_stop(run)
        _clear_cancel(run.id)
        db.commit()
        db.refresh(run)
        return serialize_run(run)
    _touch_progress(
        run,
        _step_key_for_status(run.status),
        {
            **(dict((run.step_progress or {}).get(_step_key_for_status(run.status)) or {})),
            "status": "stopping",
        },
    )
    run.error_message = "Deteniendo…"
    db.commit()
    return serialize_run(run)


def start_step2(db: Session, run: ContentGapRun, keyword_ids: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    _reap_orphaned_run(db, run)
    if run.status in RUNNING:
        raise ValueError("Esperá a que termine el paso en curso")
    if keyword_ids is not None:
        want = {str(x) for x in keyword_ids}
        for kw in run.keywords or []:
            kw.approved = kw.id in want
    approved = [k for k in (run.keywords or []) if k.approved]
    if not approved:
        raise ValueError("Seleccioná al menos una keyword")
    run.status = STATUS_VOLUME_RUNNING
    run.current_step = 2
    run.error_message = None
    run.updated_at = _now()
    db.commit()
    _spawn(run.id, _execute_step2)
    return serialize_run(run)


def start_step3(db: Session, run: ContentGapRun, keyword_ids: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    _reap_orphaned_run(db, run)
    if run.status in RUNNING:
        raise ValueError("Esperá a que termine el paso en curso")
    if keyword_ids is not None:
        want = {str(x) for x in keyword_ids}
        for kw in run.keywords or []:
            kw.selected_for_serp = kw.id in want
    elif not any(k.selected_for_serp for k in (run.keywords or [])):
        raise ValueError("Corré el paso 2 (volumen) antes del análisis SERP, o elegí keywords a mano")
    if keyword_ids is None and _serp_results_ready(run):
        run.status = STATUS_SERP_DONE
        run.current_step = 3
        run.error_message = None
        run.updated_at = _now()
        db.commit()
        return serialize_run(run)
    run.status = STATUS_SERP_RUNNING
    run.current_step = 3
    run.error_message = None
    run.updated_at = _now()
    db.commit()
    _spawn(run.id, _execute_step3)
    return serialize_run(run)


def start_step4(db: Session, run: ContentGapRun, keyword_ids: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    _reap_orphaned_run(db, run)
    if run.status in RUNNING:
        raise ValueError("Esperá a que termine el paso en curso")
    if keyword_ids is not None:
        want = {str(x) for x in keyword_ids}
        for kw in run.keywords or []:
            kw.selected_for_ideas = kw.id in want
    elif not any(k.selected_for_ideas for k in (run.keywords or [])):
        raise ValueError("Corré el paso 3 (SERP) antes de generar ideas, o elegí hasta 5 keywords a mano")
    run.status = STATUS_IDEAS_RUNNING
    run.current_step = 4
    run.error_message = None
    run.updated_at = _now()
    db.commit()
    _spawn(run.id, _execute_step4)
    return serialize_run(run)
