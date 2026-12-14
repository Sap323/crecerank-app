"""
Score GEO del piloto: pilares on-page (70%) + visibilidad IA (20%) + impresiones GSC (10%).

Las impresiones GSC son las del dashboard (incluyen AI Overviews / AI Mode según la API de Google).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from app.dashboard.geo_audit_summary import build_audit_summary_from_checks

WEIGHT_ONPAGE = 0.70
WEIGHT_VISIBILITY = 0.20
WEIGHT_GSC = 0.10

PILLAR_SCORE_KEYS = {
    "ai_citability": "citability",
    "brand_authority": "brand",
    "content_eeat": "eeat",
    "technical_foundations": "technical",
    "structured_data": "schema",
    "platform_optimization": "platform",
}


def audit_rating(score: float) -> str:
    """Etiqueta en español para clientes. Solo <20 es «Malo»."""
    n = float(score or 0)
    if n >= 80:
        return "Excelente"
    if n >= 60:
        return "Bien"
    if n >= 40:
        return "Regular"
    if n >= 20:
        return "Mejorable"
    return "Malo"


def gsc_impressions_score(impressions: Optional[int]) -> int:
    """Mapeo logarítmico 0–100: 0→0, ~100→40, ~1k→60, ~10k→80, ≥100k→100."""
    n = max(0, int(impressions or 0))
    if n <= 0:
        return 0
    # log10(1)=0 … log10(100000)=5 → *20
    return int(round(max(0.0, min(100.0, math.log10(n + 1) * 20.0))))


def visibility_score(visibility_pct: Optional[float]) -> int:
    if visibility_pct is None:
        return 0
    try:
        return int(round(max(0.0, min(100.0, float(visibility_pct)))))
    except (TypeError, ValueError):
        return 0


def _pillars_to_scores(pillars: List[Dict[str, Any]]) -> Dict[str, int]:
    out = {
        "citability": 55,
        "brand": 55,
        "eeat": 55,
        "technical": 55,
        "schema": 55,
        "platform": 50,
    }
    for p in pillars or []:
        if not isinstance(p, dict):
            continue
        key = PILLAR_SCORE_KEYS.get(str(p.get("id") or ""))
        if not key:
            continue
        try:
            out[key] = int(round(max(0.0, min(100.0, float(p.get("score") or 0)))))
        except (TypeError, ValueError):
            pass
    return out


def _findings_from_checks(checks: List[Dict[str, Any]], *, limit: int = 6) -> List[Dict[str, Any]]:
    ranked: List[Dict[str, Any]] = []
    for c in checks or []:
        if not isinstance(c, dict):
            continue
        st = str(c.get("status") or "").strip().lower()
        if st not in ("fail", "warn"):
            continue
        title = str(c.get("title") or c.get("id") or "").strip()
        if not title:
            continue
        severity = "high" if st == "fail" else "medium"
        detail = str(
            c.get("how_to_fix")
            or c.get("detail")
            or c.get("summary")
            or c.get("description")
            or ""
        ).strip()
        cid = str(c.get("id") or title)[:80]
        result = detail[:420] or (
            "Conviene corregir este punto en tu sitio."
            if st == "fail"
            else "Conviene reforzar este punto."
        )
        if cid in ("llms_txt", "llm_txt", "audit_llms") or "llms.txt" in title.lower() or "llm.txt" in title.lower():
            guide = "https://crecerank.com/pagina-de-instrucciones-para-ia/"
            if guide not in result:
                result = (
                    f"{result.rstrip('. ')}. "
                    f"Lectura recomendada: {guide}"
                )[:520]
        ranked.append(
            {
                "id": cid,
                "title": title[:160],
                "severity": severity,
                "result": result,
                "owner_only": False,
            }
        )
    # fails first
    ranked.sort(key=lambda r: 0 if r["severity"] == "high" else 1)
    return ranked[:limit]


def blend_overall(*, onpage: int, visibility: int, gsc: int) -> int:
    blended = (
        WEIGHT_ONPAGE * float(onpage)
        + WEIGHT_VISIBILITY * float(visibility)
        + WEIGHT_GSC * float(gsc)
    )
    return int(round(max(0.0, min(100.0, blended))))


def build_piloto_audit(
    *,
    checks: Optional[List[Dict[str, Any]]] = None,
    visibility_pct: Optional[float] = None,
    gsc_impressions: Optional[int] = None,
    summary: str = "",
) -> Dict[str, Any]:
    """Payload unificado para Mail 1, panel admin y etapa 0 del piloto."""
    check_list = [c for c in (checks or []) if isinstance(c, dict)]
    base = build_audit_summary_from_checks(check_list) if check_list else {"pillars": [], "overall": 55}
    onpage = int(base.get("overall") or 55)
    vis = visibility_score(visibility_pct)
    gsc = gsc_impressions_score(gsc_impressions)
    overall = blend_overall(onpage=onpage, visibility=vis, gsc=gsc)
    scores = _pillars_to_scores(base.get("pillars") or [])
    findings = _findings_from_checks(check_list)
    default_summary = (
        f"En tu sitio estás en {onpage}/100. En visibilidad en IA, {vis}/100. "
        f"En impresiones de Google, {gsc}/100. El puntaje final combina esas tres lecturas."
    )
    return {
        "overall": overall,
        "rating": audit_rating(overall),
        "summary": (summary or "").strip() or default_summary,
        "onpage_overall": onpage,
        "visibility_pct": None if visibility_pct is None else round(float(visibility_pct), 1),
        "visibility_score": vis,
        "gsc_impressions": int(gsc_impressions or 0) if gsc_impressions is not None else None,
        "gsc_score": gsc,
        "weights": {
            "onpage": WEIGHT_ONPAGE,
            "visibility": WEIGHT_VISIBILITY,
            "gsc": WEIGHT_GSC,
        },
        "scores": scores,
        "pillars": base.get("pillars") or [],
        "findings": findings,
    }
