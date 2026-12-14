"""Article cleanup plus a Claude Haiku review that only returns recommendations."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

import httpx

from app.dashboard.content_studio_article import is_useful_bold_span
from app.dashboard.content_studio_humanizer import humanize_text

logger = logging.getLogger(__name__)

_DEFAULT_QA_MODEL = "claude-haiku-5-5"
_ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
_DROP_RECOMMENDATION = re.compile(
    r"\b(geo|serp|content studio|esta revisi[oó]n|this review)\b|"
    r"\binvent(?:ed|ar|a|á|e)\b|dato(?:s)? nuevo(?:s)?|new facts?|nueva ley|"
    r"agreg[aá] un precio|add a price|incluye una cifra",
    re.I,
)
_INSTRUCTION_LINE = re.compile(
    r"("
    r"\bescrib[íi]\b|"
    r"\bwrite\b.{0,40}\bbrief\b|"
    r"brief a un colega|"
    r"brief a colleague|"
    r"si public[áa]s|"
    r"if you publish|"
    r"p[áa]ginas que ya rankean|"
    r"pages that already rank|"
    r"copi[áa] el esquema|"
    r"copy the outline|"
    r"siguiente filtro [uú]til|"
    r"next useful check|"
    r"nombr[áa] primero la traba|"
    r"name the (real )?constraint first|"
    r"respuesta que le dar[íi]as a un colega|"
    r"the way you would brief|"
    r"versi[oó]n [uú]til de\b|"
    r"useful version of\b|"
    r"falta la excepci[oó]n local|"
    r"un ejemplo corto vale m[aá]s que un eslogan|"
    r"a short example beats a slogan|"
    r"sin expertos an[oó]nimos|"
    r"unnamed experts|"
    r"mesa editorial|"
    r"editorial desk|"
    r"no copies oraciones|"
    r"do not copy sentences|"
    r"prompt_answer|"
    r"an[áa]lisis GEO|"
    r"content studio|"
    r"riguroso proceso de selecci[oó]n|"
    r"proceso de selecci[oó]n riguroso|"
    r"trabajo de alta calidad garantizado|"
    r"alta calidad y sin complicaciones|"
    r"las mejores manos|"
    r"rese[nñ]as de clientes como gu[ií]a confiable"
    r")",
    re.I,
)
_SLOGAN = re.compile(
    r"^(proceso de selecci[oó]n riguroso|trabajo de alta calidad garantizado|"
    r"atenci[oó]n personalizada|calidad premium|los mejores del mercado|"
    r"rese[nñ]as de clientes como gu[ií]a confiable)[.!]?$",
    re.I,
)
_LEAK_TAIL_NUM = re.compile(r"\s+\d{1,3}\.\s*$")
_BLOCK = re.compile(
    r"(<(?:p|li|blockquote|h[1-6])[^>]*>)(.*?)(</(?:p|li|blockquote|h[1-6])>)",
    re.I | re.S,
)
_BOLD = re.compile(r"__([^_]{1,80})__")
_STRONG = re.compile(r"<strong>([^<]{1,80})</strong>", re.I)
_TEAM_HTML = re.compile(
    r"\b(equipo\s+(editorial|crecerank)|editorial\s+team|crecerank\s+team)\b",
    re.I,
)
_FACT = re.compile(
    r"\b(\d[\d.,]*\s*(?:%|m2|m²|hs|horas?|d[íi]as?|pesos?|USD|EUR|años?|manos?)?)\b",
    re.I,
)


def qa_model() -> str:
    return (os.getenv("ANTHROPIC_CONTENT_QA_MODEL") or _DEFAULT_QA_MODEL).strip() or _DEFAULT_QA_MODEL


def is_instruction_leak(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    if _INSTRUCTION_LINE.search(raw):
        return True
    if _SLOGAN.match(raw):
        return True
    if _LEAK_TAIL_NUM.search(raw) and _INSTRUCTION_LINE.search(_LEAK_TAIL_NUM.sub("", raw)):
        return True
    return False


def _plain_text(html_or_text: str) -> str:
    return re.sub(r"<[^>]+>", " ", html_or_text or "")


def html_has_leaks(html_doc: str) -> bool:
    for match in _BLOCK.finditer(html_doc or ""):
        if is_instruction_leak(_plain_text(match.group(2))):
            return True
    return bool(_INSTRUCTION_LINE.search(_plain_text(html_doc or "")))


def _unwrap_useless_strong(html_doc: str) -> str:
    raw = html_doc or ""

    def _keep(match: re.Match[str]) -> str:
        inner = match.group(1)
        after = raw[match.end() : match.end() + 1]
        if after and after.isalpha():
            return inner
        if not is_useful_bold_span(inner):
            return inner
        return match.group(0)

    return _STRONG.sub(_keep, raw)


def sanitize_published_html(html_doc: str) -> str:
    """Drop stored blocks that are writing instructions or slogan filler."""

    def _keep(match: re.Match[str]) -> str:
        inner = _plain_text(match.group(2))
        if is_instruction_leak(inner):
            return ""
        return match.group(0)

    return _unwrap_useless_strong(_BLOCK.sub(_keep, html_doc or ""))


def article_has_leaks(article: Dict[str, Any]) -> bool:
    if html_has_leaks(str((article or {}).get("html") or "")):
        return True
    blob_parts: List[str] = []
    for key in ("title", "tldr", "meta_description"):
        if isinstance((article or {}).get(key), str):
            blob_parts.append(article[key])
    for sec in (article or {}).get("sections") or []:
        if not isinstance(sec, dict):
            continue
        blob_parts.extend(str(sec.get(k) or "") for k in ("h2", "lead"))
        blob_parts.extend(str(x) for x in (sec.get("paragraphs") or []))
        blob_parts.extend(str(x) for x in (sec.get("bullets") or []))
    return any(is_instruction_leak(part) for part in blob_parts if part)


def rebalance_bold(text: str, *, max_spans: int = 2, max_words: int = 6) -> str:
    raw = (text or "").strip()
    if not raw:
        return raw
    found = [m.group(1).strip() for m in _BOLD.finditer(raw)]
    plain = _BOLD.sub(r"\1", raw)
    keep: List[str] = []
    for span in found:
        words = span.split()
        if not words or len(words) > max_words or len(span) > 48:
            continue
        if is_instruction_leak(span):
            continue
        if not is_useful_bold_span(span):
            continue
        if span not in keep:
            keep.append(span)
        if len(keep) >= max_spans:
            break
    if not keep:
        match = _FACT.search(plain)
        if match:
            keep.append(match.group(1).strip())
    out = plain
    for span in keep:
        out = out.replace(span, f"__{span}__", 1)
    return out


def _clean_string(value: str, *, heading: bool = False) -> Optional[str]:
    text = humanize_text(value)
    if not text or is_instruction_leak(text):
        return None
    if heading:
        return text
    return rebalance_bold(text)


def _clean_list(items: Any, *, heading: bool = False) -> List[str]:
    out: List[str] = []
    for raw in items or []:
        cleaned = _clean_string(str(raw), heading=heading)
        if cleaned:
            out.append(cleaned)
    return out


def strip_instruction_leakage(article: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(article, dict):
        return {}
    out = dict(article)
    for key in ("title", "meta_description", "tldr"):
        if isinstance(out.get(key), str):
            cleaned = _clean_string(out[key], heading=key == "title")
            if cleaned:
                out[key] = cleaned
    secs = []
    for sec in out.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        packed = dict(sec)
        h2 = _clean_string(str(packed.get("h2") or ""), heading=True)
        if not h2:
            continue
        packed["h2"] = h2
        if packed.get("lead"):
            packed["lead"] = _clean_string(str(packed.get("lead") or "")) or ""
        packed["paragraphs"] = _clean_list(packed.get("paragraphs"))
        packed["bullets"] = _clean_list(packed.get("bullets"))
        quote = packed.get("quote")
        if isinstance(quote, dict):
            text = _clean_string(str(quote.get("text") or ""))
            if text:
                packed["quote"] = {**quote, "text": text}
            else:
                packed.pop("quote", None)
        elif isinstance(quote, str):
            text = _clean_string(quote)
            if text:
                packed["quote"] = text
            else:
                packed.pop("quote", None)
        h3s = []
        for sub in packed.get("h3s") or []:
            if not isinstance(sub, dict):
                continue
            h3 = _clean_string(str(sub.get("h3") or ""), heading=True)
            if not h3:
                continue
            h3s.append({"h3": h3, "paragraphs": _clean_list(sub.get("paragraphs"))})
        packed["h3s"] = h3s
        secs.append(packed)
    if secs:
        out["sections"] = secs
    faqs = []
    for faq in out.get("faqs") or []:
        if not isinstance(faq, dict):
            continue
        q = _clean_string(str(faq.get("q") or ""), heading=True)
        a = _clean_string(str(faq.get("a") or ""))
        if q and a:
            faqs.append({"q": q, "a": a})
    if faqs:
        out["faqs"] = faqs
    pa = out.get("prompt_answer")
    if isinstance(pa, dict):
        answer = _clean_string(str(pa.get("answer") or ""))
        bullets = _clean_list(pa.get("bullets"))
        paragraphs = _clean_list(pa.get("paragraphs"))
        prompt = humanize_text(str(pa.get("prompt") or ""))
        if prompt and (answer or paragraphs):
            out["prompt_answer"] = {
                **pa,
                "prompt": prompt,
                "answer": answer or "",
                "bullets": bullets,
                "paragraphs": paragraphs,
            }
        else:
            out["prompt_answer"] = {}
    if isinstance(out.get("html"), str) and out["html"]:
        out["html"] = sanitize_published_html(out["html"])
    return out


def sanitize_stored_article(article: Dict[str, Any], *, english: bool = False) -> Dict[str, Any]:
    """Clean a previously saved article so old fitter leaks never reach the UI."""
    if not isinstance(article, dict):
        return {}
    from app.dashboard.content_studio_article import (
        article_word_count,
        assemble_article_html,
        ensure_person_author,
        ensure_useful_tldr,
        is_team_author_name,
        tldr_text,
    )

    out = dict(article)
    use_english = bool(out.get("english") if out.get("english") is not None else english)
    draft = dict(out.get("draft") or {})
    for key in ("title", "tldr", "author", "sections", "table", "chart", "faqs", "prompt_answer", "videos", "keyword", "brand_url", "brand_name", "country"):
        if key not in draft and out.get(key):
            draft[key] = out.get(key)
    cleaned_draft = strip_instruction_leakage(draft)
    keyword = str(cleaned_draft.get("keyword") or out.get("keyword") or "")
    brand = str(cleaned_draft.get("brand_name") or out.get("brand") or "")
    country = str(cleaned_draft.get("country") or "")
    cleaned_draft["author"] = ensure_person_author(
        cleaned_draft.get("author"),
        keyword=keyword,
        brand=brand,
        country=country,
        english=use_english,
    )
    cleaned_draft["tldr"] = ensure_useful_tldr(
        cleaned_draft.get("tldr"),
        keyword=keyword,
        brand=brand,
        english=use_english,
    )
    out["author"] = cleaned_draft["author"]
    out["tldr"] = cleaned_draft["tldr"]
    out["html"] = sanitize_published_html(str(out.get("html") or ""))
    author_name = ""
    if isinstance(draft.get("author"), dict):
        author_name = str(draft["author"].get("name") or "")
    thin_tldr = len(tldr_text(draft.get("tldr")).split()) < 28
    needs_rebuild = (
        html_has_leaks(out["html"])
        or article_has_leaks(cleaned_draft)
        or is_team_author_name(author_name)
        or thin_tldr
        or bool(_TEAM_HTML.search(out["html"] or ""))
    )
    if needs_rebuild and cleaned_draft.get("sections"):
        cleaned_draft["videos"] = out.get("videos") or cleaned_draft.get("videos") or []
        cleaned_draft["carousel"] = out.get("carousel") or []
        cleaned_draft["stock"] = {}
        html_doc = sanitize_published_html(assemble_article_html(cleaned_draft, english=use_english))
        out["html"] = html_doc
        out["word_count"] = article_word_count(html_doc)
        out["draft"] = cleaned_draft
    return out


def _draft_for_review(article: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "title": article.get("title"),
        "tldr": article.get("tldr"),
        "sections": article.get("sections"),
        "faqs": article.get("faqs"),
        "prompt_answer": article.get("prompt_answer"),
        "table": article.get("table"),
        "chart": article.get("chart"),
    }


def _strip_fence(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.split("\n")
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_json_object(raw: str) -> Optional[Dict[str, Any]]:
    text = _strip_fence(raw)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None


def parse_review_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Recommendations only. A rewritten article in the payload is ignored."""
    raw_items = data.get("recommendations") if isinstance(data, dict) else None
    recommendations: List[Dict[str, str]] = []
    if isinstance(raw_items, list):
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            problem = str(item.get("problem") or "").strip()
            change = str(item.get("change") or "").strip()
            where = str(item.get("where") or "").strip()
            if not problem and not change:
                continue
            recommendations.append(
                {
                    "id": str(item.get("id") or "").strip(),
                    "where": where,
                    "problem": problem,
                    "change": change,
                }
            )
    return {"ok": bool(data.get("ok")) if isinstance(data, dict) else False, "recommendations": recommendations}


def filter_recommendations(items: Any) -> List[Dict[str, str]]:
    """Drop empty notes and ones that ask for new facts or talk about the review itself."""
    out: List[Dict[str, str]] = []
    if not isinstance(items, list):
        return out
    for item in items:
        if not isinstance(item, dict):
            continue
        problem = str(item.get("problem") or "").strip()
        change = str(item.get("change") or "").strip()
        where = str(item.get("where") or "").strip()
        if not problem and not change:
            continue
        if _DROP_RECOMMENDATION.search(f"{where} {problem} {change}"):
            continue
        out.append(
            {
                "id": str(item.get("id") or "").strip() or f"r{len(out) + 1}",
                "where": where[:180],
                "problem": problem[:400],
                "change": change[:400],
            }
        )
        if len(out) >= 8:
            break
    return out


def _review_prompts(payload: str, *, keyword: str, brand: str, english: bool) -> tuple[str, str]:
    if english:
        system = (
            "You are an editor from a different company than the writer. Do not rewrite the article. "
            "Return only UTF-8 JSON: {ok:boolean,recommendations:[{id,where,problem,change}]}. "
            "change is one concrete edit, not a new article. "
            "Flag writing-instruction leaks, slogans, a thin summary, bad bold, repetition, "
            "and claims the draft does not support. "
            "Bold should be at most two short phrases (2-6 words) per paragraph. "
            "Do not ask for new prices, laws or figures. "
            "Do not mention GEO, SERP or this review. "
            "If the draft is usable, ok=true and recommendations=[]."
        )
        user = f"Keyword: {keyword}\nBrand: {brand}\nDraft JSON:\n{payload}"
    else:
        system = (
            "Sos un editor de otra empresa, no el que escribio el borrador. No reescribas el articulo. "
            "Responde solo JSON UTF-8: {ok:boolean,recommendations:[{id,where,problem,change}]}. "
            "change es un cambio concreto, no un articulo nuevo. "
            "Marca fugas de instrucciones de redaccion, esloganes, un resumen flojo, negritas mal puestas, "
            "repeticion y afirmaciones que el borrador no sostiene. "
            "La negrita es como maximo dos frases cortas (2-6 palabras) por parrafo. "
            "No pidas precios, leyes ni cifras nuevas. "
            "No menciones GEO, SERP ni esta revision. "
            "Si el borrador sirve, ok=true y recommendations=[]."
        )
        user = f"Keyword: {keyword}\nMarca: {brand}\nJSON del borrador:\n{payload}"
    return system, user


def fetch_recommendations(
    article: Dict[str, Any],
    *,
    keyword: str,
    brand: str,
    english: bool,
) -> Optional[Dict[str, Any]]:
    """Ask Claude Haiku for recommendations. None when the key is missing or the call fails."""
    key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        logger.info("content-studio QA skipped: ANTHROPIC_API_KEY ausente")
        return None
    model = qa_model()
    payload = json.dumps(_draft_for_review(article), ensure_ascii=False)[:14000]
    system, user = _review_prompts(payload, keyword=keyword, brand=brand, english=english)
    timeout = float(os.getenv("ANTHROPIC_CONTENT_QA_TIMEOUT", "60") or "60")
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                _ANTHROPIC_MESSAGES_URL,
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 1500,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
            response.raise_for_status()
            body = response.json()
        parts = [
            str(block.get("text") or "")
            for block in (body.get("content") or [])
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        data = _parse_json_object("\n".join(parts))
        if not data:
            logger.warning("content-studio QA: Claude no devolvio JSON model=%s", model)
            return None
        parsed = parse_review_payload(data)
        parsed["qa_model"] = str(body.get("model") or model)
        return parsed
    except Exception:
        logger.exception("content-studio QA failed model=%s", model)
        return None


def polish_article(
    article: Dict[str, Any],
    *,
    keyword: str,
    brand: str,
    english: bool,
    review: bool = True,
) -> Dict[str, Any]:
    """Limpieza fija. La revisión de Claude y la segunda pasada del escritor viven en review_and_revise."""
    del review
    from app.dashboard.content_studio_article import ensure_person_author, ensure_useful_tldr

    cleaned = strip_instruction_leakage(article if isinstance(article, dict) else {})
    cleaned["author"] = ensure_person_author(
        cleaned.get("author"),
        keyword=keyword,
        brand=brand,
        country=str(cleaned.get("country") or ""),
        english=english,
    )
    cleaned["tldr"] = ensure_useful_tldr(
        cleaned.get("tldr"),
        keyword=keyword,
        brand=brand,
        english=english,
    )
    return strip_instruction_leakage(cleaned)
