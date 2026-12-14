"""Puntuación Autopilot: (intencion × brecha × alcance × confianza) / esfuerzo."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Sequence

from app.dashboard.autopilot.config import EFFORT_BY_TYPE, engine_weights
from app.dashboard.geo_digest_content import (
    INTENT_COMMERCIAL,
    INTENT_INFORMATIONAL,
    INTENT_NAVIGATIONAL,
    INTENT_TRANSACTIONAL,
    classify_intent_heuristic,
)

# Escala 1–3 de la spec.
_INTENT_SCORE = {
    INTENT_INFORMATIONAL: 1.0,
    INTENT_COMMERCIAL: 2.0,
    INTENT_TRANSACTIONAL: 3.0,
    INTENT_NAVIGATIONAL: 3.0,
}


def intention_factor(prompt_text: str, brand_names: Sequence[str] = ()) -> float:
    intent = classify_intent_heuristic(prompt_text or "", brand_names)
    return _INTENT_SCORE.get(intent, 2.0)


def gap_factor(*, brand_visibility: Optional[float], competitor_visibility: Optional[float]) -> float:
    """Diferencia de visibilidad 0–1 (competidor − marca, normalizada a 100)."""
    bv = float(brand_visibility) if brand_visibility is not None else 0.0
    cv = float(competitor_visibility) if competitor_visibility is not None else 0.0
    return max(0.0, min(1.0, (cv - bv) / 100.0))


def reach_factor(providers: Sequence[str], weights: Optional[Mapping[str, float]] = None) -> float:
    w = weights or engine_weights()
    vals = [float(w.get((p or "").strip().lower(), 0.4)) for p in providers if p]
    if not vals:
        return 0.5
    return max(0.1, min(1.0, sum(vals) / len(vals)))


def confidence_factor(consistent_scans: int) -> float:
    n = max(0, int(consistent_scans or 0))
    if n <= 1:
        return 0.5
    if n == 2:
        return 0.75
    return 1.0


def effort_factor(project_type: str) -> float:
    return float(EFFORT_BY_TYPE.get((project_type or "").strip().lower(), 2.0))


def score_project(
    *,
    project_type: str,
    intention: float,
    gap: float,
    reach: float,
    confidence: float,
    effort: Optional[float] = None,
) -> Dict[str, Any]:
    eff = float(effort if effort is not None else effort_factor(project_type))
    if eff <= 0:
        eff = 1.0
    raw = (float(intention) * float(gap) * float(reach) * float(confidence)) / eff
    breakdown = {
        "intention": round(float(intention), 4),
        "gap": round(float(gap), 4),
        "reach": round(float(reach), 4),
        "confidence": round(float(confidence), 4),
        "effort": round(eff, 4),
        "formula": "(intention * gap * reach * confidence) / effort",
    }
    return {"score": round(raw, 6), "score_breakdown": breakdown}
