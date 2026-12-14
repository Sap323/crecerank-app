"""
Tras cambiar variaciones de marca: re-evalúa menciones sobre textos ya guardados (sin re-llamar a Cloro).
Actualiza scan_results, visibility_pct, summary y competidores para cada scan terminado de esa marca.
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Dict, List

from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.analytics import (
    OPENAI_ANALYTICS_MODEL,
    compute_visibility,
    extract_competitors_from_responses,
    get_brand_mention_and_position_batch,
)
from app.dashboard.models import RawResponse, Scan, ScanResult
from app.setup.models import AnalysisPrompt, Brand, BrandVariation

logger = logging.getLogger(__name__)


def recalculate_brand_mentions_for_single_prompt(
    db: Session, scan_id: str, prompt_id: str
) -> Dict[str, Any]:
    """
    Re-ejecuta detección de marca (OpenAI analytics + verificación literal) solo para los scan_results
    de un prompt en un análisis ya terminado. Actualiza visibilidad y competidores del scan completo.
    """
    sid = (scan_id or "").strip()
    pid = (prompt_id or "").strip()
    if not sid or not pid:
        return {"error": "missing_ids"}

    scan = db.query(Scan).filter(Scan.id == sid).first()
    if not scan:
        return {"error": "scan_not_found"}
    if scan.finished_at is None:
        return {"error": "scan_not_finished"}

    brand = (
        db.query(Brand)
        .options(joinedload(Brand.variations))
        .filter(Brand.id == scan.brand_id)
        .first()
    )
    if not brand:
        return {"error": "brand_not_found"}

    ap = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.id == pid, AnalysisPrompt.brand_id == brand.id)
        .first()
    )
    if not ap:
        return {"error": "prompt_not_found"}

    variations = [v.variation.strip() for v in (brand.variations or []) if (v.variation or "").strip()]
    if not variations:
        return {"error": "no_variations"}

    rows = (
        db.query(ScanResult)
        .filter(ScanResult.scan_id == sid, ScanResult.prompt_id == pid)
        .order_by(ScanResult.provider, ScanResult.run_index)
        .all()
    )
    if not rows:
        return {"error": "no_results_for_prompt"}

    texts: List[str] = []
    for sr in rows:
        rr = db.query(RawResponse).filter(RawResponse.scan_result_id == sr.id).first()
        texts.append((rr.response_text or "").strip() if rr else "")

    batch = get_brand_mention_and_position_batch(texts, variations)
    if len(batch) != len(rows):
        logger.warning(
            "recalc prompt mentions: batch len mismatch scan=%s prompt=%s",
            sid,
            pid,
        )
        return {"error": "batch_len_mismatch"}

    for sr, (mentioned, position), txt in zip(rows, batch, texts):
        if not txt:
            mentioned, position = False, None
        sr.brand_mentioned = bool(mentioned)
        sr.position = position

    deleted_ids = _deleted_prompt_ids_for_brand(db, brand.id)
    excl = deleted_ids if (deleted_ids and sid == _latest_finished_scan_id(db, brand.id)) else None
    visibility_pct, new_summary = compute_visibility(db, sid, exclude_prompt_ids=excl)
    new_summary = dict(new_summary or {})
    old_sum = dict(scan.summary or {})
    for k in ("brand_url", "analysis_prompt_text_at_scan", "brand_display_name_ai"):
        if k in old_sum and k not in new_summary:
            new_summary[k] = old_sum[k]
    col = (getattr(scan, "brand_url_at_scan", None) or "").strip()
    new_summary["brand_url"] = col or (brand.url or "").strip()
    snap_prompt = getattr(scan, "analysis_prompt_text_at_scan", None)
    if snap_prompt:
        new_summary["analysis_prompt_text_at_scan"] = snap_prompt

    scan.visibility_pct = visibility_pct
    scan.summary = new_summary

    try:
        competitors, competitors_by_prompt, competitors_by_provider, competitors_by_prompt_by_provider = extract_competitors_from_responses(
            db, sid, variations, top_n=10, brand_url=brand.url
        )
        s2 = dict(scan.summary or {})
        s2["competitors"] = competitors
        s2["competitors_by_prompt"] = competitors_by_prompt
        s2["competitors_by_provider"] = competitors_by_provider
        s2["competitors_by_prompt_by_provider"] = competitors_by_prompt_by_provider
        scan.summary = s2
    except Exception:
        logger.exception("recalc prompt mentions: competitors scan=%s prompt=%s", sid, pid)

    scan.sources_analysis_cache = None
    flag_modified(scan, "sources_analysis_cache")
    from app.dashboard.panel_cache import invalidate_panel_cache

    invalidate_panel_cache(scan)
    flag_modified(scan, "panel_cache")
    flag_modified(scan, "summary")

    return {
        "scan_id": sid,
        "prompt_id": pid,
        "results_updated": len(rows),
        "visibility_pct": round(float(visibility_pct), 1) if visibility_pct is not None else None,
        "openai_analytics_model": OPENAI_ANALYTICS_MODEL,
    }


def _deleted_prompt_ids_for_brand(db: Session, brand_id: str) -> List[str]:
    """Prompts soft-borrados: sus resultados no cuentan en el % del último análisis."""
    return [
        row[0]
        for row in db.query(AnalysisPrompt.id)
        .filter(AnalysisPrompt.brand_id == brand_id, AnalysisPrompt.deleted_at.isnot(None))
        .all()
    ]


def _latest_finished_scan_id(db: Session, brand_id: str) -> str | None:
    return (
        db.query(Scan.id)
        .filter(Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
        .order_by(Scan.started_at.desc())
        .limit(1)
        .scalar()
    )


def _ordered_results_for_scan(db: Session, scan_id: str) -> List[ScanResult]:
    return (
        db.query(ScanResult)
        .filter(ScanResult.scan_id == scan_id)
        .order_by(ScanResult.prompt_id, ScanResult.provider, ScanResult.run_index)
        .all()
    )


def _recalculate_one_scan(
    db: Session,
    scan: Scan,
    brand: Brand,
    variations: List[str],
    exclude_prompt_ids: List[str] | None = None,
) -> None:
    rows = _ordered_results_for_scan(db, scan.id)
    if not rows:
        return

    texts: List[str] = []
    for sr in rows:
        rr = db.query(RawResponse).filter(RawResponse.scan_result_id == sr.id).first()
        texts.append((rr.response_text or "").strip() if rr else "")

    batch = get_brand_mention_and_position_batch(texts, variations)
    if len(batch) != len(rows):
        logger.warning("recalc mentions: batch len mismatch scan=%s", scan.id)
        return

    for sr, (mentioned, position), txt in zip(rows, batch, texts):
        if not txt:
            mentioned, position = False, None
        sr.brand_mentioned = bool(mentioned)
        sr.position = position

    visibility_pct, new_summary = compute_visibility(
        db, scan.id, exclude_prompt_ids=exclude_prompt_ids
    )
    new_summary = dict(new_summary or {})
    old_sum = dict(scan.summary or {})
    for k in ("brand_url", "analysis_prompt_text_at_scan", "brand_display_name_ai"):
        if k in old_sum and k not in new_summary:
            new_summary[k] = old_sum[k]
    col = (getattr(scan, "brand_url_at_scan", None) or "").strip()
    new_summary["brand_url"] = col or (brand.url or "").strip()
    snap_prompt = getattr(scan, "analysis_prompt_text_at_scan", None)
    if snap_prompt:
        new_summary["analysis_prompt_text_at_scan"] = snap_prompt

    scan.visibility_pct = visibility_pct
    scan.summary = new_summary

    try:
        competitors, competitors_by_prompt, competitors_by_provider, competitors_by_prompt_by_provider = extract_competitors_from_responses(
            db, scan.id, variations, top_n=10, brand_url=brand.url
        )
        s2 = dict(scan.summary or {})
        s2["competitors"] = competitors
        s2["competitors_by_prompt"] = competitors_by_prompt
        s2["competitors_by_provider"] = competitors_by_provider
        s2["competitors_by_prompt_by_provider"] = competitors_by_prompt_by_provider
        scan.summary = s2
    except Exception:
        logger.exception("recalc competitors scan=%s", scan.id)

    # Invalidar caches que mezclan señales con resultados
    scan.sources_analysis_cache = None
    flag_modified(scan, "sources_analysis_cache")
    from app.dashboard.panel_cache import invalidate_panel_cache

    invalidate_panel_cache(scan)
    flag_modified(scan, "panel_cache")
    flag_modified(scan, "summary")


def recalculate_mentions_for_brand_finished_scans(db: Session, brand_id: str) -> Dict[str, Any]:
    """
    Todas las variaciones deben estar ya guardadas en DB.
    Procesa scans con finished_at no nulo, del más reciente al más antiguo.
    """
    brand = (
        db.query(Brand)
        .options(joinedload(Brand.variations))
        .filter(Brand.id == brand_id)
        .first()
    )
    if not brand:
        return {"scans_updated": 0, "error": "brand_not_found"}

    variations = [v.variation.strip() for v in (brand.variations or []) if (v.variation or "").strip()]
    if not variations:
        return {"scans_updated": 0, "error": "no_variations"}

    scans = (
        db.query(Scan)
        .filter(Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
        .order_by(Scan.started_at.desc())
        .all()
    )
    deleted_ids = _deleted_prompt_ids_for_brand(db, brand_id)
    latest_sid = scans[0].id if scans else None
    ok = 0
    for scan in scans:
        try:
            # Un fallo en un scan (OpenAI, JSON, etc.) no debe ensuciar la sesión ni tumbar el resto.
            # Solo el último análisis excluye prompts borrados; los anteriores conservan su historia.
            excl = deleted_ids if (deleted_ids and scan.id == latest_sid) else None
            with db.begin_nested():
                _recalculate_one_scan(db, scan, brand, variations, exclude_prompt_ids=excl)
            ok += 1
        except Exception:
            logger.exception("recalc scan=%s brand=%s", scan.id, brand_id)
    try:
        db.commit()
    except Exception:
        logger.exception("recalc commit failed brand=%s", brand_id)
        try:
            db.rollback()
        except Exception:
            pass
        return {
            "scans_reprocessed": len(scans),
            "scans_updated_ok": ok,
            "error": "commit_failed",
        }
    return {"scans_reprocessed": len(scans), "scans_updated_ok": ok}


def schedule_recalculate_mentions_for_brand_async(brand_id: str) -> None:
    """
    Ejecuta el recálculo en un thread (nueva sesión DB) para no bloquear PUT /variations.
    Puede tardar minutos si hay muchos análisis (llamadas OpenAI por lote).
    """

    def _run() -> None:
        from app.database import SessionLocal

        db = SessionLocal()
        try:
            out = recalculate_mentions_for_brand_finished_scans(db, brand_id)
            logger.info(
                "mention_recalc async terminó brand_id=%s… %s",
                brand_id[:8],
                out,
            )
        except Exception:
            logger.exception("mention_recalc async falló brand_id=%s", brand_id)
        finally:
            db.close()

    threading.Thread(
        target=_run,
        daemon=True,
        name=f"recalc-mentions-{brand_id[:8]}",
    ).start()


def snapshot_variations_for_brand(db: Session, brand_id: str) -> List[str]:
    rows = db.query(BrandVariation.variation).filter(BrandVariation.brand_id == brand_id).all()
    return sorted({(r[0] or "").strip() for r in rows if (r[0] or "").strip()})
