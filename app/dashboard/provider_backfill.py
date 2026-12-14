"""
Completa un análisis ya cerrado con un solo proveedor (Perplexity).

No crea un scan nuevo: agrega o reemplaza las filas de ese proveedor y deja
intactos ChatGPT, AI Overview, Gemini y el resto. Después recalcula visibilidad
y competidores sobre todas las respuestas del mismo análisis.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.analytics import (
    compute_visibility,
    extract_competitors_from_responses,
    get_brand_mention_and_position_batch,
)
from app.dashboard.cloro_api import CloroPoolTimeout, run_queries_concurrent
from app.dashboard.llm_scan_config import perplexity_via_dataforseo, runs_per_llm_for_scan
from app.dashboard.models import RawResponse, Scan, ScanResult
from app.setup.models import AnalysisPrompt, Brand

logger = logging.getLogger(__name__)

BACKFILL_PROVIDER = "perplexity"
# Un análisis grande puede tardar; no arrancar otro hasta que este plazo pase
# si el proceso murió con el estado «running».
BACKFILL_STALE_SECONDS = 4 * 60 * 60
_VISIBILITY_KEYS = (
    "total_queries",
    "mentions_count",
    "prompts_with_mention",
    "total_prompts",
    "avg_position",
    "by_provider",
)
_lock = threading.Lock()
_IN_FLIGHT: set[str] = set()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _summary(scan: Scan) -> Dict[str, Any]:
    return dict(scan.summary) if isinstance(scan.summary, dict) else {}


def _backfill_blob(scan: Scan) -> Optional[dict]:
    blob = _summary(scan).get("provider_backfill")
    return blob if isinstance(blob, dict) else None


def backfill_is_active(scan: Scan) -> bool:
    blob = _backfill_blob(scan)
    if not blob or blob.get("status") != "running" or blob.get("provider") != BACKFILL_PROVIDER:
        return False
    started = blob.get("started_at")
    if not started:
        return True
    try:
        dt = datetime.fromisoformat(str(started).replace("Z", "+00:00"))
    except ValueError:
        return True
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() < BACKFILL_STALE_SECONDS


def _scan_ready(scan: Scan) -> Optional[str]:
    if scan.finished_at is None:
        return "scan_not_completed"
    status = (getattr(scan, "execution_status", None) or "").strip()
    if status and status != "completed":
        return "scan_not_completed"
    if _summary(scan).get("error"):
        return "scan_not_completed"
    return None


def _item_text(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    for key in ("text", "answer"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def prompts_in_scan(db: Session, scan: Scan) -> List[Tuple[str, str]]:
    """
    Prompts que ya tienen resultados en este análisis.
    El texto es el que se envió (RawResponse), no una edición posterior del prompt.
    """
    rows = (
        db.query(ScanResult.prompt_id, ScanResult.provider, RawResponse.prompt)
        .outerjoin(RawResponse, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan.id)
        .order_by(ScanResult.prompt_id, ScanResult.provider, ScanResult.run_index)
        .all()
    )
    chosen: Dict[str, Tuple[str, str]] = {}
    for prompt_id, provider, prompt in rows:
        text = (prompt or "").strip()
        if not text:
            continue
        prev = chosen.get(prompt_id)
        prov = (provider or "").strip().lower()
        if prev is None or (prev[1] == BACKFILL_PROVIDER and prov != BACKFILL_PROVIDER):
            chosen[prompt_id] = (text, prov)
    if not chosen:
        return []
    order_rows = (
        db.query(AnalysisPrompt.id, AnalysisPrompt.order)
        .filter(AnalysisPrompt.id.in_(list(chosen.keys())))
        .all()
    )
    order_map = {pid: order for pid, order in order_rows}
    ordered = sorted(chosen.items(), key=lambda item: (order_map.get(item[0], 10**9), item[0]))
    return [(pid, text) for pid, (text, _prov) in ordered]


def _load_brand(db: Session, scan: Scan) -> Optional[Brand]:
    return (
        db.query(Brand)
        .options(joinedload(Brand.variations))
        .filter(Brand.id == scan.brand_id)
        .first()
    )


def _variations(brand: Brand) -> List[str]:
    return [v.variation for v in brand.variations if (v.variation or "").strip()]


def _write_summary(scan: Scan, summary: Dict[str, Any]) -> None:
    scan.summary = summary
    flag_modified(scan, "summary")


def _set_backfill(scan: Scan, **fields: Any) -> None:
    summary = _summary(scan)
    blob = dict(summary.get("provider_backfill") or {}) if isinstance(summary.get("provider_backfill"), dict) else {}
    blob["provider"] = BACKFILL_PROVIDER
    blob.update(fields)
    summary["provider_backfill"] = blob
    _write_summary(scan, summary)


def prepare_perplexity_backfill(db: Session, scan_id: str) -> Dict[str, Any]:
    """Valida y marca el análisis como backfill en curso. No llama a Perplexity."""
    sid = (scan_id or "").strip()
    if not sid:
        return {"error": "missing_scan_id"}
    if not perplexity_via_dataforseo():
        return {"error": "perplexity_not_dataforseo"}
    scan = db.query(Scan).filter(Scan.id == sid).first()
    if not scan:
        return {"error": "scan_not_found"}
    ready_err = _scan_ready(scan)
    if ready_err:
        return {"error": ready_err}
    brand = _load_brand(db, scan)
    if not brand:
        return {"error": "brand_not_found"}
    if not _variations(brand):
        return {"error": "no_variations"}
    prompts = prompts_in_scan(db, scan)
    if not prompts:
        return {"error": "no_prompts"}
    with _lock:
        if sid in _IN_FLIGHT or backfill_is_active(scan):
            return {"error": "already_running"}
        _IN_FLIGHT.add(sid)
    runs = runs_per_llm_for_scan(scan, brand, db=db)
    _set_backfill(
        scan,
        status="running",
        started_at=_now_iso(),
        finished_at=None,
        prompts=len(prompts),
        runs_per_llm=runs,
        tasks=len(prompts) * runs,
        saved=0,
        failed=0,
        error=None,
    )
    try:
        db.commit()
    except Exception:
        release_backfill_flight(sid)
        raise
    return {
        "ok": True,
        "status": "started",
        "scan_id": sid,
        "brand_id": brand.id,
        "prompts": len(prompts),
        "runs_per_llm": runs,
        "tasks": len(prompts) * runs,
    }


def release_backfill_flight(scan_id: str) -> None:
    with _lock:
        _IN_FLIGHT.discard((scan_id or "").strip())


def _delete_perplexity_pair(db: Session, scan_id: str, prompt_id: str, run_index: int) -> None:
    rows = (
        db.query(ScanResult)
        .filter(
            ScanResult.scan_id == scan_id,
            ScanResult.prompt_id == prompt_id,
            ScanResult.provider == BACKFILL_PROVIDER,
            ScanResult.run_index == run_index,
        )
        .all()
    )
    for row in rows:
        db.query(RawResponse).filter(RawResponse.scan_result_id == row.id).delete(synchronize_session=False)
        db.delete(row)


def _apply_visibility(scan: Scan, visibility_pct: float, summary_new: dict) -> None:
    summary = _summary(scan)
    for key in _VISIBILITY_KEYS:
        if key in summary_new:
            summary[key] = summary_new[key]
    if visibility_pct is not None and float(visibility_pct) <= 0:
        summary["zero_visibility_tutorial"] = True
    else:
        summary.pop("zero_visibility_tutorial", None)
    scan.visibility_pct = visibility_pct
    _write_summary(scan, summary)


def _apply_competitors(scan: Scan, payload: tuple) -> None:
    competitors, by_prompt, by_provider, by_prompt_by_provider = payload
    summary = _summary(scan)
    summary["competitors"] = competitors
    summary["competitors_by_prompt"] = by_prompt
    summary["competitors_by_provider"] = by_provider
    summary["competitors_by_prompt_by_provider"] = by_prompt_by_provider
    _write_summary(scan, summary)


def execute_perplexity_backfill(db: Session, scan_id: str) -> Dict[str, Any]:
    """
    Consulta Perplexity para los prompts de este scan y persiste solo esas filas.
    Si ninguna respuesta sirve, no borra datos previos.
    """
    sid = (scan_id or "").strip()
    scan = db.query(Scan).filter(Scan.id == sid).first()
    if not scan:
        return {"error": "scan_not_found"}
    brand = _load_brand(db, scan)
    if not brand:
        return {"error": "brand_not_found"}
    variations = _variations(brand)
    prompts = prompts_in_scan(db, scan)
    if not prompts or not variations:
        _set_backfill(scan, status="failed", finished_at=_now_iso(), error="sin prompts o variaciones")
        db.commit()
        return {"error": "no_prompts"}

    runs = runs_per_llm_for_scan(scan, brand, db=db)
    tasks = [
        (pid, text, BACKFILL_PROVIDER, run_index)
        for pid, text in prompts
        for run_index in range(1, runs + 1)
    ]
    from app.dashboard.run_scan import _scan_max_runtime_seconds

    deadline = time.monotonic() + _scan_max_runtime_seconds(for_admin=True)
    try:
        results = run_queries_concurrent(
            brand.country_iso,
            tasks,
            deadline_monotonic=deadline,
            scan_id=sid,
            scan_source=getattr(scan, "source", None),
            db=db,
        )
    except CloroPoolTimeout as exc:
        logger.warning("Backfill Perplexity timeout scan=%s: %s", sid, exc)
        db.rollback()
        scan = db.query(Scan).filter(Scan.id == sid).first()
        if scan:
            _set_backfill(scan, status="failed", finished_at=_now_iso(), error="tiempo máximo superado")
            db.commit()
        return {"error": "timeout", "scan_id": sid}
    except Exception as exc:
        logger.exception("Backfill Perplexity falló al consultar scan=%s", sid)
        db.rollback()
        scan = db.query(Scan).filter(Scan.id == sid).first()
        if scan:
            _set_backfill(scan, status="failed", finished_at=_now_iso(), error=str(exc)[:500])
            db.commit()
        return {"error": "query_failed", "scan_id": sid}

    db.refresh(scan)
    ok_rows: List[Tuple[str, str, int, dict, str]] = []
    failed = 0
    for prompt_id, prompt_text, _provider, run_index, item in results:
        if not isinstance(item, dict) or item.get("success") is False:
            failed += 1
            continue
        body = _item_text(item)
        if not body:
            failed += 1
            continue
        ok_rows.append((prompt_id, prompt_text, int(run_index), item, body))

    if not ok_rows:
        _set_backfill(
            scan,
            status="failed",
            finished_at=_now_iso(),
            prompts=len(prompts),
            runs_per_llm=runs,
            saved=0,
            failed=failed,
            error="Perplexity no devolvió respuestas",
        )
        db.commit()
        return {"error": "no_results", "scan_id": sid, "failed": failed}

    texts = [body for *_rest, body in ok_rows]
    mentions = get_brand_mention_and_position_batch(texts, variations)
    if len(mentions) != len(ok_rows):
        _set_backfill(scan, status="failed", finished_at=_now_iso(), error="error al detectar menciones")
        db.commit()
        return {"error": "batch_len_mismatch", "scan_id": sid}

    from app.dashboard.cloro_query_fanout import (
        FANOUT_FETCH_PROVIDERS,
        _queries_from_stored_extracts,
        load_brand_fanout_cache,
        save_brand_fanout_cache,
        upsert_fanout_in_cache,
    )

    fanout_cache = load_brand_fanout_cache(brand)
    saved = 0
    for (prompt_id, prompt_text, run_index, item, body), (mentioned, position) in zip(ok_rows, mentions):
        _delete_perplexity_pair(db, sid, prompt_id, run_index)
        db.flush()
        scan_result = ScanResult(
            scan_id=sid,
            prompt_id=prompt_id,
            provider=BACKFILL_PROVIDER,
            run_index=run_index,
            brand_mentioned=bool(mentioned),
            position=position,
            raw_text=body,
        )
        db.add(scan_result)
        db.flush()
        extracts = item.get("cloro_extracts") if isinstance(item, dict) else None
        raw_row = RawResponse(
            scan_result_id=scan_result.id,
            provider=BACKFILL_PROVIDER,
            prompt=prompt_text,
            response_text=body,
            sources=item.get("sources") if isinstance(item, dict) else None,
            cloro_extracts=extracts,
        )
        db.add(raw_row)
        db.flush()
        saved += 1
        queries = _queries_from_stored_extracts(extracts)
        if queries and BACKFILL_PROVIDER in FANOUT_FETCH_PROVIDERS:
            upsert_fanout_in_cache(
                fanout_cache,
                prompt_id=prompt_id,
                prompt_text=prompt_text,
                provider=BACKFILL_PROVIDER,
                queries=queries,
                source="scan",
                scan_id=sid,
                run_index=run_index,
                raw_response_id=raw_row.id,
            )
    save_brand_fanout_cache(db, brand, fanout_cache)

    visibility_pct, summary_new = compute_visibility(db, sid)
    _apply_visibility(scan, visibility_pct, dict(summary_new or {}))
    try:
        _apply_competitors(
            scan,
            extract_competitors_from_responses(db, sid, variations, top_n=10, brand_url=brand.url),
        )
    except Exception:
        logger.exception("Competidores post-backfill Perplexity scan=%s", sid)

    scan.sources_analysis_cache = None
    flag_modified(scan, "sources_analysis_cache")
    from app.dashboard.panel_cache import invalidate_panel_cache

    invalidate_panel_cache(scan)
    flag_modified(scan, "panel_cache")
    _set_backfill(
        scan,
        status="completed",
        finished_at=_now_iso(),
        prompts=len(prompts),
        runs_per_llm=runs,
        saved=saved,
        failed=failed,
        error=None,
    )
    db.commit()

    try:
        from app.dashboard.sources_panel import _schedule_sources_panel_rebuild

        _schedule_sources_panel_rebuild(sid)
    except Exception:
        logger.warning("No se pudo reconstruir fuentes tras backfill Perplexity scan=%s", sid, exc_info=True)

    return {
        "ok": True,
        "scan_id": sid,
        "saved": saved,
        "failed": failed,
        "visibility_pct": scan.visibility_pct,
    }


def mark_backfill_failed(scan_id: str, message: str) -> None:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        scan = db.query(Scan).filter(Scan.id == (scan_id or "").strip()).first()
        if not scan:
            return
        _set_backfill(scan, status="failed", finished_at=_now_iso(), error=(message or "")[:500])
        db.commit()
    except Exception:
        logger.exception("No se pudo marcar backfill Perplexity como fallido scan=%s", scan_id)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def perplexity_backfill_background_task(scan_id: str, actor_user_id: Optional[str] = None) -> None:
    from app.audit.service import record_audit_event
    from app.dashboard.scan_api_costs import persist_scan_api_costs, scan_cost_tracking
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        with scan_cost_tracking(scan_id):
            out = execute_perplexity_backfill(db, scan_id)
        try:
            persist_scan_api_costs(db, scan_id, additive=True)
        except Exception:
            logger.exception("Costos API post-backfill Perplexity scan=%s", scan_id)
        record_audit_event(
            category="scan",
            action="scan.perplexity_backfill_completed",
            actor_user_id=actor_user_id,
            resource_type="scan",
            resource_id=scan_id,
            detail={
                "provider": BACKFILL_PROVIDER,
                "saved": out.get("saved"),
                "failed": out.get("failed"),
                "error": out.get("error"),
            },
        )
    except Exception as exc:
        logger.exception("Backfill Perplexity scan=%s", scan_id)
        try:
            db.rollback()
        except Exception:
            pass
        mark_backfill_failed(scan_id, str(exc))
    finally:
        db.close()
        release_backfill_flight(scan_id)
