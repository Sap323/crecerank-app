"""
Cache del núcleo pesado de GET /dashboard/panel por scan completado.

Patrón igual que sources_analysis_cache: se persiste en scans.panel_cache (JSONB)
al terminar el análisis y se invalida cuando cambian resultados o prompts del scan.
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.llm_scan_config import RUNS_PER_LLM
from app.dashboard.models import Scan, ScanResult
from app.setup.models import Brand

logger = logging.getLogger(__name__)

PANEL_CACHE_LOGIC_VERSION = "5"


def _corpus_fields(scan: Scan, prompt_id: str) -> Dict[str, str]:
    from app.corpus.replay import corpus_fields_from_summary

    return corpus_fields_from_summary(getattr(scan, "summary", None), prompt_id)


def _stable_hash(payload: Any) -> str:
    try:
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        raw = str(payload)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _prompt_fingerprint(db: Session, scan: Scan, brand: Brand) -> list[dict]:
    prompt_ids = {
        r.prompt_id
        for r in db.query(ScanResult.prompt_id).filter(ScanResult.scan_id == scan.id).distinct().all()
    }
    if not prompt_ids:
        return []
    rows = []
    for p in sorted(brand.analysis_prompts, key=lambda x: x.order):
        if p.id not in prompt_ids:
            continue
        rows.append(
            {
                "id": p.id,
                "text": (p.text or "").strip(),
                "deleted_at": p.deleted_at.isoformat() if p.deleted_at else None,
            }
        )
    # Prompts huérfanos (borrados del ORM pero con resultados históricos)
    known = {r["id"] for r in rows}
    for pid in sorted(prompt_ids - known):
        rows.append({"id": pid, "text": "", "deleted_at": None})
    return rows


def compute_panel_cache_token(db: Session, scan: Scan, brand: Brand) -> str:
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    fp = {
        "logic": PANEL_CACHE_LOGIC_VERSION,
        "scan_id": scan.id,
        "visibility_pct": scan.visibility_pct,
        "summary_hash": _stable_hash(sm),
        "prompts": _prompt_fingerprint(db, scan, brand),
    }
    return _stable_hash(fp)


def invalidate_panel_cache(scan: Scan) -> None:
    if getattr(scan, "panel_cache", None) is not None:
        scan.panel_cache = None
        flag_modified(scan, "panel_cache")


def previous_comparable_scan(db: Session, brand: Brand, scan: Scan) -> Optional[Scan]:
    """
    Último análisis anterior usable para deltas de visibilidad por prompt.

    Ignora scans cerrados a la fuerza / vacíos (finished_at seteado pero sin
    visibility_pct, con summary.error, o sin filas en scan_results). El historial
    del dashboard ya excluye esos puntos; la variación por prompt debe alinearse.
    """
    from app.dashboard.prompt_sets import prompt_set_column_equals, prompt_set_of

    candidates = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            Scan.id != scan.id,
            Scan.finished_at.isnot(None),
            Scan.visibility_pct.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, prompt_set_of(scan)),
        )
        .order_by(Scan.started_at.desc())
        .limit(12)
        .all()
    )
    for prev in candidates:
        sm = prev.summary if isinstance(prev.summary, dict) else {}
        if sm.get("error"):
            continue
        has_rows = (
            db.query(ScanResult.id)
            .filter(ScanResult.scan_id == prev.id)
            .limit(1)
            .first()
            is not None
        )
        if has_rows:
            return prev
    return None


def drop_prompt_rows_by_id(prompt_rows: list, drop_ids: set[str]) -> list:
    """Quita filas de prompts que ya no pertenecen al set del análisis."""
    if not drop_ids:
        return list(prompt_rows or [])
    drop = {str(x) for x in drop_ids}
    kept = []
    for row in prompt_rows or []:
        if isinstance(row, dict) and str(row.get("prompt_id") or "") in drop:
            continue
        kept.append(row)
    return kept


def visibility_pct_from_prompt_rows(prompt_rows: list) -> Optional[float]:
    """% de visibilidad con las mismas celdas que ve la tabla, sin prompts borrados."""
    mentioned = 0
    total = 0
    for row in prompt_rows or []:
        if not isinstance(row, dict) or row.get("deleted"):
            continue
        cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
        for cell in cells.values():
            if not isinstance(cell, dict):
                continue
            try:
                mentioned += int(cell.get("mentioned_count") or 0)
                total += int(cell.get("total") or 0)
            except (TypeError, ValueError):
                continue
    if total <= 0:
        return None
    return round(100.0 * mentioned / total, 1)


def align_summary_to_visible_prompt_rows(
    summary: Optional[dict],
    prompt_rows: list,
    providers: list,
) -> dict:
    """
    Recalcula by_provider (tarjetas del dashboard) desde las mismas filas que
    muestra la tabla «Resultados por prompt»: omite prompts soft-borrados y
    resultados huérfanos que no tienen fila.
    """
    out = dict(summary) if isinstance(summary, dict) else {}
    prov = [p for p in (providers or []) if p]
    by_p: dict = {p: {"mentioned": 0, "total": 0} for p in prov}
    prompts_with_mention = 0
    visible_n = 0
    for row in prompt_rows or []:
        if not isinstance(row, dict) or row.get("deleted"):
            continue
        visible_n += 1
        cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
        row_mentioned = 0
        for p in prov:
            cell = cells.get(p)
            if not isinstance(cell, dict):
                continue
            try:
                mc = int(cell.get("mentioned_count") or 0)
            except (TypeError, ValueError):
                mc = 0
            try:
                tot = int(cell.get("total") or 0)
            except (TypeError, ValueError):
                tot = 0
            by_p[p]["mentioned"] += mc
            by_p[p]["total"] += tot
            row_mentioned += mc
        if row_mentioned > 0:
            prompts_with_mention += 1
    out["by_provider"] = by_p
    out["mentions_count"] = sum(v["mentioned"] for v in by_p.values())
    out["total_queries"] = sum(v["total"] for v in by_p.values())
    out["total_prompts"] = visible_n
    out["prompts_with_mention"] = prompts_with_mention
    return out


def _brand_dr_from_ahrefs_bundle(bundle: Any) -> Optional[float]:
    if not isinstance(bundle, dict):
        return None
    v = bundle.get("domain_rating")
    if v is None:
        return None
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return None


def build_panel_scan_core(
    db: Session,
    brand: Brand,
    scan: Scan,
    ahrefs_bundle: Any,
) -> Dict[str, Any]:
    """Parte costosa del panel derivada del scan (sin estado dinámico de la sesión)."""
    from app.dashboard.llm_scan_config import cloro_providers_for_brand
    from app.setup.brand_display import brand_display_name
    from app.dashboard.routes import (
        _aggregate_prompt_visibility_from_scan_results,
        _competitors_for_prompt_row,
        _merge_by_provider_counts,
        _normalize_provider,
        _prompt_visibility_map_for_scan,
        _sorted_providers,
        _visibility_change_vs_previous,
    )

    results = db.query(ScanResult).filter(ScanResult.scan_id == scan.id).all()
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    by_pc_raw = sm.get("competitors_by_prompt")
    by_pc = by_pc_raw if isinstance(by_pc_raw, dict) else {}
    brand_dr_panel = _brand_dr_from_ahrefs_bundle(ahrefs_bundle)
    brand_display = brand_display_name(db, brand, scan)

    expected_providers = cloro_providers_for_brand(db, brand)
    from_scan_norm = {_normalize_provider(r.provider) for r in results if _normalize_provider(r.provider)}
    providers = _sorted_providers(from_scan_norm)
    by_prompt: dict = defaultdict(lambda: {p: {"mentioned": [], "position": None} for p in providers})
    for r in results:
        key = r.prompt_id
        p = _normalize_provider(r.provider)
        if not p:
            continue
        if p not in by_prompt[key]:
            by_prompt[key] = {pr: {"mentioned": [], "position": None} for pr in providers}
        by_prompt[key][p]["mentioned"].append(r.brand_mentioned)
        if r.brand_mentioned and r.position and (
            by_prompt[key][p]["position"] is None or r.position < by_prompt[key][p]["position"]
        ):
            by_prompt[key][p]["position"] = r.position

    prompt_ids_in_scan = {r.prompt_id for r in results}
    prompts_in_scan = [
        p
        for p in sorted(brand.analysis_prompts, key=lambda p: p.order)
        if p.id in prompt_ids_in_scan
    ]
    prev_scan = previous_comparable_scan(db, brand, scan)
    prev_visibility_by_prompt = _prompt_visibility_map_for_scan(db, prev_scan) if prev_scan else {}
    prompt_rows = []
    for prompt in prompts_in_scan:
        pid = prompt.id
        data = by_prompt.get(pid, {})
        cells = {}
        row_mentioned = 0
        row_total = 0
        for p in providers:
            m = data.get(p, {}).get("mentioned", [])
            pos = data.get(p, {}).get("position")
            total = len(m)
            mentioned_count = sum(1 for x in m if x)
            row_mentioned += mentioned_count
            row_total += total
            cells[p] = {
                "mentioned_count": mentioned_count,
                "total": total,
                "position": f"#{pos}" if pos else "-",
            }
        visibility_pct = round(100.0 * row_mentioned / row_total, 1) if row_total else None
        agg = _aggregate_prompt_visibility_from_scan_results([r for r in results if r.prompt_id == pid])
        avg_pos = agg.get("avg_position")
        pid_key = str(pid)
        others = by_pc.get(pid_key)
        if others is None:
            others = by_pc.get(pid)
        if not isinstance(others, list):
            others = []
        competitors_prompt = _competitors_for_prompt_row(
            brand,
            visibility_pct,
            avg_pos,
            others,
            brand_dr_panel,
            own_brand_name=brand_display,
        )
        prev_vis = prev_visibility_by_prompt.get(str(pid))
        vis_change, vis_change_label = _visibility_change_vs_previous(visibility_pct, prev_vis)
        prompt_rows.append(
            {
                "prompt_id": pid,
                "prompt_text": prompt.text,
                "cells": cells,
                "visibility_pct": visibility_pct,
                "avg_position": avg_pos,
                "visibility_change_pct": vis_change,
                "visibility_change_label": vis_change_label,
                "competitors": competitors_prompt,
                "deleted": prompt.deleted_at is not None,
                **_corpus_fields(scan, pid),
            }
        )

    trend = None
    if prev_scan and scan.visibility_pct is not None and prev_scan.visibility_pct is not None:
        diff = round(scan.visibility_pct - prev_scan.visibility_pct, 1)
        trend = f"+{diff}%" if diff >= 0 else f"{diff}%"

    summary_for_competitors = (scan.summary or {}).get("competitors")
    brand_avg_pos = sm.get("avg_position")
    if brand_avg_pos is not None:
        try:
            brand_avg_pos = round(float(brand_avg_pos), 1)
        except (TypeError, ValueError):
            brand_avg_pos = None

    own_row = {
        "name": brand_display,
        "visibility_pct": scan.visibility_pct,
        "avg_position": brand_avg_pos,
        "is_own_brand": True,
        "domain_rating": brand_dr_panel,
    }
    if summary_for_competitors:
        competitors = [own_row]
        competitors.extend({**row} for row in summary_for_competitors if isinstance(row, dict))
    else:
        competitors = [own_row]

    summary_out = scan.summary if isinstance(scan.summary, dict) else {}
    if isinstance(summary_out.get("by_provider"), dict):
        merged_bp = _merge_by_provider_counts(summary_out["by_provider"])
        merged_bp = {p: merged_bp[p] for p in providers if p in merged_bp}
        summary_out = {**summary_out, "by_provider": merged_bp}
    if prompt_rows:
        summary_out = align_summary_to_visible_prompt_rows(summary_out, prompt_rows, providers)

    return {
        "summary": summary_out,
        "trend_vs_previous": trend,
        "results_by_prompt": prompt_rows,
        "providers": providers,
        "competitors": competitors,
        "expected_providers": expected_providers,
        "scan_started_at": scan.started_at.isoformat() if scan.started_at else None,
    }


def try_load_panel_scan_core(scan: Scan, token: str) -> Optional[Dict[str, Any]]:
    raw = getattr(scan, "panel_cache", None)
    if not isinstance(raw, dict):
        return None
    if raw.get("cache_token") != token:
        return None
    core = raw.get("core")
    return core if isinstance(core, dict) else None


def persist_panel_scan_core(db: Session, scan: Scan, token: str, core: Dict[str, Any]) -> None:
    scan.panel_cache = {"cache_token": token, "core": core}
    flag_modified(scan, "panel_cache")
    db.add(scan)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def load_or_build_panel_scan_core(
    db: Session,
    brand: Brand,
    scan: Scan,
    ahrefs_bundle: Any,
    *,
    persist: bool = True,
) -> Dict[str, Any]:
    token = compute_panel_cache_token(db, scan, brand)
    cached = try_load_panel_scan_core(scan, token)
    if cached is not None:
        return cached
    core = build_panel_scan_core(db, brand, scan, ahrefs_bundle)
    if persist and scan.finished_at is not None:
        try:
            persist_panel_scan_core(db, scan, token, core)
        except Exception:
            logger.exception("panel_cache persist failed scan=%s", scan.id[:8])
    return core


def warm_panel_cache_after_scan(db: Session, brand: Brand, scan: Scan) -> None:
    """Precalcula panel_cache al completar un análisis (mismo momento que sources)."""
    if scan.finished_at is None:
        return
    ahrefs = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
    try:
        load_or_build_panel_scan_core(db, brand, scan, ahrefs, persist=True)
        logger.info("panel_cache warmed scan=%s", scan.id[:8])
    except Exception:
        logger.exception("panel_cache warm failed scan=%s", scan.id[:8])
