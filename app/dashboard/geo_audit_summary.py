"""
Resumen tipo auditoría GEO: pilares con peso y puntaje derivado de los checks de geo_recommendations.
"""
from __future__ import annotations

from typing import Any, Dict, List

# Checks que definen “presencia en superficies” y autoridad off-page para citabilidad;
# se combinan con citas src_geo_* (ver _score_ai_citability) para no llegar a 100 solo con citas.
AI_CITABILITY_BASE_CHECK_IDS: List[str] = [
    "reddit_brand_serp",
    "wikipedia_brand_serp",
    "linkedin_brand_serp",
    "backlink_wikipedia",
    "backlink_reddit",
]

# (id pilar, peso %, ids de checks fijos en ese pilar; ai_citability ignora ids y usa la fórmula dedicada)
PILLAR_DEFS: List[tuple[str, int, List[str]]] = [
    ("ai_citability", 25, []),
    ("brand_authority", 20, ["backlink_wikipedia", "backlink_reddit", "vendor_directory_listings"]),
    (
        "content_eeat",
        20,
        [
            "blog_on_home",
            "content_placeholder_stats",
            "pricing_consistency",
            "homepage_proof",
            "homepage_direct_answer",
        ],
    ),
    (
        "technical_foundations",
        15,
        [
            "site_speed",
            "robots_txt",
            "ai_crawlers_access",
            "sitemap_xml",
            "llms_txt",
            "ga4",
            "gsc",
            "bing_webmaster",
            "h1_tag",
        ],
    ),
    ("structured_data", 10, ["schema_markup", "faq_schema"]),
    (
        "platform_optimization",
        10,
        [
            "youtube_channel",
            "youtube_fresh",
            "social_facebook_serp",
            "social_instagram_serp",
            "social_tiktok_serp",
            "social_x_serp",
        ],
    ),
]


def _status_score(status: str) -> float:
    s = (status or "").strip().lower()
    if s == "pass":
        return 100.0
    if s == "warn":
        return 52.0
    if s == "fail":
        return 0.0
    return 40.0  # unknown


# Peso de señales “reales” (SERP + backlinks) frente a citas en respuestas de modelos en este análisis.
_AI_CITABILITY_WEIGHT_BASE = 0.55
_AI_CITABILITY_WEIGHT_CITATIONS = 0.45


def _score_ai_citability(by_id: Dict[str, Dict[str, Any]], src_geo_scores: List[float]) -> float:
    base_vals: List[float] = []
    for cid in AI_CITABILITY_BASE_CHECK_IDS:
        ch = by_id.get(cid)
        if ch:
            base_vals.append(_status_score(ch.get("status")))
    if not base_vals:
        base_avg = 45.0
    else:
        base_avg = sum(base_vals) / len(base_vals)

    if not src_geo_scores:
        return max(0.0, min(100.0, base_avg))

    sg = src_geo_scores[:8]
    cit_avg = sum(sg) / len(sg) if sg else base_avg
    blended = (
        _AI_CITABILITY_WEIGHT_BASE * base_avg + _AI_CITABILITY_WEIGHT_CITATIONS * cit_avg
    )
    return max(0.0, min(100.0, blended))


def build_audit_summary_from_checks(checks: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_id: Dict[str, Dict[str, Any]] = {}
    for c in checks or []:
        if isinstance(c, dict) and c.get("id"):
            by_id[str(c["id"])] = c

    src_geo_scores: List[float] = []
    for c in checks or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "")
        if cid.startswith("src_geo_"):
            src_geo_scores.append(_status_score(c.get("status")))

    pillars_out: List[Dict[str, Any]] = []
    for pid, weight, ids in PILLAR_DEFS:
        if pid == "ai_citability":
            score_f = _score_ai_citability(by_id, src_geo_scores)
        else:
            vals: List[float] = []
            for i in ids:
                ch = by_id.get(i)
                if ch:
                    vals.append(_status_score(ch.get("status")))
            if not vals:
                score_f = 45.0
            else:
                score_f = sum(vals) / len(vals)
        score_i = int(round(max(0.0, min(100.0, score_f))))
        weighted = round(score_i * weight / 100.0, 1)
        pillars_out.append(
            {
                "id": pid,
                "score": score_i,
                "weight_pct": weight,
                "weighted": weighted,
            }
        )

    overall = int(round(sum(p["weighted"] for p in pillars_out)))
    return {"pillars": pillars_out, "overall": overall}
