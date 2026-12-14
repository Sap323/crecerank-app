"""Step 4: LLM content blueprints (blog, video, carousel) for top keywords."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard.content_gap_extract import content_gap_output_english
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.ai_logic import _client, get_country_name

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "gpt-6-luna"
_YEAR_RE = re.compile(r"\b(20\d{2})\b")


def content_year() -> int:
    return datetime.now(timezone.utc).year


def refresh_stale_years(value: Any, *, year: Optional[int] = None) -> Any:
    """Swap outdated calendar years in copy (e.g. 'Best CRM 2023') for the current year."""
    current = int(year or content_year())
    if isinstance(value, str):
        def _sub(match: re.Match) -> str:
            found = int(match.group(1))
            if found != current and 2000 <= found <= current + 1:
                return str(current)
            return match.group(1)

        return _YEAR_RE.sub(_sub, value)
    if isinstance(value, list):
        return [refresh_stale_years(item, year=current) for item in value]
    if isinstance(value, dict):
        return {key: refresh_stale_years(item, year=current) for key, item in value.items()}
    return value


def _model() -> str:
    return (os.getenv("OPENAI_CONTENT_GAP_MODEL") or _DEFAULT_MODEL).strip() or _DEFAULT_MODEL


def _strip_fence(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("```"):
        lines = s.split("\n")
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    return s


def heuristic_blueprint(keyword: str, *, english: bool) -> Dict[str, Any]:
    kw = re.sub(r"\s+", " ", (keyword or "").strip()) or "keyword"
    title = kw[:1].upper() + kw[1:] if kw else "Keyword"
    if english:
        payload = {
            "intent": "informational",
            "blog": {
                "h1": f"{title}: a practical guide",
                "h2_h3": [
                    {"h2": f"What is {kw}?", "h3": ["Definition", "Who it is for"]},
                    {"h2": "How to choose", "h3": ["Criteria", "Common mistakes"]},
                    {"h2": "Next steps", "h3": ["Checklist"]},
                ],
            },
            "video": {
                "hook": f"If you searched {kw}, watch this first.",
                "timestamps": [
                    {"t": "0:00", "topic": "Hook"},
                    {"t": "0:15", "topic": "Problem"},
                    {"t": "1:00", "topic": "3 concrete tips"},
                    {"t": "2:30", "topic": "CTA"},
                ],
                "on_screen_cta": "Save this and follow for the full checklist.",
            },
            "carousel": {
                "slides": [
                    {"n": 1, "role": "hook", "copy": f"{title} in 5 slides"},
                    {"n": 2, "role": "value", "copy": "The real problem behind the search"},
                    {"n": 3, "role": "value", "copy": "What most pages get wrong"},
                    {"n": 4, "role": "value", "copy": "A simple decision framework"},
                    {"n": 5, "role": "value", "copy": "One example you can copy"},
                    {"n": 6, "role": "cta", "copy": "Follow for the next breakdown"},
                ],
                "visual_concept": "Simple numbered diagram: problem → criteria → pick.",
            },
        }
    else:
        payload = {
            "intent": "informational",
            "blog": {
                "h1": f"{title}: guía práctica",
                "h2_h3": [
                    {"h2": f"Qué es {kw}", "h3": ["Definición", "Para quién es"]},
                    {"h2": "Cómo elegir", "h3": ["Criterios", "Errores comunes"]},
                    {"h2": "Próximos pasos", "h3": ["Checklist"]},
                ],
            },
            "video": {
                "hook": f"Si buscaste {kw}, mirá esto primero.",
                "timestamps": [
                    {"t": "0:00", "topic": "Gancho"},
                    {"t": "0:15", "topic": "Problema"},
                    {"t": "1:00", "topic": "3 tips concretos"},
                    {"t": "2:30", "topic": "CTA"},
                ],
                "on_screen_cta": "Guardá este video y seguí para el checklist.",
            },
            "carousel": {
                "slides": [
                    {"n": 1, "role": "hook", "copy": f"{title} en 5 slides"},
                    {"n": 2, "role": "value", "copy": "El problema real detrás de la búsqueda"},
                    {"n": 3, "role": "value", "copy": "Lo que la mayoría de páginas hace mal"},
                    {"n": 4, "role": "value", "copy": "Un marco simple para decidir"},
                    {"n": 5, "role": "value", "copy": "Un ejemplo para copiar"},
                    {"n": 6, "role": "cta", "copy": "Seguinos para el próximo desglose"},
                ],
                "visual_concept": "Diagrama numerado: problema → criterios → elección.",
            },
        }
    return refresh_stale_years(payload)


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        return ", ".join(part for part in (_as_text(item) for item in value) if part)
    if isinstance(value, dict):
        for key in ("copy", "topic", "h2", "h3", "text", "title", "heading", "label", "name"):
            if value.get(key) not in (None, ""):
                inner = _as_text(value.get(key))
                if inner:
                    return inner
        return ", ".join(part for part in (_as_text(v) for v in value.values()) if part)
    return ""


def _norm_outline(items: Any, fallback: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(items, list) or not items:
        return fallback
    out: List[Dict[str, Any]] = []
    for item in items[:12]:
        if isinstance(item, str):
            heading = item.strip()
            if heading:
                out.append({"h2": heading, "h3": []})
            continue
        if not isinstance(item, dict):
            heading = _as_text(item)
            if heading:
                out.append({"h2": heading, "h3": []})
            continue
        heading = _as_text(item.get("h2") or item.get("heading") or item.get("title"))
        raw_h3 = item.get("h3") or item.get("h3s") or []
        if isinstance(raw_h3, str):
            h3 = [raw_h3.strip()] if raw_h3.strip() else []
        elif isinstance(raw_h3, list):
            h3 = [part for part in (_as_text(x) for x in raw_h3) if part]
        else:
            h3 = [_as_text(raw_h3)] if _as_text(raw_h3) else []
        if heading:
            out.append({"h2": heading[:180], "h3": h3[:8]})
    return out or fallback


def _norm_stamps(items: Any, fallback: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(items, list) or not items:
        return fallback
    out: List[Dict[str, Any]] = []
    for item in items[:12]:
        if isinstance(item, str):
            out.append({"t": "", "topic": item.strip()[:180]})
            continue
        if not isinstance(item, dict):
            topic = _as_text(item)
            if topic:
                out.append({"t": "", "topic": topic[:180]})
            continue
        out.append(
            {
                "t": _as_text(item.get("t") or item.get("time"))[:16],
                "topic": _as_text(item.get("topic") or item.get("title") or item.get("copy"))[:180],
            }
        )
    return out or fallback


def _norm_slides(items: Any, fallback: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(items, list) or not items:
        return fallback
    out: List[Dict[str, Any]] = []
    for i, item in enumerate(items[:8], 1):
        if isinstance(item, str):
            out.append({"n": i, "role": "value", "copy": item.strip()[:220]})
            continue
        if not isinstance(item, dict):
            copy = _as_text(item)
            if copy:
                out.append({"n": i, "role": "value", "copy": copy[:220]})
            continue
        n = item.get("n") if isinstance(item.get("n"), int) else i
        out.append(
            {
                "n": n,
                "role": _as_text(item.get("role"))[:40] or "value",
                "copy": _as_text(item.get("copy") or item.get("text") or item.get("title"))[:220],
            }
        )
    return out or fallback


def _normalize_blueprint(raw: Any, keyword: str, *, english: bool) -> Dict[str, Any]:
    fallback = heuristic_blueprint(keyword, english=english)
    if not isinstance(raw, dict):
        return fallback
    intent = str(raw.get("intent") or fallback["intent"]).strip().lower()
    if intent not in ("informational", "commercial", "transactional"):
        intent = fallback["intent"]
    blog = raw.get("blog") if isinstance(raw.get("blog"), dict) else fallback["blog"]
    video = raw.get("video") if isinstance(raw.get("video"), dict) else fallback["video"]
    carousel = raw.get("carousel") if isinstance(raw.get("carousel"), dict) else fallback["carousel"]
    return refresh_stale_years(
        {
            "intent": intent,
            "blog": {
                "h1": _as_text(blog.get("h1"))[:180] or fallback["blog"]["h1"],
                "h2_h3": _norm_outline(blog.get("h2_h3"), fallback["blog"]["h2_h3"]),
            },
            "video": {
                "hook": _as_text(video.get("hook"))[:240] or fallback["video"]["hook"],
                "timestamps": _norm_stamps(video.get("timestamps"), fallback["video"]["timestamps"]),
                "on_screen_cta": _as_text(video.get("on_screen_cta"))[:180] or fallback["video"]["on_screen_cta"],
            },
            "carousel": {
                "slides": _norm_slides(carousel.get("slides"), fallback["carousel"]["slides"]),
                "visual_concept": _as_text(carousel.get("visual_concept"))[:280]
                or fallback["carousel"]["visual_concept"],
            },
        }
    )


def generate_blueprints(
    keywords: List[Dict[str, Any]],
    *,
    brand_name: str,
    country_iso: str,
    prompt_texts: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    english = content_gap_output_english(
        country_iso,
        [str(r.get("keyword") or "") for r in keywords] + list(prompt_texts or []),
    )
    country = get_country_name(country_iso)
    fallbacks = [
        {
            "keyword": r.get("keyword"),
            "keyword_id": r.get("id"),
            **heuristic_blueprint(str(r.get("keyword") or ""), english=english),
            "copy_source": "heuristic",
            "model": None,
        }
        for r in keywords
    ]
    if not keywords:
        return []
    try:
        client = _client()
    except Exception as e:
        logger.warning("content-gap ideas: OpenAI unavailable: %s", e)
        return fallbacks

    payload = [
        {
            "keyword": r.get("keyword"),
            "volume": r.get("combined_volume"),
            "opportunity": r.get("opportunity_status"),
            "avg_dr": r.get("avg_dr"),
        }
        for r in keywords
    ]
    year = content_year()
    stale_years = ", ".join(str(y) for y in range(year - 3, year))
    if english:
        system = (
            "You are a senior SEO and social content strategist. Reply with only valid UTF-8 JSON, "
            "no markdown. Schema: {\"ideas\":[{keyword,intent,blog:{h1,h2_h3:[{h2,h3:string[]}]},"
            "video:{hook,timestamps:[{t,topic}],on_screen_cta},carousel:{slides:[{n,role,copy}],visual_concept}}]}. "
            "h3 must be an array of short strings, never objects."
        )
        user = f"""Brand: {brand_name}
Country: {country}
Language: English. Write every title, hook, slide and CTA in English.
Current year: {year}. If a title, H2, hook or slide mentions a year, it must be {year}. Never use older years ({stale_years}).
Create one multi-format content blueprint per keyword. Intent must be informational, commercial, or transactional.
Blog answers search-intent gaps with H1 plus H2/H3 outline (no meta description). Video is YouTube/short-form. Carousel is LinkedIn/Instagram (hook, 2–5 value slides, CTA).
Keywords JSON:
{json.dumps(payload, ensure_ascii=False)}"""
    else:
        system = (
            "Sos estratega senior de SEO y contenidos. Respondé solo JSON UTF-8 válido, sin markdown. "
            "Schema: {\"ideas\":[{keyword,intent,blog:{h1,h2_h3:[{h2,h3:string[]}]},"
            "video:{hook,timestamps:[{t,topic}],on_screen_cta},carousel:{slides:[{n,role,copy}],visual_concept}}]}. "
            "h3 tiene que ser un array de strings cortos, nunca objetos."
        )
        user = f"""Marca: {brand_name}
País: {country}
Idioma: español del mercado. Todos los títulos, ganchos, slides y CTA en español.
Año actual: {year}. Si un título, H2, gancho o slide menciona un año, tiene que ser {year}. Nunca uses años viejos ({stale_years}).
Un blueprint multi-formato por keyword. Intent: informational, commercial o transactional.
Blog con H1 y H2/H3 que cubran gaps de intención (sin meta description). Video YouTube/corto. Carrusel LinkedIn/Instagram (gancho, 2–5 valor, CTA).
Keywords JSON:
{json.dumps(payload, ensure_ascii=False)}"""

    model = _model()
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **openai_chat_sampling_kwargs(0.7, model=model),
        )
        record_openai_chat_response(response)
        text = ""
        if response.choices:
            text = (response.choices[0].message.content or "").strip()
        parsed = json.loads(_strip_fence(text))
        ideas = parsed.get("ideas") if isinstance(parsed, dict) else parsed
        if not isinstance(ideas, list):
            return fallbacks
        by_kw = {}
        for idea in ideas:
            if isinstance(idea, dict) and idea.get("keyword"):
                by_kw[str(idea["keyword"]).strip().casefold()] = idea
        out: List[Dict[str, Any]] = []
        for row, fb in zip(keywords, fallbacks):
            kw = str(row.get("keyword") or "")
            raw = by_kw.get(kw.casefold())
            bp = _normalize_blueprint(raw, kw, english=english)
            out.append(
                {
                    "keyword": kw,
                    "keyword_id": row.get("id"),
                    **bp,
                    "copy_source": "openai" if raw else "heuristic",
                    "model": model if raw else None,
                }
            )
        return out
    except Exception:
        logger.exception("content-gap ideas OpenAI failed")
        return fallbacks
