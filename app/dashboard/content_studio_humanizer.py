"""Deterministic + LLM humanizer based on the humanizer skill (Wikipedia AI-writing signs)."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

_AI_OPENERS = re.compile(
    r"^\s*(great question!|you'?re absolutely right[.!]?|of course!|certainly!|"
    r"here'?s what you need to know[:.]?|let'?s dive in[:.]?|let'?s explore[:.]?|"
    r"without further ado[:.]?|i hope this helps[.!]?|look,|honestly\?|here'?s the thing,)\s*",
    re.I,
)
_NOT_JUST = re.compile(
    r"it'?s not (just|only|merely) (?P<x>[^.;:]{3,80}),?\s*it'?s (?P<y>[^.;:]{3,80})",
    re.I,
)
_FILLER = [
    (re.compile(r"\bin order to\b", re.I), "to"),
    (re.compile(r"\bdue to the fact that\b", re.I), "because"),
    (re.compile(r"\bat this point in time\b", re.I), "now"),
    (re.compile(r"\bin the event that\b", re.I), "if"),
    (re.compile(r"\bit is important to note that\b", re.I), ""),
    (re.compile(r"\bin today'?s fast-paced world,?\s*", re.I), ""),
    (re.compile(r"\bat the end of the day,?\s*", re.I), ""),
    (re.compile(r"\bthe real question is\b", re.I), "the question is"),
    (re.compile(r"\bat its core,?\s*", re.I), ""),
    (re.compile(r"\bwhat really matters is\b", re.I), ""),
]
_AI_WORDS = re.compile(
    r"\b(delve|underscores|showcasing|pivotal|vibrant tapestry|testament to|"
    r"evolving landscape|indelible mark|game-changer|leverage synergies)\b",
    re.I,
)
_EM_DASH = re.compile(r"\s*[—–]+\s*|\s+--\s+")
_CURLY = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})
_EMOJI = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U0001F600-\U0001F64F]",
)
_TITLE_CASE_HEADING = re.compile(r"^(?P<pre>#{1,3}\s+|[A-Z][a-z].{8,})")


def _capitalize_first(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return t
    i = 0
    while i < len(t) and t[i] in "¿¡\"'“”«":
        i += 1
    if i >= len(t):
        return t
    return t[:i] + t[i].upper() + t[i + 1 :]


def _sentence_case(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return t
    words = t.split()
    if len(words) >= 3:
        titled = sum(1 for w in words if w[:1].isupper() and w.lower() not in {"a", "the", "of", "and", "for", "to", "in"})
        if titled >= max(3, len(words) - 1):
            out = [words[0]]
            for w in words[1:]:
                if w.isupper() and len(w) <= 4:
                    out.append(w)
                elif w[:1].isupper() and w[1:].islower():
                    out.append(w.lower())
                else:
                    out.append(w)
            t = " ".join(out)
    return _capitalize_first(t)


def humanize_text(text: str) -> str:
    """Apply deterministic humanizer rules. Does not invent facts."""
    s = (text or "").translate(_CURLY)
    s = _EM_DASH.sub(". ", s)
    s = _EMOJI.sub("", s)
    s = _AI_OPENERS.sub("", s)
    s = _NOT_JUST.sub(lambda m: m.group("y").strip().rstrip("."), s)
    for pat, repl in _FILLER:
        s = pat.sub(repl, s)
    s = _AI_WORDS.sub("", s)
    s = s.replace("**", "")
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+\.", ".", s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def humanize_heading(text: str) -> str:
    return humanize_text(_sentence_case(text))


def _walk(value: Any, *, heading: bool = False) -> Any:
    if isinstance(value, str):
        return humanize_heading(value) if heading else humanize_text(value)
    if isinstance(value, list):
        return [_walk(v, heading=heading) for v in value]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            key = str(k).lower()
            if key in {"url", "watch_url", "search_url", "thumb", "embed", "source_url", "href"}:
                out[k] = v
                continue
            as_heading = heading or key in {"h2", "h3", "title", "heading"}
            out[k] = _walk(v, heading=as_heading)
        return out
    return value


def humanize_article_fields(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    return _walk(payload)


def remaining_ai_tells(text: str) -> List[str]:
    found: List[str] = []
    if "—" in text or "–" in text or " -- " in text:
        found.append("dash")
    if "“" in text or "”" in text:
        found.append("curly_quotes")
    if _AI_OPENERS.search(text):
        found.append("chatbot_opener")
    if _NOT_JUST.search(text):
        found.append("not_just")
    if re.search(r"\b(delve|pivotal|testament|landscape)\b", text, re.I):
        found.append("ai_word")
    return found


def humanize_with_llm(text: str, *, writing_sample: str = "", english: bool = False) -> str:
    """Second pass: rewrite prose with humanizer skill rules. Falls back to deterministic."""
    cleaned = humanize_text(text)
    if len(cleaned) < 40:
        return cleaned
    try:
        from app.dashboard.analytics import openai_chat_sampling_kwargs
        from app.setup.ai_logic import _client
        from app.dashboard.scan_api_costs import record_openai_chat_response

        client = _client()
    except Exception as e:
        logger.info("content-studio humanizer: OpenAI skipped: %s", e)
        return cleaned

    sample = (writing_sample or "").strip()[:1800]
    if english:
        system = (
            "Rewrite the draft so it reads like a person, not a chatbot. Keep every fact, "
            "name, number, date, quote and citation. Do not add new facts. No em dashes. "
            "No chatbot closings. Match the writing sample if one is provided. Return only the rewrite."
        )
        user = f"Writing sample:\n{sample or '(none)'}\n\nDraft:\n{cleaned}"
    else:
        system = (
            "Reescribí el borrador para que suene a una persona, no a un chatbot. "
            "Conservá cada dato, nombre, número, fecha, cita. No inventes hechos. "
            "Sin rayas largas. Sin cierres de asistente. Si hay muestra de escritura, copiá ese ritmo. "
            "Devolvé solo el texto reescrito."
        )
        user = f"Muestra de escritura:\n{sample or '(ninguna)'}\n\nBorrador:\n{cleaned}"
    model = (os.getenv("OPENAI_CONTENT_STUDIO_MODEL") or "gpt-6-luna").strip()
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **openai_chat_sampling_kwargs(0.4, model=model),
        )
        record_openai_chat_response(response)
        out = ""
        if response.choices:
            out = (response.choices[0].message.content or "").strip()
        out = humanize_text(out)
        if not out or remaining_ai_tells(out) and len(out) < len(cleaned) * 0.4:
            return cleaned
        return out
    except Exception:
        logger.exception("content-studio humanizer LLM failed")
        return cleaned


def humanize_json_blob(raw: str) -> str:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return humanize_text(raw)
    return json.dumps(humanize_article_fields(data), ensure_ascii=False)
