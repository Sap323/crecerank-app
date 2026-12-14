"""Al mover un prompt de set, el último análisis del destino reutiliza respuestas ya medidas.

No llama a los motores ni gasta créditos: copia filas de scan_results / raw_responses
desde el análisis más reciente que las tenga, y el recálculo del % las incluye.
"""
from __future__ import annotations

import copy
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.models import RawResponse, Scan, ScanResult
from app.dashboard.panel_cache import invalidate_panel_cache
from app.setup.models import AnalysisPrompt

logger = logging.getLogger(__name__)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _merge_prompt_competitor_slice(summary: dict, source_summary, prompt_id: str) -> None:
    """Trae el desglose de competidores ya calculado para ese prompt, si existe."""
    src = source_summary if isinstance(source_summary, dict) else {}
    src_by = src.get("competitors_by_prompt")
    if isinstance(src_by, dict):
        row = src_by.get(prompt_id)
        if isinstance(row, list):
            by_prompt = dict(summary.get("competitors_by_prompt") or {})
            by_prompt[prompt_id] = copy.deepcopy(row)
            summary["competitors_by_prompt"] = by_prompt
    src_nested = src.get("competitors_by_prompt_by_provider")
    if not isinstance(src_nested, dict):
        return
    nested = dict(summary.get("competitors_by_prompt_by_provider") or {})
    changed = False
    for provider, per_prompt in src_nested.items():
        if not isinstance(per_prompt, dict):
            continue
        row = per_prompt.get(prompt_id)
        if not isinstance(row, list):
            continue
        bucket = dict(nested.get(provider) or {})
        bucket[prompt_id] = copy.deepcopy(row)
        nested[provider] = bucket
        changed = True
    if changed:
        summary["competitors_by_prompt_by_provider"] = nested


def _append_prompt_snapshot(scan: Scan, text: str) -> None:
    bit = (text or "").strip()
    if not bit:
        return
    prev = (getattr(scan, "analysis_prompt_text_at_scan", None) or "").strip()
    parts = [part.strip() for part in prev.split("||")] if prev else []
    if bit in parts:
        return
    scan.analysis_prompt_text_at_scan = f"{prev}||{bit}" if prev else bit


def _latest_source_scan(db: Session, target: Scan, prompt_id: str) -> Scan | None:
    source_id = (
        db.query(Scan.id)
        .join(ScanResult, ScanResult.scan_id == Scan.id)
        .filter(
            Scan.brand_id == target.brand_id,
            Scan.id != target.id,
            Scan.finished_at.isnot(None),
            Scan.execution_status == "completed",
            ScanResult.prompt_id == prompt_id,
        )
        .order_by(Scan.finished_at.desc())
        .limit(1)
        .scalar()
    )
    if not source_id:
        return None
    return db.query(Scan).filter(Scan.id == source_id).first()


def _replace_prompt_results(db: Session, target: Scan, source: Scan, prompt_id: str) -> int:
    existing = (
        db.query(ScanResult)
        .filter(ScanResult.scan_id == target.id, ScanResult.prompt_id == prompt_id)
        .all()
    )
    source_done = _as_utc(source.finished_at)
    target_done = _as_utc(target.finished_at)
    if existing and source_done and target_done and target_done >= source_done:
        return 0
    if existing:
        existing_ids = [row.id for row in existing]
        db.query(RawResponse).filter(RawResponse.scan_result_id.in_(existing_ids)).delete(
            synchronize_session=False
        )
        db.query(ScanResult).filter(ScanResult.id.in_(existing_ids)).delete(synchronize_session=False)
        db.flush()
    src_rows = (
        db.query(ScanResult)
        .filter(ScanResult.scan_id == source.id, ScanResult.prompt_id == prompt_id)
        .all()
    )
    copied = 0
    for src in src_rows:
        cloned = ScanResult(
            scan_id=target.id,
            prompt_id=src.prompt_id,
            provider=src.provider,
            run_index=src.run_index,
            brand_mentioned=src.brand_mentioned,
            position=src.position,
            raw_text=src.raw_text,
        )
        db.add(cloned)
        db.flush()
        raws = db.query(RawResponse).filter(RawResponse.scan_result_id == src.id).all()
        for raw in raws:
            db.add(
                RawResponse(
                    scan_result_id=cloned.id,
                    provider=raw.provider,
                    prompt=raw.prompt,
                    response_text=raw.response_text,
                    sources=copy.deepcopy(raw.sources) if raw.sources is not None else None,
                    cloro_extracts=copy.deepcopy(raw.cloro_extracts) if raw.cloro_extracts is not None else None,
                    cloro_task_id=raw.cloro_task_id,
                    cloro_request_id=raw.cloro_request_id,
                )
            )
        copied += 1
    return copied


def adopt_results_for_scan(db: Session, scan: Scan, prompt_ids: list[str]) -> int:
    """
    Copia al scan las respuestas ya guardadas de prompts que hoy pertenecen a su set.
    Solo el último análisis completado de ese set. Devuelve cuántas filas copió.
    """
    if scan.finished_at is None or getattr(scan, "execution_status", None) != "completed":
        return 0
    ids = []
    seen: set[str] = set()
    for raw in prompt_ids or []:
        pid = str(raw or "").strip()
        if pid and pid not in seen:
            seen.add(pid)
            ids.append(pid)
    if not ids:
        return 0
    from app.audit.prompt_activity import latest_completed_scan_id
    from app.dashboard.prompt_sets import prompt_set_of

    if latest_completed_scan_id(db, scan.brand_id, prompt_set=prompt_set_of(scan)) != scan.id:
        return 0
    wanted = prompt_set_of(scan)
    prompts = (
        db.query(AnalysisPrompt)
        .filter(
            AnalysisPrompt.brand_id == scan.brand_id,
            AnalysisPrompt.id.in_(ids),
            AnalysisPrompt.deleted_at.is_(None),
        )
        .all()
    )
    summary = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    copied = 0
    for prompt in prompts:
        if prompt_set_of(prompt) != wanted or not (prompt.text or "").strip():
            continue
        source = _latest_source_scan(db, scan, prompt.id)
        if source is None:
            continue
        n = _replace_prompt_results(db, scan, source, prompt.id)
        if not n:
            continue
        _merge_prompt_competitor_slice(summary, source.summary, str(prompt.id))
        _append_prompt_snapshot(scan, prompt.text)
        copied += n
    if not copied:
        return 0
    scan.summary = summary
    flag_modified(scan, "summary")
    invalidate_panel_cache(scan)
    logger.info("prompt set adopt scan=%s rows=%s", str(scan.id)[:8], copied)
    return copied
