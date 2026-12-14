"""
Filtrado de payloads de análisis por LLM (provider) para preferencia admin.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Union

from sqlalchemy.orm import Session

from app.corpus.replay import corpus_fields_from_summary
from app.dashboard.analytics import _normalize_provider
from app.dashboard.llm_scan_config import RUNS_PER_LLM, cloro_providers_for_brand
from app.dashboard.models import Scan, ScanResult, RawResponse
from app.setup.models import Brand


def _as_provider_list(providers: Union[str, List[str]]) -> List[str]:
    if isinstance(providers, str):
        return [_normalize_provider(providers)]
    return [_normalize_provider(p) for p in providers if _normalize_provider(p)]


def parse_view_providers_query(
    raw: Optional[str],
    scan_providers: Union[str, List[str]],
    *,
    sorted_providers_fn=None,
) -> Optional[List[str]]:
    """Subconjunto válido de providers del scan para filtrar la vista (dashboard)."""
    if not raw or not str(raw).strip():
        return None
    allowed = set(_as_provider_list(scan_providers))
    if not allowed:
        return None
    parts = [p.strip() for p in str(raw).split(",") if p.strip()]
    if not parts:
        return None
    norm = _as_provider_list(parts)
    if sorted_providers_fn:
        filtered = [p for p in sorted_providers_fn(norm) if p in allowed]
    else:
        filtered = [p for p in norm if p in allowed]
    return filtered or None


def filter_scan_results(results: list, providers: Union[str, List[str]]) -> list:
    allowed = set(_as_provider_list(providers))
    return [r for r in results if _normalize_provider(r.provider) in allowed]


def visibility_pct_from_summary_by_providers(
    summary: Optional[dict],
    providers: Union[str, List[str]],
) -> Optional[float]:
    if not isinstance(summary, dict):
        return None
    bp = summary.get("by_provider")
    if not isinstance(bp, dict):
        return None
    mentioned = 0
    total = 0
    for p in _as_provider_list(providers):
        row = bp.get(p)
        if not isinstance(row, dict):
            continue
        try:
            total += int(row.get("total") or 0)
            mentioned += int(row.get("mentioned") or 0)
        except (TypeError, ValueError):
            continue
    if total <= 0:
        return None
    return round(100.0 * mentioned / total, 1)


def visibility_pct_from_summary_by_provider(summary: Optional[dict], provider: str) -> Optional[float]:
    return visibility_pct_from_summary_by_providers(summary, provider)


def recompute_summary_for_providers(
    summary: Optional[dict],
    providers: Union[str, List[str]],
) -> Optional[dict]:
    if not isinstance(summary, dict):
        return summary
    provider_list = _as_provider_list(providers)
    bp = summary.get("by_provider")
    if not isinstance(bp, dict):
        out = dict(summary)
        out["by_provider"] = {}
        return out
    by_provider_out: dict = {}
    total_mentioned = 0
    total_queries = 0
    for p in provider_list:
        row = bp.get(p)
        if not isinstance(row, dict):
            row = {"mentioned": 0, "total": RUNS_PER_LLM}
        try:
            t = int(row.get("total") or 0) or RUNS_PER_LLM
            m = int(row.get("mentioned") or 0)
        except (TypeError, ValueError):
            t, m = RUNS_PER_LLM, 0
        by_provider_out[p] = {"mentioned": m, "total": t}
        total_queries += t
        total_mentioned += m
    out = {**summary, "by_provider": by_provider_out}
    out["total_queries"] = total_queries
    out["mentions_count"] = total_mentioned
    tp = int(summary.get("total_prompts") or 0)
    if tp > 0 and total_queries > 0:
        out["total_prompts"] = tp
        ratio = total_mentioned / total_queries
        out["prompts_with_mention"] = max(0, min(tp, int(round(ratio * tp))))
    return out


def recompute_summary_for_provider(summary: Optional[dict], provider: str) -> Optional[dict]:
    return recompute_summary_for_providers(summary, provider)


def _cell_best_position(cell: Optional[dict]) -> Optional[float]:
    if not isinstance(cell, dict):
        return None
    pos = cell.get("position")
    if pos in (None, "", "-"):
        return None
    if isinstance(pos, (int, float)):
        return float(pos)
    s = str(pos).strip()
    if s.startswith("#"):
        s = s[1:].strip()
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _visibility_from_prompt_cells(cells: dict, provider_list: List[str]) -> tuple[Optional[float], Optional[float]]:
    row_mentioned = 0
    row_total = 0
    positions: list[float] = []
    for p in provider_list:
        c = cells.get(p) if isinstance(cells, dict) else None
        if not isinstance(c, dict):
            continue
        try:
            row_mentioned += int(c.get("mentioned_count") or 0)
            row_total += int(c.get("total") or 0)
        except (TypeError, ValueError):
            continue
        pos = _cell_best_position(c)
        if pos is not None:
            positions.append(pos)
    visibility_pct = round(100.0 * row_mentioned / row_total, 1) if row_total else None
    avg_pos = round(sum(positions) / len(positions), 1) if positions else None
    return visibility_pct, avg_pos


def merge_competitor_rows_from_by_provider(
    summary: Optional[dict],
    provider_list: List[str],
    *,
    top_n: int = 10,
) -> list:
    """Combina competidores precalculados por LLM sin llamadas OpenAI."""
    if not isinstance(summary, dict):
        return []
    by_prov_comp = summary.get("competitors_by_provider")
    by_prov_metrics = summary.get("by_provider")
    if not isinstance(by_prov_comp, dict):
        return []
    merged: dict[str, dict] = {}
    for p in provider_list:
        prov_total = RUNS_PER_LLM
        if isinstance(by_prov_metrics, dict):
            row = by_prov_metrics.get(p)
            if isinstance(row, dict):
                try:
                    prov_total = int(row.get("total") or RUNS_PER_LLM) or RUNS_PER_LLM
                except (TypeError, ValueError):
                    prov_total = RUNS_PER_LLM
        for row in by_prov_comp.get(p) or []:
            if not isinstance(row, dict):
                continue
            name = (row.get("name") or "").strip()
            if not name:
                continue
            key = name.lower()
            try:
                vis = float(row.get("visibility_pct") or 0)
            except (TypeError, ValueError):
                vis = 0.0
            entry = merged.get(key)
            if entry is None:
                merged[key] = {
                    "row": dict(row),
                    "weighted_vis": vis * prov_total,
                    "weight": prov_total,
                    "positions": [],
                }
            else:
                entry["weighted_vis"] += vis * prov_total
                entry["weight"] += prov_total
            pos = row.get("avg_position")
            if pos is not None:
                try:
                    entry["positions"].append(float(pos))
                except (TypeError, ValueError):
                    pass
    out: list = []
    for entry in merged.values():
        r = dict(entry["row"])
        weight = entry["weight"]
        if weight > 0:
            r["visibility_pct"] = round(entry["weighted_vis"] / weight, 1)
        positions = entry["positions"]
        if positions:
            r["avg_position"] = round(sum(positions) / len(positions), 1)
        out.append(r)
    out.sort(key=lambda x: (-float(x.get("visibility_pct") or 0), x.get("avg_position") or 99))
    return out[:top_n]


def merge_prompt_competitors_from_by_provider(
    summary: Optional[dict],
    provider_list: List[str],
    prompt_id: Any,
    *,
    top_n: int = 10,
) -> list:
    if not isinstance(summary, dict):
        return []
    by_pbp = summary.get("competitors_by_prompt_by_provider")
    if not isinstance(by_pbp, dict):
        return []
    by_prov_metrics = summary.get("by_provider")
    pid_key = str(prompt_id)
    merged: dict[str, dict] = {}
    for p in provider_list:
        prov_map = by_pbp.get(p)
        if not isinstance(prov_map, dict):
            continue
        others = prov_map.get(pid_key) or prov_map.get(prompt_id) or []
        if not isinstance(others, list):
            continue
        prov_total = RUNS_PER_LLM
        if isinstance(by_prov_metrics, dict):
            row = by_prov_metrics.get(p)
            if isinstance(row, dict):
                try:
                    prov_total = int(row.get("total") or RUNS_PER_LLM) or RUNS_PER_LLM
                except (TypeError, ValueError):
                    prov_total = RUNS_PER_LLM
        for row in others:
            if not isinstance(row, dict):
                continue
            name = (row.get("name") or "").strip()
            if not name:
                continue
            key = name.lower()
            try:
                vis = float(row.get("visibility_pct") or 0)
            except (TypeError, ValueError):
                vis = 0.0
            entry = merged.get(key)
            if entry is None:
                merged[key] = {
                    "row": dict(row),
                    "weighted_vis": vis * prov_total,
                    "weight": prov_total,
                    "positions": [],
                }
            else:
                entry["weighted_vis"] += vis * prov_total
                entry["weight"] += prov_total
            pos = row.get("avg_position")
            if pos is not None:
                try:
                    entry["positions"].append(float(pos))
                except (TypeError, ValueError):
                    pass
    out: list = []
    for entry in merged.values():
        r = dict(entry["row"])
        weight = entry["weight"]
        if weight > 0:
            r["visibility_pct"] = round(entry["weighted_vis"] / weight, 1)
        positions = entry["positions"]
        if positions:
            r["avg_position"] = round(sum(positions) / len(positions), 1)
        out.append(r)
    out.sort(key=lambda x: (-float(x.get("visibility_pct") or 0), x.get("avg_position") or 99))
    return out[:top_n]


def _avg_position_from_prompt_rows(prompt_rows: list) -> Optional[float]:
    positions: list[float] = []
    for row in prompt_rows or []:
        if not isinstance(row, dict):
            continue
        ap = row.get("avg_position")
        if ap is None:
            continue
        try:
            positions.append(float(ap))
        except (TypeError, ValueError):
            continue
    if not positions:
        return None
    return round(sum(positions) / len(positions), 1)


def _run_has_response_text(run: Any) -> bool:
    if not isinstance(run, dict):
        return False
    return bool((run.get("response_text") or "").strip())


def filter_prompts_raw_payload(prompts: list, providers: Union[str, List[str]]) -> list:
    provider_list = _as_provider_list(providers)
    out = []
    for block in prompts or []:
        if not isinstance(block, dict):
            continue
        bp = block.get("by_provider") or {}
        ordered = {}
        for p in provider_list:
            runs = bp.get(p) if isinstance(bp, dict) else []
            if not isinstance(runs, list):
                continue
            with_text = [r for r in runs if _run_has_response_text(r)]
            if with_text:
                ordered[p] = with_text
        out.append({**block, "by_provider": ordered})
    return out


def prune_prompts_raw_empty_runs(prompts: list) -> list:
    """Quita runs sin texto y proveedores vacíos (detalle de prompt)."""
    out = []
    for block in prompts or []:
        if not isinstance(block, dict):
            continue
        bp = block.get("by_provider") or {}
        if not isinstance(bp, dict):
            out.append(block)
            continue
        ordered = {}
        for p, runs in bp.items():
            if not isinstance(runs, list):
                continue
            with_text = [r for r in runs if _run_has_response_text(r)]
            if with_text:
                ordered[_normalize_provider(p)] = with_text
        out.append({**block, "by_provider": ordered})
    return out


def _build_visibility_history_for_providers(
    db: Session,
    brand: Brand,
    providers: Union[str, List[str]],
    norm_url_fn,
    scan_url_keys_fn,
    *,
    prompt_set: str = "primary",
) -> list[dict]:
    """Historial de visibilidad usando summary.by_provider combinado por scan."""
    cur_url = norm_url_fn(brand.url or "")
    if not cur_url:
        return []
    from app.dashboard.prompt_sets import prompt_set_column_equals

    provider_list = _as_provider_list(providers)
    scans = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            Scan.finished_at.isnot(None),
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
        su, _ = scan_url_keys_fn(s)
        if su != cur_url:
            continue
        vp = visibility_pct_from_summary_by_providers(sm, provider_list)
        if vp is None:
            continue
        out.append(
            {
                "scan_id": s.id,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "visibility_pct": vp,
            }
        )
    return out


def _build_visibility_history_for_provider(
    db: Session,
    brand: Brand,
    provider: str,
    norm_url_fn,
    scan_url_keys_fn,
) -> list[dict]:
    return _build_visibility_history_for_providers(db, brand, provider, norm_url_fn, scan_url_keys_fn)


def _lazy_competitors_for_providers(
    db: Session,
    scan: Scan,
    brand: Brand,
    providers: Union[str, List[str]],
) -> tuple[list, dict]:
    from app.dashboard.analytics import extract_competitors_from_responses
    from app.setup.context import list_variation_strings_for_brand_id

    provider_list = _as_provider_list(providers)
    variations = list_variation_strings_for_brand_id(db, brand.id)
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    brand_url = (getattr(scan, "brand_url_at_scan", None) or sm.get("brand_url") or brand.url or "").strip()
    global_rows, by_prompt, by_prov, by_pbp = extract_competitors_from_responses(
        db,
        scan.id,
        variations,
        brand_url=brand_url,
        provider_filter=provider_list,
    )
    if len(provider_list) == 1:
        pnorm = provider_list[0]
        if not global_rows and isinstance(by_prov, dict):
            global_rows = by_prov.get(pnorm) or []
        if global_rows or by_prov or by_pbp:
            sm = dict(scan.summary or {})
            existing_by_prov = dict(sm.get("competitors_by_provider") or {})
            if isinstance(by_prov, dict):
                existing_by_prov.update(by_prov)
            elif global_rows:
                existing_by_prov[pnorm] = global_rows
            sm["competitors_by_provider"] = existing_by_prov
            existing_pbp = dict(sm.get("competitors_by_prompt_by_provider") or {})
            if isinstance(by_pbp, dict) and pnorm in by_pbp:
                existing_pbp[pnorm] = by_pbp[pnorm]
            sm["competitors_by_prompt_by_provider"] = existing_pbp
            scan.summary = sm
            from sqlalchemy.orm.attributes import flag_modified

            flag_modified(scan, "summary")
            db.commit()
    return global_rows or [], by_prompt if isinstance(by_prompt, dict) else {}


def _lazy_competitors_for_provider(db: Session, scan: Scan, brand: Brand, provider: str) -> list:
    rows, _ = _lazy_competitors_for_providers(db, scan, brand, provider)
    return rows


def _competitors_from_summary_for_providers(
    scan: Scan,
    brand: Brand,
    brand_display: str,
    brand_dr: Optional[float],
    providers: Union[str, List[str]],
    db: Session,
    competitors_for_prompt_row_fn,
    brand_avg_pos: Optional[float],
    visibility_pct: Optional[float],
) -> tuple[list, dict, dict]:
    """Competidores globales y por prompt para uno o más providers."""
    sm = scan.summary if isinstance(scan.summary, dict) else {}
    provider_list = _as_provider_list(providers)
    by_prompt_combined: dict = {}

    if len(provider_list) == 1:
        p = provider_list[0]
        by_prov = sm.get("competitors_by_provider")
        if isinstance(by_prov, dict) and isinstance(by_prov.get(p), list):
            global_rows = by_prov[p]
        else:
            global_rows = _lazy_competitors_for_provider(db, scan, brand, p)
        by_pbp = sm.get("competitors_by_prompt_by_provider")
        by_pbp_out = by_pbp if isinstance(by_pbp, dict) else {}
    else:
        global_rows, by_prompt_combined = _lazy_competitors_for_providers(db, scan, brand, provider_list)
        by_pbp_out = {}

    own_row = {
        "name": brand_display,
        "visibility_pct": visibility_pct,
        "avg_position": brand_avg_pos,
        "is_own_brand": True,
        "domain_rating": brand_dr,
    }
    competitors = [own_row]
    competitors.extend({**row} for row in global_rows if isinstance(row, dict))
    return competitors, by_pbp_out, by_prompt_combined


def _competitors_from_summary_for_provider(
    scan: Scan,
    brand: Brand,
    brand_display: str,
    brand_dr: Optional[float],
    provider: str,
    db: Session,
    competitors_for_prompt_row_fn,
    brand_avg_pos: Optional[float],
    visibility_pct: Optional[float],
) -> tuple[list, dict]:
    competitors, by_pbp, _ = _competitors_from_summary_for_providers(
        scan,
        brand,
        brand_display,
        brand_dr,
        provider,
        db,
        competitors_for_prompt_row_fn,
        brand_avg_pos,
        visibility_pct,
    )
    return competitors, by_pbp


def apply_panel_provider_filter(
    db: Session,
    brand: Brand,
    scan: Scan,
    core: dict,
    provider: str,
    ahrefs_bundle: Any,
    *,
    norm_url_fn,
    scan_url_keys_fn,
    aggregate_prompt_visibility_fn,
    competitors_for_prompt_row_fn,
    merge_by_provider_counts_fn,
    sorted_providers_fn,
    visibility_change_vs_previous_fn,
    brand_dr_from_ahrefs_fn,
    brand_display_name_fn,
) -> dict:
    return apply_panel_providers_filter(
        db,
        brand,
        scan,
        core,
        [provider],
        ahrefs_bundle,
        norm_url_fn=norm_url_fn,
        scan_url_keys_fn=scan_url_keys_fn,
        aggregate_prompt_visibility_fn=aggregate_prompt_visibility_fn,
        competitors_for_prompt_row_fn=competitors_for_prompt_row_fn,
        merge_by_provider_counts_fn=merge_by_provider_counts_fn,
        sorted_providers_fn=sorted_providers_fn,
        visibility_change_vs_previous_fn=visibility_change_vs_previous_fn,
        brand_dr_from_ahrefs_fn=brand_dr_from_ahrefs_fn,
        brand_display_name_fn=brand_display_name_fn,
    )


def apply_panel_providers_filter(
    db: Session,
    brand: Brand,
    scan: Scan,
    core: dict,
    providers: List[str],
    ahrefs_bundle: Any,
    *,
    norm_url_fn,
    scan_url_keys_fn,
    aggregate_prompt_visibility_fn,
    competitors_for_prompt_row_fn,
    merge_by_provider_counts_fn,
    sorted_providers_fn,
    visibility_change_vs_previous_fn,
    brand_dr_from_ahrefs_fn,
    brand_display_name_fn,
) -> dict:
    """Devuelve campos del panel recalculados para uno o más providers."""
    from app.dashboard.panel_cache import _brand_dr_from_ahrefs_bundle, previous_comparable_scan

    provider_list = sorted_providers_fn(_as_provider_list(providers))
    if not provider_list:
        return core

    sm = scan.summary if isinstance(scan.summary, dict) else {}
    brand_dr = brand_dr_from_ahrefs_fn(ahrefs_bundle) if brand_dr_from_ahrefs_fn else _brand_dr_from_ahrefs_bundle(ahrefs_bundle)
    brand_display = brand_display_name_fn(db, brand, scan)

    prev_scan = previous_comparable_scan(db, brand, scan)
    prev_visibility_by_prompt: dict = {}
    if prev_scan:
        prev_results = filter_scan_results(
            db.query(ScanResult).filter(ScanResult.scan_id == prev_scan.id).all(),
            provider_list,
        )
        by_prev: dict = defaultdict(list)
        for r in prev_results:
            by_prev[r.prompt_id].append(r)
        for pid, rows in by_prev.items():
            vp = aggregate_prompt_visibility_fn(rows).get("visibility_pct")
            if vp is not None:
                prev_visibility_by_prompt[str(pid)] = float(vp)

    core_rows = core.get("results_by_prompt")
    prompt_rows: list = []
    if isinstance(core_rows, list) and core_rows:
        for row in core_rows:
            if not isinstance(row, dict):
                continue
            cells_in = row.get("cells") if isinstance(row.get("cells"), dict) else {}
            cells = {p: dict(cells_in[p]) for p in provider_list if p in cells_in}
            visibility_pct, avg_pos = _visibility_from_prompt_cells(cells, provider_list)
            others = merge_prompt_competitors_from_by_provider(sm, provider_list, row.get("prompt_id"))
            competitors_prompt = competitors_for_prompt_row_fn(
                brand,
                visibility_pct,
                avg_pos,
                others,
                brand_dr,
                own_brand_name=brand_display,
            )
            prev_vis = prev_visibility_by_prompt.get(str(row.get("prompt_id")))
            vis_change, vis_change_label = visibility_change_vs_previous_fn(visibility_pct, prev_vis)
            prompt_rows.append(
                {
                    **row,
                    "cells": cells,
                    "visibility_pct": visibility_pct,
                    "avg_position": avg_pos,
                    "visibility_change_pct": vis_change,
                    "visibility_change_label": vis_change_label,
                    "competitors": competitors_prompt,
                }
            )
    else:
        results = db.query(ScanResult).filter(ScanResult.scan_id == scan.id).all()
        filtered = filter_scan_results(results, provider_list)
        by_pc_raw = sm.get("competitors_by_prompt")
        by_pc = by_pc_raw if isinstance(by_pc_raw, dict) else {}
        by_prompt: dict = defaultdict(lambda: {p: {"mentioned": [], "position": None} for p in provider_list})
        for r in filtered:
            p = _normalize_provider(r.provider)
            if p not in provider_list:
                continue
            key = r.prompt_id
            by_prompt[key][p]["mentioned"].append(r.brand_mentioned)
            if r.brand_mentioned and r.position and (
                by_prompt[key][p]["position"] is None or r.position < by_prompt[key][p]["position"]
            ):
                by_prompt[key][p]["position"] = r.position

        prompt_ids_in_scan = {r.prompt_id for r in filtered}
        prompts_in_scan = [
            pr
            for pr in sorted(brand.analysis_prompts, key=lambda x: x.order)
            if pr.id in prompt_ids_in_scan
        ]
        for prompt in prompts_in_scan:
            pid = prompt.id
            data = by_prompt.get(pid, {})
            cells = {}
            for p in provider_list:
                m = data.get(p, {}).get("mentioned", [])
                pos = data.get(p, {}).get("position")
                total = len(m)
                mentioned_count = sum(1 for x in m if x)
                cells[p] = {
                    "mentioned_count": mentioned_count,
                    "total": total,
                    "position": f"#{pos}" if pos else "-",
                }
            prompt_filtered = [r for r in filtered if r.prompt_id == pid]
            agg = aggregate_prompt_visibility_fn(prompt_filtered)
            visibility_pct = agg.get("visibility_pct")
            avg_pos = agg.get("avg_position")
            others = merge_prompt_competitors_from_by_provider(sm, provider_list, pid)
            if not others:
                pid_key = str(pid)
                others = by_pc.get(pid_key) or by_pc.get(pid) or []
            if not isinstance(others, list):
                others = []
            competitors_prompt = competitors_for_prompt_row_fn(
                brand,
                visibility_pct,
                avg_pos,
                others,
                brand_dr,
                own_brand_name=brand_display,
            )
            prev_vis = prev_visibility_by_prompt.get(str(pid))
            vis_change, vis_change_label = visibility_change_vs_previous_fn(visibility_pct, prev_vis)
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
                    **corpus_fields_from_summary(getattr(scan, "summary", None), pid),
                }
            )

    summary_out = recompute_summary_for_providers(core.get("summary"), provider_list)
    if summary_out and isinstance(summary_out.get("by_provider"), dict):
        merged = merge_by_provider_counts_fn(summary_out["by_provider"])
        summary_out = {**summary_out, "by_provider": merged}
    avg_pos_filtered = _avg_position_from_prompt_rows(prompt_rows)
    if summary_out is not None and avg_pos_filtered is not None:
        summary_out = {**summary_out, "avg_position": avg_pos_filtered}

    vis_pct = visibility_pct_from_summary_by_providers(scan.summary, provider_list)
    if vis_pct is None and prompt_rows:
        mentioned = 0
        total = 0
        for row in prompt_rows:
            cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
            for p in provider_list:
                c = cells.get(p) or {}
                try:
                    mentioned += int(c.get("mentioned_count") or 0)
                    total += int(c.get("total") or 0)
                except (TypeError, ValueError):
                    continue
        if total > 0:
            vis_pct = round(100.0 * mentioned / total, 1)

    global_rows = merge_competitor_rows_from_by_provider(sm, provider_list)
    if not global_rows and len(provider_list) == 1:
        global_rows = _lazy_competitors_for_provider(db, scan, brand, provider_list[0])
    own_row = {
        "name": brand_display,
        "visibility_pct": vis_pct,
        "avg_position": avg_pos_filtered,
        "is_own_brand": True,
        "domain_rating": brand_dr,
    }
    competitors = [own_row]
    competitors.extend({**row} for row in global_rows if isinstance(row, dict))

    trend = None
    if prev_scan:
        prev_pct = visibility_pct_from_summary_by_providers(prev_scan.summary, provider_list)
        if prev_pct is not None and vis_pct is not None:
            diff = round(vis_pct - prev_pct, 1)
            trend = f"+{diff}%" if diff >= 0 else f"{diff}%"

    from app.dashboard.prompt_sets import prompt_set_of

    visibility_history = _build_visibility_history_for_providers(
        db,
        brand,
        provider_list,
        norm_url_fn,
        scan_url_keys_fn,
        prompt_set=prompt_set_of(scan),
    )

    return {
        "summary": summary_out,
        "trend_vs_previous": trend,
        "results_by_prompt": prompt_rows,
        "providers": provider_list,
        "competitors": competitors,
        "visibility_pct_scan": vis_pct,
        "visibility_history": visibility_history,
        "analysis_providers_active": provider_list,
        "analysis_provider_active": provider_list[0] if len(provider_list) == 1 else None,
    }


def filter_sources_payload(
    payload: dict,
    db: Session,
    scan: Scan,
    providers: Union[str, List[str]],
) -> dict:
    """Filtra fuentes citadas a las que aparecen en respuestas de los providers seleccionados."""
    provider_list = _as_provider_list(providers)
    if not provider_list or not isinstance(payload, dict):
        return payload

    allowed_keys: set[str] = set()
    cached_by_prov = payload.get("provider_source_urls")
    if isinstance(cached_by_prov, dict):
        for p in provider_list:
            urls = cached_by_prov.get(p)
            if not isinstance(urls, list):
                continue
            for url in urls:
                u = (url or "").strip().lower().rstrip("/")
                if u:
                    allowed_keys.add(u)
    if not allowed_keys:
        rows = (
            db.query(RawResponse.sources, ScanResult.provider)
            .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
            .filter(ScanResult.scan_id == scan.id)
            .all()
        )
        allowed = set(provider_list)
        for sources, prov in rows:
            if _normalize_provider(prov) not in allowed:
                continue
            if not isinstance(sources, list):
                continue
            for s in sources:
                if not isinstance(s, dict):
                    continue
                url = (s.get("url") or "").strip()
                if url:
                    allowed_keys.add(url.lower().rstrip("/"))

    def _url_allowed(url: str) -> bool:
        u = (url or "").strip().lower().rstrip("/")
        if not u:
            return False
        if u in allowed_keys:
            return True
        for key in allowed_keys:
            if u.endswith(key) or key.endswith(u):
                return True
        return False

    sources = payload.get("sources") or []
    filtered_sources = [s for s in sources if isinstance(s, dict) and _url_allowed(s.get("url") or "")]
    by_prompt = payload.get("by_prompt") or []
    filtered_bp = []
    for block in by_prompt:
        if not isinstance(block, dict):
            continue
        items = block.get("sources") or block.get("top_sources") or []
        if isinstance(items, list):
            items = [x for x in items if isinstance(x, dict) and _url_allowed(x.get("url") or "")]
        filtered_bp.append({**block, "sources": items, "top_sources": items})
    return {**payload, "sources": filtered_sources, "by_prompt": filtered_bp}
