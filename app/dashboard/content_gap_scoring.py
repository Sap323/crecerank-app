"""Volume ranking and SERP feasibility scoring for the content-gap pipeline."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence

WEAK_DR_THRESHOLD = 30.0
MEDIUM_AVG_DR = 45.0
TOP_VOLUME_N = 50
TOP_IDEAS_N = 5
STATUS_EASY = "easy"
STATUS_MEDIUM = "medium"
STATUS_HARD = "hard"
IDEA_OPPORTUNITIES = frozenset({STATUS_EASY, STATUS_MEDIUM})


def _as_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def _as_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def combined_volume(dfseo_volume: Any, ahrefs_volume: Any) -> Optional[int]:
    """Preferred volume = max of the two providers when both exist."""
    vals = [v for v in (_as_int(dfseo_volume), _as_int(ahrefs_volume)) if v is not None]
    if not vals:
        return None
    return max(vals)


def volume_delta_pct(dfseo_volume: Any, ahrefs_volume: Any) -> Optional[float]:
    """(Ahrefs − DataForSEO) / DataForSEO × 100. None if either side is missing."""
    dfs = _as_int(dfseo_volume)
    ah = _as_int(ahrefs_volume)
    if dfs is None or ah is None:
        return None
    if dfs == 0:
        return 100.0 if ah > 0 else 0.0
    return round(100.0 * (ah - dfs) / dfs, 1)


def apply_volume_metrics(row: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(row)
    dfs = _as_int(out.get("dfseo_volume"))
    ah = _as_int(out.get("ahrefs_volume"))
    out["dfseo_volume"] = dfs
    out["ahrefs_volume"] = ah
    out["combined_volume"] = combined_volume(dfs, ah)
    out["volume_delta_pct"] = volume_delta_pct(dfs, ah)
    return out


def rank_by_combined_volume(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    decorated = [apply_volume_metrics(r) for r in rows]
    decorated.sort(
        key=lambda r: (
            -(r.get("combined_volume") if r.get("combined_volume") is not None else -1),
            (r.get("keyword_norm") or r.get("keyword") or ""),
        )
    )
    for i, row in enumerate(decorated, start=1):
        row["rank_in_volume"] = i
    return decorated


def select_top_for_serp(
    rows: Sequence[Dict[str, Any]],
    *,
    limit: int = TOP_VOLUME_N,
) -> List[Dict[str, Any]]:
    ranked = rank_by_combined_volume(rows)
    return ranked[: max(0, int(limit))]


def authority_score(dr: Any, dfs_rank: Any) -> Optional[float]:
    """Ahrefs DR preferred; DataForSEO rank (0–100) as DA fallback."""
    dr_f = _as_float(dr)
    if dr_f is not None:
        return dr_f
    return _as_float(dfs_rank)


def opportunity_from_top10(
    authorities: Iterable[Optional[float]],
    *,
    weak_threshold: float = WEAK_DR_THRESHOLD,
    medium_avg: float = MEDIUM_AVG_DR,
) -> Dict[str, Any]:
    values: List[float] = []
    for raw in authorities:
        if isinstance(raw, dict):
            val = authority_score(raw.get("dr"), raw.get("dfs_rank"))
        else:
            val = _as_float(raw)
        if val is not None:
            values.append(val)
    avg_dr = round(sum(values) / len(values), 1) if values else None
    min_dr = round(min(values), 1) if values else None
    weak = sum(1 for v in values if v < weak_threshold)
    easy = weak >= 2
    if easy:
        status = STATUS_EASY
    elif weak >= 1 or (avg_dr is not None and avg_dr < medium_avg):
        status = STATUS_MEDIUM
    else:
        status = STATUS_HARD
    return {
        "avg_dr": avg_dr,
        "min_dr": min_dr,
        "weak_domains_count": weak,
        "easy_opportunity_flag": easy,
        "opportunity_status": status,
    }


def select_top_for_ideas(
    rows: Sequence[Dict[str, Any]],
    *,
    limit: int = TOP_IDEAS_N,
) -> List[Dict[str, Any]]:
    """Easy and medium SERP opportunities only, highest volume first. Never hard."""
    eligible = [
        r
        for r in rows
        if str(r.get("opportunity_status") or "").strip().lower() in IDEA_OPPORTUNITIES
    ]
    eligible.sort(
        key=lambda r: (
            0 if str(r.get("opportunity_status") or "").strip().lower() == STATUS_EASY else 1,
            -(r.get("combined_volume") if r.get("combined_volume") is not None else -1),
            (r.get("keyword_norm") or r.get("keyword") or ""),
        )
    )
    return eligible[: max(0, int(limit))]
