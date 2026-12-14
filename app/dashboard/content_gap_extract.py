"""Step 1: brand-setup keywords + search queries inferred from analysis prompts."""
from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard.content_plan_openai import content_plan_output_english
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.ai_logic import _client, get_country_name
from app.setup.models import Brand, active_analysis_prompts

logger = logging.getLogger(__name__)

ORIGIN_PROMPT = "prompt"
ORIGIN_USER = "user"
ORIGIN_PRIORITY = (ORIGIN_USER, ORIGIN_PROMPT)

MAX_KEYWORD_CHARS = 80
MAX_PHRASE_WORDS = 8
MIN_TOKEN_CHARS = 2
DEFAULT_MAX_CANDIDATES = 40
_DEFAULT_MODEL = "gpt-6-luna"

# English-market countries for content language (ISO 3166-1 alpha-2).
ANGLO_COUNTRIES = frozenset({"US", "GB", "AU", "NZ", "IE", "CA"})

# CreceRank product terms — drop them unless the analyzed brand is CreceRank.
_PLATFORM_NOISE = frozenset(
    {
        "crecerank",
        "crece rank",
        "herramientas seo",
        "herramienta seo",
        "herramientas geo",
        "herramienta geo",
        "seo para ia",
        "visibilidad ia",
        "visibilidad en chatgpt",
        "posicionamiento geo",
        "llmo",
        "mejores herramientas de visibilidad ia",
    }
)
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "of", "to", "in", "a", "an", "or", "on", "with",
        "de", "la", "el", "en", "y", "o", "para", "con", "los", "las", "un", "una",
        "del", "por", "best", "top", "como", "que", "what", "how",
    }
)


def _model() -> str:
    return (os.getenv("OPENAI_CONTENT_GAP_MODEL") or _DEFAULT_MODEL).strip() or _DEFAULT_MODEL


def fold_keyword(text: str) -> str:
    """Lowercase, strip accents, collapse whitespace — used as the unique key."""
    raw = unicodedata.normalize("NFKD", (text or "").strip().lower())
    no_marks = "".join(ch for ch in raw if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", no_marks).strip()


def clean_keyword_text(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    t = t.strip(".,;:¡!¿?\"'“”‘’()[]{}")
    return re.sub(r"\s+", " ", t).strip()


def content_gap_output_english(country_iso: str, texts: Optional[Sequence[str]] = None) -> bool:
    """English copy when the selected market is Anglo-Saxon, or the texts themselves are English."""
    cc = (country_iso or "").strip().upper()[:2]
    if cc == "UK":
        cc = "GB"
    if cc in ANGLO_COUNTRIES:
        return True
    return content_plan_output_english(cc, list(texts or []))


def _is_crecerank_brand(brand: Any) -> bool:
    blob = fold_keyword(
        " ".join(
            str(x or "")
            for x in (
                getattr(brand, "official_name", None),
                getattr(brand, "url", None),
            )
        )
    )
    return "crecerank" in blob or "crece rank" in blob


def _is_platform_noise(text: str, *, brand: Any = None) -> bool:
    if brand is not None and _is_crecerank_brand(brand):
        return False
    key = fold_keyword(clean_keyword_text(text))
    if not key:
        return False
    if key in _PLATFORM_NOISE or key.startswith("crecerank"):
        return True
    return any(key == n or key.startswith(n + " ") or key.endswith(" " + n) for n in _PLATFORM_NOISE)


def _context_tokens(parts: Iterable[str]) -> set[str]:
    tokens: set[str] = set()
    for raw in parts:
        for tok in fold_keyword(raw).split():
            if len(tok) >= 4 and tok not in _STOPWORDS:
                tokens.add(tok)
    return tokens


def _related_to_context(text: str, ctx: set[str]) -> bool:
    if not ctx:
        return True
    kws = [t for t in fold_keyword(clean_keyword_text(text)).split() if len(t) >= 4 and t not in _STOPWORDS]
    if not kws:
        return True
    return any(t in ctx for t in kws)


def _looks_like_question(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if "?" in t or "¿" in t:
        return True
    low = fold_keyword(t)
    starters = (
        "cuales son", "cuál es", "cual es", "que empresa", "qué empresa",
        "como puedo", "cómo puedo", "where can", "what are", "which company",
        "who do you", "recommend", "recomend",
    )
    return any(low.startswith(s) for s in starters) or len(t.split()) > MAX_PHRASE_WORDS


def _phrase_ok(text: str, *, origin: str) -> bool:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t or len(t) > MAX_KEYWORD_CHARS:
        return False
    words = t.split()
    if not words or len(words) > MAX_PHRASE_WORDS:
        return False
    if origin == ORIGIN_USER:
        return len(fold_keyword(t)) >= MIN_TOKEN_CHARS
    if _looks_like_question(t):
        return False
    if len(words) < 2 and len(fold_keyword(t)) < 4:
        return False
    return True


def _add_candidate(
    bucket: Dict[str, Dict[str, Any]],
    text: str,
    origin: str,
    example: Optional[str] = None,
) -> None:
    display = clean_keyword_text(text)
    if not display or not _phrase_ok(display, origin=origin):
        return
    key = fold_keyword(display)
    if not key or len(key) < MIN_TOKEN_CHARS:
        return
    row = bucket.get(key)
    if row is None:
        bucket[key] = {
            "keyword": display[:MAX_KEYWORD_CHARS],
            "keyword_norm": key[:MAX_KEYWORD_CHARS],
            "origins": [origin],
            "origin_examples": {origin: (example or display)[:240]},
        }
        return
    if origin not in row["origins"]:
        row["origins"].append(origin)
    examples = row.get("origin_examples") or {}
    if origin not in examples:
        examples[origin] = (example or display)[:240]
        row["origin_examples"] = examples
    if any(unicodedata.category(ch) == "Mn" for ch in unicodedata.normalize("NFKD", display)):
        row["keyword"] = display[:MAX_KEYWORD_CHARS]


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


def parse_llm_keywords(raw: Any) -> List[str]:
    """Accept {keywords:[...]} or a bare list of strings."""
    if isinstance(raw, str):
        try:
            raw = json.loads(_strip_fence(raw))
        except json.JSONDecodeError:
            return []
    items: List[Any]
    if isinstance(raw, dict):
        items = raw.get("keywords") or raw.get("queries") or []
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    out: List[str] = []
    for it in items:
        if isinstance(it, str):
            out.append(it.strip())
        elif isinstance(it, dict):
            k = it.get("keyword") or it.get("query") or it.get("text")
            if isinstance(k, str) and k.strip():
                out.append(k.strip())
    return out


def infer_keywords_from_prompts(
    prompts: Sequence[str],
    *,
    country_iso: str,
    user_keywords: Sequence[str],
    brand_name: str = "",
    domain: str = "",
) -> Tuple[List[str], str]:
    """
    Turn tracking prompts into Google-like search keywords.
    Returns (keywords, source) where source is openai | none.
    """
    texts = [re.sub(r"\s+", " ", (p or "").strip()) for p in prompts if (p or "").strip()]
    if not texts:
        return [], "none"
    english = content_gap_output_english(country_iso, texts + list(user_keywords or []))
    country = get_country_name(country_iso)
    seeds = [s.strip() for s in user_keywords if str(s).strip()]
    try:
        client = _client()
    except Exception as e:
        logger.warning("content-gap extract: OpenAI unavailable: %s", e)
        return [], "none"

    payload = {
        "country": country,
        "user_setup_keywords": seeds,
        "prompts": texts[:40],
        "brand_name": (brand_name or "").strip(),
        "domain": (domain or "").strip(),
    }
    if english:
        system = (
            "You extract Google search keywords from AI-assistant prompts. "
            "Reply with only valid UTF-8 JSON: {\"keywords\":[\"...\"]}."
        )
        user = f"""Turn these tracking prompts into the search queries a person would type in Google in {country}.

Rules:
- 2 to 6 words each. Not a full question. No question marks.
- Do not copy a prompt verbatim.
- Do not emit single filler words (best, top, how, what, cuales, mejores as a lone token).
- Do not repeat the user's setup keywords; those are already stored separately.
- Only keywords that match the topic of these prompts (this brand). Never generic SEO/GEO tool terms unless they appear in the prompts.
- Do not include the tracked brand name or domain.
- Language of the market ({country}). 8–25 keywords, most useful first.

Input:
{json.dumps(payload, ensure_ascii=False)}"""
    else:
        system = (
            "Extraés keywords de Google a partir de prompts de un asistente de IA. "
            "Respondé solo JSON UTF-8 válido: {\"keywords\":[\"...\"]}."
        )
        user = f"""Convertí estos prompts de tracking en consultas que una persona escribiría en Google en {country}.

Reglas:
- 2 a 6 palabras. No es una pregunta completa. Sin signos de pregunta.
- No copies el prompt entero.
- No emitas palabras sueltas de relleno (mejores, cual, cómo, top).
- No repitas las keywords de setup; esas ya se guardan aparte.
- Solo keywords del tema de estos prompts (esta marca). Nada de herramientas SEO/GEO genéricas salvo que aparezcan en los prompts.
- No incluyas el nombre de la marca trackeada ni el dominio.
- Idioma del mercado ({country}). 8–25 keywords, las más útiles primero.

Input:
{json.dumps(payload, ensure_ascii=False)}"""

    model = _model()
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **openai_chat_sampling_kwargs(0.3, model=model),
        )
        record_openai_chat_response(response)
        text = ""
        if response.choices:
            text = (response.choices[0].message.content or "").strip()
        kws = parse_llm_keywords(text)
        return kws, "openai"
    except Exception:
        logger.exception("content-gap extract OpenAI failed")
        return [], "none"


def consolidate_candidates(
    sources: Dict[str, List[str]],
    *,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
) -> List[Dict[str, Any]]:
    bucket: Dict[str, Dict[str, Any]] = {}
    for origin in ORIGIN_PRIORITY:
        for raw in sources.get(origin) or []:
            _add_candidate(bucket, raw, origin, example=raw)
    ranked = sorted(
        bucket.values(),
        key=lambda row: (
            0 if ORIGIN_USER in (row.get("origins") or []) else 1,
            row.get("keyword_norm") or "",
        ),
    )
    if max_candidates > 0:
        ranked = ranked[: max(1, int(max_candidates))]
    for row in ranked:
        origins = [o for o in ORIGIN_PRIORITY if o in (row.get("origins") or [])]
        leftovers = [o for o in (row.get("origins") or []) if o not in origins]
        row["origins"] = origins + leftovers
    return ranked


def extract_candidates_for_brand(
    brand: Brand,
    extra_keywords: Optional[Iterable[str]] = None,
    *,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    country_iso: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    prompts = [p.text for p in active_analysis_prompts(brand) if (p.text or "").strip()]
    setup_kws = [k.keyword for k in (brand.keywords or []) if (k.keyword or "").strip()]
    extras = [str(x).strip() for x in (extra_keywords or []) if str(x).strip()]
    cc = (country_iso or getattr(brand, "country_iso", "") or "US").strip().upper()[:2]
    ctx = _context_tokens(
        [
            getattr(brand, "official_name", "") or "",
            getattr(brand, "url", "") or "",
            *prompts,
        ]
    )

    def _keep_setup(raw: str) -> bool:
        return not _is_platform_noise(raw, brand=brand)

    setup_kept = [k for k in setup_kws if _keep_setup(k)]
    user_kws = setup_kept + extras

    inferred, llm_source = infer_keywords_from_prompts(
        prompts,
        country_iso=cc,
        user_keywords=setup_kept,
        brand_name=getattr(brand, "official_name", "") or "",
        domain=getattr(brand, "url", "") or "",
    )
    inferred_kept = [
        k
        for k in inferred
        if not _is_platform_noise(k, brand=brand) and _related_to_context(k, ctx)
    ]
    rows = consolidate_candidates(
        {
            ORIGIN_USER: user_kws,
            ORIGIN_PROMPT: inferred_kept,
        },
        max_candidates=max_candidates,
    )
    stats = {
        "prompts": len(prompts),
        "user_seeds": len(user_kws),
        "setup_dropped": len(setup_kws) - len(setup_kept),
        "llm_keywords": len(inferred_kept),
        "llm_dropped": len(inferred) - len(inferred_kept),
        "llm_source": llm_source,
        "candidates": len(rows),
        "english": content_gap_output_english(cc, [r["keyword"] for r in rows] + prompts),
    }
    return rows, stats
