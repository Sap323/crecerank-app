"""Persistencia incremental y progreso de análisis fast_scan (trial + botón admin)."""
from __future__ import annotations

import logging
import threading
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.llm_scan_config import RUNS_PER_LLM, clamp_runs_per_llm
from app.dashboard.models import RawResponse, Scan, ScanResult
from app.database import SessionLocal

logger = logging.getLogger(__name__)

_PERSIST_LOCKS: Dict[str, threading.Lock] = {}
_PERSIST_LOCKS_GUARD = threading.Lock()
_GEO_THREADS: Dict[str, threading.Thread] = {}
_GEO_THREADS_GUARD = threading.Lock()


def _lock_for_scan(scan_id: str) -> threading.Lock:
    with _PERSIST_LOCKS_GUARD:
        lock = _PERSIST_LOCKS.get(scan_id)
        if lock is None:
            lock = threading.Lock()
            _PERSIST_LOCKS[scan_id] = lock
        return lock


def start_geo_audit_background(scan_id: str) -> threading.Thread:
    """Auditoría GEO en paralelo a Cloro (no bloquea visibilidad)."""

    def _run() -> None:
        db = SessionLocal()
        try:
            from app.dashboard.run_scan import build_and_store_geo_for_scan

            build_and_store_geo_for_scan(db, scan_id)
        except Exception:
            logger.exception("GEO background falló scan=%s", scan_id)
        finally:
            db.close()
            with _GEO_THREADS_GUARD:
                _GEO_THREADS.pop(scan_id, None)

    t = threading.Thread(target=_run, daemon=True, name=f"geo-fast-{scan_id[:8]}")
    with _GEO_THREADS_GUARD:
        _GEO_THREADS[scan_id] = t
    t.start()
    return t


def join_geo_audit_background(scan_id: str, timeout: Optional[float] = None) -> None:
    with _GEO_THREADS_GUARD:
        t = _GEO_THREADS.get(scan_id)
    if t is not None and t.is_alive():
        t.join(timeout=timeout)


def fast_scan_llm_results_complete(scan: Scan, result_count: int) -> bool:
    """True si Cloro ya persistió todas las tareas esperadas (se puede seguir con competidores/fuentes)."""
    sm = scan.summary if isinstance(getattr(scan, "summary", None), dict) else {}
    prog = sm.get("progressive") if isinstance(sm.get("progressive"), dict) else {}
    try:
        expected = int(prog.get("expected_tasks") or 0)
    except (TypeError, ValueError):
        expected = 0
    try:
        persisted = int(prog.get("persisted_tasks") or 0)
    except (TypeError, ValueError):
        persisted = 0
    if expected <= 0:
        return False
    return max(persisted, int(result_count or 0)) >= expected


def list_orphaned_fast_scan_ids(db: Session) -> List[str]:
    """Fast scans running/finalizing con respuestas Cloro completas y sin worker (reload, OOM)."""
    from sqlalchemy import func

    rows = (
        db.query(Scan)
        .filter(
            Scan.fast_scan.is_(True),
            Scan.finished_at.is_(None),
            Scan.execution_status.in_(("running", "finalizing")),
        )
        .all()
    )
    out: List[str] = []
    for scan in rows:
        nres = int(db.query(func.count(ScanResult.id)).filter(ScanResult.scan_id == scan.id).scalar() or 0)
        if fast_scan_llm_results_complete(scan, nres):
            out.append(scan.id)
    return out


def init_fast_scan_progress(
    db: Session,
    scan: Scan,
    *,
    expected_tasks: int,
    expected_providers: Sequence[str],
    prompt_ids: Sequence[str],
    runs_per_llm: int = RUNS_PER_LLM,
) -> None:
    sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    runs = clamp_runs_per_llm(runs_per_llm)
    sm["runs_per_llm"] = runs
    sm["progressive"] = {
        "expected_tasks": int(expected_tasks),
        "persisted_tasks": 0,
        "expected_providers": [p for p in expected_providers if p],
        "prompt_ids": [str(p) for p in prompt_ids if p],
        "pending_providers": [p for p in expected_providers if p],
        "cloro_done": False,
        "competitors_ready": False,
        "sources_ready": False,
        "content_ready": False,
        "runs_per_llm": runs,
    }
    scan.summary = sm
    flag_modified(scan, "summary")
    db.commit()
    db.refresh(scan)


def pending_providers_from_counts(
    expected_providers: Sequence[str],
    counts: Dict[str, int],
    *,
    runs_per_llm: int = RUNS_PER_LLM,
    prompt_count: int = 1,
    cloro_done: bool = False,
) -> List[str]:
    if cloro_done:
        return []
    needed = max(1, int(runs_per_llm)) * max(1, int(prompt_count) or 1)
    out: List[str] = []
    for p in expected_providers:
        key = (p or "").strip().lower()
        if not key:
            continue
        if int(counts.get(key, 0) or 0) < needed:
            out.append(key)
    return out


def refresh_progressive_from_db(
    db: Session,
    scan: Scan,
    *,
    cloro_done: Optional[bool] = None,
    competitors_ready: Optional[bool] = None,
    sources_ready: Optional[bool] = None,
    content_ready: Optional[bool] = None,
) -> Dict[str, Any]:
    sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    prog = dict(sm.get("progressive") or {}) if isinstance(sm.get("progressive"), dict) else {}
    expected_providers = [
        (p or "").strip().lower()
        for p in (prog.get("expected_providers") or [])
        if (p or "").strip()
    ]
    rows = db.query(ScanResult.provider).filter(ScanResult.scan_id == scan.id).all()
    counts = Counter((p or "").strip().lower() for (p,) in rows if p)
    persisted = int(sum(counts.values()))
    done = bool(prog.get("cloro_done")) if cloro_done is None else bool(cloro_done)
    prompt_ids = [str(x) for x in (prog.get("prompt_ids") or []) if x]
    n_prompts = len(prompt_ids) or 1
    runs = clamp_runs_per_llm(prog.get("runs_per_llm") or sm.get("runs_per_llm") or RUNS_PER_LLM)
    pending = pending_providers_from_counts(
        expected_providers,
        dict(counts),
        runs_per_llm=runs,
        prompt_count=n_prompts,
        cloro_done=done,
    )
    prog["persisted_tasks"] = persisted
    prog["pending_providers"] = pending
    prog["cloro_done"] = done
    prog["runs_per_llm"] = runs
    if sm.get("runs_per_llm") is None:
        sm["runs_per_llm"] = runs
    if competitors_ready is not None:
        prog["competitors_ready"] = bool(competitors_ready)
    if sources_ready is not None:
        prog["sources_ready"] = bool(sources_ready)
    if content_ready is not None:
        prog["content_ready"] = bool(content_ready)
    sm["progressive"] = prog
    scan.summary = sm
    flag_modified(scan, "summary")
    return prog


def _recompute_live_visibility(db: Session, scan: Scan) -> None:
    from app.dashboard.analytics import compute_visibility
    from app.dashboard.cloro_async_activity import merge_summary_preserving_cloro_async

    visibility_pct, summary = compute_visibility(db, scan.id)
    old_sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    summary = merge_summary_preserving_cloro_async(old_sm, dict(summary or {}))
    if isinstance(old_sm.get("progressive"), dict):
        summary["progressive"] = old_sm["progressive"]
    if old_sm.get("brand_url"):
        summary["brand_url"] = old_sm["brand_url"]
    scan.visibility_pct = visibility_pct
    scan.summary = summary
    flag_modified(scan, "summary")
    refresh_progressive_from_db(db, scan)


def persist_incremental_cloro_item(
    scan_id: str,
    prompt_id: str,
    prompt_text: str,
    provider: str,
    run_index: int,
    item: dict,
    variations: Sequence[str],
) -> None:
    """Guarda una respuesta Cloro apenas llega y recalcula visibilidad (sesión corta)."""
    sid = (scan_id or "").strip()
    if not sid:
        return
    lock = _lock_for_scan(sid)
    with lock:
        db = SessionLocal()
        try:
            scan = db.query(Scan).filter(Scan.id == sid).first()
            if not scan or scan.finished_at is not None:
                return
            if getattr(scan, "execution_status", None) == "failed":
                return
            from app.dashboard.run_scan import _extract_item_text
            from app.dashboard.analytics import find_brand_position
            from app.dashboard.cloro_query_fanout import (
                FANOUT_FETCH_PROVIDERS,
                load_brand_fanout_cache,
                save_brand_fanout_cache,
                upsert_fanout_in_cache,
                _queries_from_stored_extracts,
            )
            from app.setup.models import Brand

            prov = (provider or "").strip().lower()
            ri = int(run_index or 1)
            exists = (
                db.query(ScanResult.id)
                .filter(
                    ScanResult.scan_id == sid,
                    ScanResult.prompt_id == prompt_id,
                    ScanResult.provider == prov,
                    ScanResult.run_index == ri,
                )
                .first()
            )
            if exists:
                return

            body = _extract_item_text(item) if isinstance(item, dict) else ""
            mentioned, position = (False, None)
            if (body or "").strip():
                mentioned, position = find_brand_position(body, list(variations or []))

            scan_result = ScanResult(
                scan_id=sid,
                prompt_id=prompt_id,
                provider=prov,
                run_index=ri,
                brand_mentioned=bool(mentioned),
                position=position,
                raw_text=body or (item.get("text") if isinstance(item, dict) else None),
            )
            db.add(scan_result)
            db.flush()
            extracts = item.get("cloro_extracts") if isinstance(item, dict) else None
            raw_row = RawResponse(
                scan_result_id=scan_result.id,
                provider=prov,
                prompt=prompt_text or "",
                response_text=body or "",
                sources=item.get("sources") if isinstance(item, dict) else None,
                cloro_extracts=extracts,
                cloro_task_id=item.get("cloro_task_id") if isinstance(item, dict) else None,
                cloro_request_id=item.get("cloro_request_id") if isinstance(item, dict) else None,
            )
            db.add(raw_row)
            db.flush()
            if prov in FANOUT_FETCH_PROVIDERS:
                brand = db.query(Brand).filter(Brand.id == scan.brand_id).first()
                if brand:
                    queries = _queries_from_stored_extracts(extracts)
                    if queries:
                        fanout_cache = load_brand_fanout_cache(brand)
                        upsert_fanout_in_cache(
                            fanout_cache,
                            prompt_id=prompt_id,
                            prompt_text=prompt_text,
                            provider=prov,
                            queries=queries,
                            source="scan",
                            scan_id=sid,
                            run_index=ri,
                            raw_response_id=raw_row.id,
                        )
                        save_brand_fanout_cache(db, brand, fanout_cache)
            _recompute_live_visibility(db, scan)
            db.commit()
        except Exception:
            logger.exception("persist incremental Cloro falló scan=%s provider=%s", sid, provider)
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            db.close()


def existing_result_keys(db: Session, scan_id: str) -> set:
    rows = (
        db.query(ScanResult.prompt_id, ScanResult.provider, ScanResult.run_index)
        .filter(ScanResult.scan_id == scan_id)
        .all()
    )
    return {(pid, (prov or "").strip().lower(), int(ri)) for pid, prov, ri in rows}


def refine_mentions_openai(db: Session, scan: Scan, variations: List[str]) -> None:
    from app.dashboard.analytics import get_brand_mention_and_position_batch

    results = (
        db.query(ScanResult)
        .filter(ScanResult.scan_id == scan.id)
        .order_by(ScanResult.prompt_id, ScanResult.provider, ScanResult.run_index)
        .all()
    )
    if not results:
        return
    texts = [r.raw_text or "" for r in results]
    mention_position_list = get_brand_mention_and_position_batch(texts, variations)
    for i, row in enumerate(results):
        mentioned, position = (
            mention_position_list[i] if i < len(mention_position_list) else (False, None)
        )
        if not (row.raw_text or "").strip():
            mentioned, position = False, None
        row.brand_mentioned = bool(mentioned)
        row.position = position
    _recompute_live_visibility(db, scan)


def apply_live_prompt_placeholders(
    prompt_rows: List[dict],
    *,
    prompt_specs: Iterable[Dict[str, Any]],
    expected_providers: Sequence[str],
    pending_providers: Sequence[str],
    cloro_done: bool,
) -> Tuple[List[dict], List[str]]:
    """Completa filas/columnas faltantes y marca celdas pending para la UI en vivo."""
    providers = [(p or "").strip().lower() for p in expected_providers if (p or "").strip()]
    pending = { (p or "").strip().lower() for p in pending_providers if not cloro_done }
    by_id = {str(r.get("prompt_id")): dict(r) for r in (prompt_rows or []) if r.get("prompt_id")}
    out: List[dict] = []
    specs = list(prompt_specs)
    if not specs:
        specs = [{"id": pid, "text": row.get("prompt_text") or ""} for pid, row in by_id.items()]
    for spec in specs:
        pid = str(spec.get("id") or "")
        if not pid:
            continue
        row = by_id.get(pid) or {
            "prompt_id": pid,
            "prompt_text": spec.get("text") or "",
            "cells": {},
            "visibility_pct": None,
            "avg_position": None,
            "visibility_change_pct": None,
            "visibility_change_label": None,
            "competitors": [],
            "deleted": False,
        }
        cells = dict(row.get("cells") or {})
        for p in providers:
            cell = dict(cells.get(p) or {})
            is_pending = p in pending
            cells[p] = {
                "mentioned_count": int(cell.get("mentioned_count") or 0),
                "total": int(cell.get("total") or 0),
                "position": cell.get("position") or "-",
                "pending": is_pending,
            }
        row["cells"] = cells
        row["visibility_pending"] = (not cloro_done) and row.get("visibility_pct") is None
        out.append(row)
    return out, providers
