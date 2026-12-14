"""LLM drafts: why this URL matters + 3 paste-ready comments (aporte / pregunta / experiencia)."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard.content_gap_extract import ANGLO_COUNTRIES
from app.dashboard.content_gap_ideas import refresh_stale_years
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.dashboard.ugc_mention_urls import is_generic_channel_title, tidy_ugc_caption
from app.setup.ai_logic import _client, get_country_name

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "gpt-6-luna"
_CHANNELS = frozenset({"youtube", "reddit", "linkedin", "instagram"})
_CHANNEL_LIMITS: Dict[str, Tuple[int, int]] = {
    "instagram": (55, 320),
    "reddit": (70, 480),
    "youtube": (70, 420),
    "linkedin": (90, 480),
}
_STOCK_MARKERS = (
    "lo útil acá no es la lista de tools",
    "the useful part here is not the tool list",
    "son dos problemas. primero",
    "two problems. first",
    "un número que ordena",
    "esa es la vara",
    "that's the bar we use",
    "así lo corremos en",
    "that's how we run this at",
    "lista de tools",
)
_CONSULTANT_BAN = (
    "motor de respuestas",
    "answer engine",
    "mention rate",
    "branded search",
    "70/20/10",
    "sparktoro",
    "ahrefs",
    "un dueño, una métrica",
    "one owner, one metric",
    "en crecerank elegimos",
    "at crecerank we pick",
    "esa es la vara en",
    "that's the bar we use at",
    "así lo corremos en",
    "that's how we run this at",
    "lo bajamos",
    "we drop it at",
    "cortamos el test",
    "kill the test at",
)
_GEO_TOPIC_HINTS = (
    "geo",
    "seo",
    "aio",
    "ia",
    " ai ",
    "visibilidad",
    "visibility",
    "chatgpt",
    "gemini",
    "perplexity",
    "prompt",
    "citacion",
    "citation",
    "mencion",
    "mention",
    "herramienta",
    "tool",
    "medir",
    "measure",
    "test",
    "marca",
    "brand",
)
_QUOTED = re.compile(r"[«»“”\"'].*?[«»“”\"']")
_WORD = re.compile(r"[\wáéíóúüñÁÉÍÓÚÜÑ]{4,}", re.UNICODE)
_TITLE_SKIP_WORDS = frozenset(
    {
        "beginner",
        "beginners",
        "course",
        "full",
        "recommended",
        "llms",
        "video",
        "post",
        "how",
        "the",
        "and",
        "for",
        "with",
        "get",
        "this",
        "that",
        "your",
        "como",
        "para",
        "este",
        "esta",
        "curso",
        "guia",
    }
)
_EN_STOP = frozenset(
    {"the", "and", "for", "with", "how", "full", "course", "get", "recommended", "by", "as", "a", "an", "do", "to"}
)


def _short_title_label(title: str, main: str = "") -> str:
    s = tidy_ugc_caption(title) or tidy_ugc_caption(main)
    if not s:
        return ""
    if "|" in s:
        s = s.split("|", 1)[0].strip()
    s = re.sub(r"\([^)]{3,}\)", " ", s)
    s = re.sub(r"\[[^\]]{3,}\]", " ", s)
    s = re.sub(r"^(?:how to(?: do)?|how do i|guía(?: para| de)?|guide to)\s+", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -|:")
    if len(s) > 42:
        if "," in s:
            s = s.split(",", 1)[0].strip()
        if len(s) > 42:
            s = s[:39].rsplit(" ", 1)[0]
    return s if len(s) >= 6 else ""


def _is_english_heavy(text: str) -> bool:
    words = re.findall(r"[a-zA-Z']+", text or "")
    if len(words) < 3:
        return False
    return sum(1 for w in words if w.lower() in _EN_STOP) >= 2


def paraphrase_topic_for_comment(title: str, main: str = "", *, english: bool) -> str:
    """How a person refers to the post in a comment — never the raw YouTube caption."""
    blob = f"{tidy_ugc_caption(title)} {tidy_ugc_caption(main)}"
    low = blob.casefold()
    if english:
        return _short_title_label(title, main) or "this video"
    if "geo" in low and ("beginner" in low or "principiante" in low):
        return "GEO para principiantes"
    if "geo" in low and "seo" in low:
        return "GEO y SEO"
    if "geo" in low:
        return "GEO"
    if "llm" in low:
        return "visibilidad en LLMs"
    if "seo" in low and (" ai " in f" {low} " or "ia" in low):
        return "SEO con IA"
    if "seo" in low:
        return "SEO"
    if "prompt" in low:
        return "los prompts del video"
    label = _short_title_label(title, main)
    if label and not _is_english_heavy(label):
        return label
    return "este video"


def primary_concept(title: str, main: str = "") -> str:
    blob = f"{tidy_ugc_caption(title)} {tidy_ugc_caption(main)}"
    low = blob.casefold()
    if "geo" in low:
        return "GEO"
    if "llm" in low:
        return "LLMs"
    if "seo" in low:
        return "SEO"
    if "prompt" in low:
        return "prompts"
    return paraphrase_topic_for_comment(title, main, english=False)


def comment_cites_raw_title(text: str, title: str) -> bool:
    tidy = tidy_ugc_caption(title)
    if not tidy:
        return False
    low = (text or "").casefold()
    if "|" in tidy:
        head = tidy.split("|", 1)[0].strip().casefold()
        if len(head) >= 18 and head in low:
            return True
    words = tidy.casefold().split()
    for n in range(min(len(words), 9), 4, -1):
        chunk = " ".join(words[:n])
        if len(chunk) >= 22 and chunk in low:
            return True
    if len(tidy) >= 28 and tidy[:28].casefold() in low:
        return True
    return False


def human_topic_phrase(title: str, main: str = "", channel: str = "") -> str:
    for raw in (title, main):
        s = tidy_ugc_caption(raw)
        if not s or is_generic_channel_title(s, channel):
            continue
        if s.casefold() in _CHANNELS:
            continue
        if "|" in s or _is_english_heavy(s):
            label = _short_title_label(s, "")
            if label and len(label) >= 8:
                return label
        part = re.split(r"(?<=[\.!?…])\s+", s, maxsplit=1)[0]
        part = re.sub(r"^[¡¿\s]+", "", part).strip(" .!?¡¿-|")
        if "|" in part:
            part = part.split("|", 1)[0].strip()
        part = re.sub(r"\([^)]{3,}\)", " ", part).strip()
        if 8 <= len(part) <= 48:
            return part
    return ""


def _model() -> str:
    return (os.getenv("OPENAI_UGC_MENTION_MODEL") or _DEFAULT_MODEL).strip() or _DEFAULT_MODEL


def ugc_output_english(country_iso: str) -> bool:
    cc = (country_iso or "").strip().upper()[:2]
    if cc == "UK":
        cc = "GB"
    return cc in ANGLO_COUNTRIES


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


def post_invites_brand_mention(title: str, main: str) -> bool:
    blob = f" {tidy_ugc_caption(title)} {tidy_ugc_caption(main)} ".casefold()
    return any(h in blob for h in _GEO_TOPIC_HINTS)


def extract_content_anchors(title: str, main: str, existing: Optional[List[str]] = None) -> List[str]:
    """Concept keywords from the post — never the raw title caption."""
    blob = f"{tidy_ugc_caption(title)} {tidy_ugc_caption(main)}"
    for c in existing or []:
        blob += " " + str(c)[:200]
    anchors: List[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"\b\d+(?:[.,]\d+)?%?\b", blob):
        tok = m.group(0).strip()
        key = tok.casefold()
        if key not in seen:
            seen.add(key)
            anchors.append(tok)
    for concept in ("GEO", "SEO", "AIO", "LLMs", "LLM", "ChatGPT", "prompts", "prompt"):
        if concept.casefold() in blob.casefold() and concept.casefold() not in seen:
            seen.add(concept.casefold())
            anchors.append(concept)
    for word in _WORD.findall(blob):
        key = word.casefold()
        if key in _CHANNELS or key in seen or len(key) < 4:
            continue
        if key in _TITLE_SKIP_WORDS:
            continue
        if key in ("este", "esta", "video", "post", "como", "para", "que", "con", "los", "las", "the", "with", "from"):
            continue
        if _is_english_heavy(word) and len(word) < 6:
            continue
        seen.add(key)
        anchors.append(word)
    topic = paraphrase_topic_for_comment(title, main, english=False)
    if topic and topic not in ("este video",) and topic.casefold() not in seen:
        anchors.insert(0, topic)
    return anchors[:16]


def comment_fingerprint(text: str) -> str:
    key = re.sub(r"\s+", " ", (text or "").strip()).casefold()
    key = re.sub(r"[^\w\s]", "", key)
    return key[:160]


def comment_skeleton(text: str) -> str:
    t = _QUOTED.sub(" ", text or "")
    t = re.sub(r"\b(?:crecerank|youtube|reddit|linkedin|instagram)\b", " ", t, flags=re.I)
    t = re.sub(r"\d+(?:[.,]\d+)?%?", " ", t)
    return comment_fingerprint(t)


def brand_mentions(text: str, brand_name: str) -> int:
    name = (brand_name or "").strip()
    if not name or len(name) < 3:
        return 0
    return len(re.findall(re.escape(name), text, flags=re.I))


def comment_has_anchor(text: str, anchors: List[str]) -> bool:
    if not anchors:
        return len(re.sub(r"\s+", " ", text or "").strip()) >= 40
    low = text.casefold()
    for anchor in anchors:
        a = anchor.casefold().strip()
        if len(a) >= 4 and a in low:
            return True
        for word in a.split():
            if len(word) >= 5 and word in low:
                return True
    return False


def has_consultant_voice(text: str) -> bool:
    low = text.casefold()
    return any(p in low for p in _CONSULTANT_BAN)


def channel_limits(channel: str) -> Tuple[int, int]:
    return _CHANNEL_LIMITS.get((channel or "").casefold(), (70, 450))


def looks_mashed(text: str, title: str = "") -> bool:
    raw = str(text or "")
    if "«" in raw or "»" in raw:
        return True
    if re.search(r"\b(?:instagram|youtube|reddit|linkedin)\b\s+[A-ZÁÉÍÓÚ¿¡]", raw, re.I):
        return True
    low = raw.casefold()
    if "lista de tools" in low and ("te explico" in low or "en este video" in low or "son dos problemas" in low):
        return True
    if re.search(r"#[\wáéíóúüñ]{2,}", raw, re.I):
        return True
    raw_title = str(title or "").strip()
    if len(raw_title) >= 50 and raw_title.casefold() in low:
        return True
    if raw.count("?") >= 4 and "son dos problemas" in low:
        return True
    if comment_cites_raw_title(raw, title):
        return True
    return False


def comments_are_stock(comments: List[str]) -> bool:
    blob = " ".join(str(c or "") for c in comments).casefold()
    if not blob:
        return True
    return sum(1 for marker in _STOCK_MARKERS if marker in blob) >= 2


def comments_overlap(new: List[str], used: List[str], *, min_hits: int = 2) -> bool:
    used_sk = [comment_skeleton(c) for c in used if len(comment_skeleton(c)) >= 40]
    hits = 0
    for raw in new:
        sk = comment_skeleton(raw)
        if len(sk) < 40:
            continue
        if any(sk[:70] == prev[:70] or sk[:55] in prev or prev[:55] in sk for prev in used_sk):
            hits += 1
    return hits >= min_hits


def validate_comment_at_index(
    text: str,
    idx: int,
    *,
    brand_name: str,
    channel: str,
    anchors: List[str],
    title: str,
    allow_brand: bool,
) -> bool:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = t.replace("—", ", ").replace("–", ", ")
    lo, hi = channel_limits(channel)
    if not (lo <= len(t) <= hi):
        return False
    if looks_mashed(t, title) or has_consultant_voice(t):
        return False
    if comment_cites_raw_title(t, title):
        return False
    if not comment_has_anchor(t, anchors):
        return False
    mentions = brand_mentions(t, brand_name)
    if idx < 2:
        if mentions > 0:
            return False
        if idx == 1 and "?" not in t:
            return False
    else:
        if mentions > 1:
            return False
        if mentions == 1 and not allow_brand:
            return False
        if mentions == 0 and allow_brand:
            # Experiencia puede mencionar la marca; si el post pide GEO, preferimos que aparezca una vez.
            pass
    return True


def validate_comment_batch(
    comments: List[str],
    *,
    brand_name: str,
    channel: str,
    title: str,
    main: str,
    existing: Optional[List[str]] = None,
) -> bool:
    if len(comments) != 3:
        return False
    anchors = extract_content_anchors(title, main, existing)
    allow_brand = post_invites_brand_mention(title, main)
    for i, c in enumerate(comments):
        if not validate_comment_at_index(
            c,
            i,
            brand_name=brand_name,
            channel=channel,
            anchors=anchors,
            title=title,
            allow_brand=allow_brand,
        ):
            return False
    if comments_are_stock(comments):
        return False
    if any(looks_mashed(c, title) for c in comments):
        return False
    # Anti-spam: comentarios 1-2 no pueden ser puro framework aunque no digan la marca
    for c in comments[:2]:
        if brand_mentions(c, brand_name) == 0 and has_consultant_voice(c):
            return False
    # Marca solo en #3 cuando el post lo permite
    if not allow_brand:
        if any(brand_mentions(c, brand_name) > 0 for c in comments):
            return False
    else:
        if any(brand_mentions(c, brand_name) > 0 for c in comments[:2]):
            return False
    return True


def comments_look_robotic(
    comments: List[str],
    title: str = "",
    *,
    brand_name: str = "",
    channel: str = "",
    main: str = "",
    existing: Optional[List[str]] = None,
) -> bool:
    if comments_are_stock(comments):
        return True
    if any(looks_mashed(c, title) for c in comments):
        return True
    if brand_name and channel:
        return not validate_comment_batch(
            comments,
            brand_name=brand_name,
            channel=channel,
            title=title,
            main=main,
            existing=existing,
        )
    return False


def _pick(items: List[Any], seed: str) -> Any:
    if not items:
        return None
    return items[sum(ord(ch) for ch in seed) % len(items)]


def _anchor_bits(anchors: List[str], n: int = 2) -> List[str]:
    return [a for a in anchors if len(a) >= 4][:n]


def heuristic_ugc_copy(
    *,
    brand_name: str,
    channel: str,
    title: str,
    providers: List[str],
    english: bool,
    main: str = "",
    existing: Optional[List[str]] = None,
) -> Dict[str, Any]:
    name = (brand_name or "la marca").strip() or "la marca"
    topic = paraphrase_topic_for_comment(title, main, english=english)
    concept = primary_concept(title, main)
    anchors = extract_content_anchors(title, main, existing)
    who = ", ".join(providers) if providers else ("AI scan" if english else "el análisis de IA")
    allow_brand = post_invites_brand_mention(title, main)
    thread = (existing or [None])[0]
    thread_snip = ""
    if isinstance(thread, str) and len(thread.strip()) >= 20:
        thread_snip = re.sub(r"\s+", " ", thread.strip())[:90]

    if english:
        why = f"Cited by {who}. Worth a useful reply on {channel}."
        c0 = f"The {topic} angle matches what we keep seeing: execution beats adding another tool."
        if thread_snip:
            c0 = f"On that thread point about {concept}, {thread_snip.rstrip('.')} is what teams usually skip."
        c1 = f"For {concept}, did you measure with real prompts or only branded queries?"
        c2 = f"We ran something similar on {topic} and the baseline moved faster than expected."
        if allow_brand:
            c2 = f"We tried a similar cut on {topic} at {name}; happy to share what moved and what didn't."
        summary = f"{topic}: reply with one clear point."
    else:
        why = f"Lo citó {who}. Conviene un comentario útil en {channel}."
        c0 = f"El enfoque de {topic} coincide con lo que vemos: el cuello de botella suele ser ejecución, no sumar otra herramienta."
        if thread_snip:
            c0 = f"Sobre ese comentario de {concept}, {thread_snip.rstrip('.')} es el paso que muchos equipos saltan."
        c1 = f"¿En {topic} midieron con prompts reales o solo con búsquedas de marca?"
        c2 = f"Probamos algo parecido en {topic} y lo que más cambió fue el baseline, no el discurso."
        if allow_brand:
            c2 = f"En {name} hicimos una prueba parecida sobre {topic}; si sirve, cuento qué se movió y qué no."
        summary = f"{topic}: respondé con un solo punto claro."

    comments = [c0, c1, c2]
    if not validate_comment_batch(
        comments,
        brand_name=name,
        channel=channel,
        title=title,
        main=main,
        existing=existing,
    ):
        # último recurso: sin marca en ninguno
        comments = [c0, c1, c2.replace(name, "nosotros").replace("We tried", "We tried").replace(f" at {name}", "")]
        comments[2] = re.sub(rf"\b{re.escape(name)}\b", "nosotros", comments[2], flags=re.I)

    return refresh_stale_years(
        {
            "title": (tidy_ugc_caption(title) or title or channel)[:240],
            "why": why[:400],
            "summary": summary[:500],
            "comments": comments[:3],
            "model": None,
        }
    )


def _channel_tone(channel: str, english: bool) -> str:
    ch = (channel or "").casefold()
    if english:
        tones = {
            "instagram": "Casual, 2-3 short sentences, one question at the end in comment 2.",
            "reddit": "Direct and skeptical, zero corporate tone, no brand in comments 1-2.",
            "linkedin": "Professional but personal, experience over frameworks.",
            "youtube": "React to one specific point from the video, not a summary.",
        }
        return tones.get(ch, "Natural UGC voice.")
    tones = {
        "instagram": "Coloquial, 2-3 frases cortas, pregunta al final en el comentario 2.",
        "reddit": "Directo y escéptico, cero tono corporativo, sin marca en 1-2.",
        "linkedin": "Profesional pero personal, experiencia > framework.",
        "youtube": "Reacción a un punto concreto del video, no resumen.",
    }
    return tones.get(ch, "Voz UGC natural.")


def _chat_json(client: Any, system: str, user: str, *, temperature: float) -> Optional[Dict[str, Any]]:
    model = _model()
    kwargs: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        **openai_chat_sampling_kwargs(temperature, model=model),
    }
    try:
        kwargs["response_format"] = {"type": "json_object"}
        response = client.chat.completions.create(**kwargs)
    except TypeError:
        kwargs.pop("response_format", None)
        response = client.chat.completions.create(**kwargs)
    record_openai_chat_response(response)
    text = ""
    if response.choices:
        text = (response.choices[0].message.content or "").strip()
    parsed = json.loads(_strip_fence(text))
    return parsed if isinstance(parsed, dict) else None


def _normalize_comment(text: str) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t.replace("—", ", ").replace("–", ", ").strip()


def _clean_comment_list(
    raw: Any,
    *,
    title: str,
    main: str,
    brand_name: str,
    channel: str,
    existing: Optional[List[str]],
    used: List[str],
) -> List[str]:
    if not isinstance(raw, list):
        return []
    anchors = extract_content_anchors(title, main, existing)
    allow_brand = post_invites_brand_mention(title, main)
    out: List[str] = []
    for idx, item in enumerate(raw[:3]):
        text = _normalize_comment(item)
        if not validate_comment_at_index(
            text,
            idx,
            brand_name=brand_name,
            channel=channel,
            anchors=anchors,
            title=title,
            allow_brand=allow_brand,
        ):
            continue
        if comments_overlap([text], out + used, min_hits=1):
            continue
        out.append(text)
    return out if len(out) == 3 else []


def _humanize_comments(
    client: Any,
    comments: List[str],
    *,
    english: bool,
    brand_name: str,
    channel: str,
    topic: str,
    title: str,
    main: str,
    existing: Optional[List[str]],
    used: List[str],
) -> List[str]:
    if not comments or len(comments) != 3:
        return comments
    allow = post_invites_brand_mention(title, main)
    if english:
        prompt = (
            f"Rewrite for {channel}. Keep 3 distinct roles: [0] concrete point anchored to the post, "
            f"[1] one useful question (must include ?), [2] brief first-person experience. "
            f"Comments 1-2 must NOT name {brand_name}. "
            f"Comment 3 may name {brand_name} once only if the post is about GEO/SEO/AI visibility ({allow}). "
            f"Use existing thread replies when provided. Topic in passing: {topic or 'the post'}. "
            f"No « », hashtags, emojis, consultant jargon, or pasted title. JSON: {{comments:[...]}}."
        )
    else:
        prompt = (
            f"Reescribí para {channel}. 3 roles: [0] aporte concreto anclado al post, "
            f"[1] una pregunta útil (con ?), [2] experiencia breve en primera persona. "
            f"1-2 no pueden nombrar {brand_name}. "
            f"El 3 puede nombrar {brand_name} una sola vez solo si el post trata GEO/SEO/visibilidad IA ({allow}). "
            f"Usá comentarios existentes del hilo si hay. Tema: {topic or 'el post'}. "
            f"Sin « », hashtags, emojis, jerga consultora ni título pegado. JSON: {{comments:[...]}}."
        )
    payload = {
        "comments": comments,
        "anchors": extract_content_anchors(title, main, existing)[:12],
        "existing_comments": (existing or [])[:6],
        "already_used": used[:8],
    }
    try:
        parsed = _chat_json(
            client,
            "You humanize UGC comments. Return only valid UTF-8 JSON.",
            prompt + "\n" + json.dumps(payload, ensure_ascii=False),
            temperature=0.65,
        )
    except Exception:
        logger.debug("ugc humanize failed", exc_info=True)
        return comments
    if not parsed:
        return comments
    cleaned = _clean_comment_list(
        parsed.get("comments"),
        title=title,
        main=main,
        brand_name=brand_name,
        channel=channel,
        existing=existing,
        used=used,
    )
    return cleaned if cleaned else comments


def generate_ugc_copy(
    *,
    brand_name: str,
    country_iso: str,
    channel: str,
    url: str,
    title: str,
    main: str,
    comments: List[str],
    providers: List[str],
    relevance: float,
    avoid_comments: Optional[List[str]] = None,
) -> Dict[str, Any]:
    english = ugc_output_english(country_iso)
    topic = paraphrase_topic_for_comment(title, main, english=english)
    existing = comments[:10]
    used = [str(c) for c in (avoid_comments or []) if str(c).strip()]
    allow_brand = post_invites_brand_mention(title, main)
    lo, hi = channel_limits(channel)
    fallback = heuristic_ugc_copy(
        brand_name=brand_name,
        channel=channel,
        title=title,
        providers=providers,
        english=english,
        main=main,
        existing=existing,
    )
    try:
        client = _client()
    except Exception as e:
        logger.warning("ugc mentions: OpenAI unavailable: %s", e)
        return fallback

    country = get_country_name(country_iso)
    anchors = extract_content_anchors(title, main, existing)
    payload = {
        "channel": channel,
        "url": url,
        "title": tidy_ugc_caption(title) or title,
        "topic": topic,
        "topic_instruction": (
            f"Refer to the post as «{topic}» — never paste the raw title field verbatim."
            if english
            else f"Referí al post como «{topic}» — nunca pegues el campo title tal cual."
        ),
        "anchors": anchors[:12],
        "relevance": relevance,
        "cited_by": providers,
        "main_content": (main or "")[:3200],
        "existing_comments": existing,
        "already_used_comments": used[:8],
        "brand_mention_allowed_in_comment_3_only": allow_brand,
    }
    tone = _channel_tone(channel, english)
    if english:
        system = (
            "You write UGC comments people paste from their own account. JSON only: "
            "{title,why,summary,comments:[contribution,question,experience]}."
        )
        user = f"""Brand: {brand_name}
Country: {country}
Channel: {channel}
Tone: {tone}
Language: English.

Write exactly 3 comments with DISTINCT roles:
comments[0] CONTRIBUTION: one concrete point about THIS post (use anchors: {anchors[:8]}). No brand name.
comments[1] QUESTION: one useful question that invites a reply (must contain ?). Reference the post or an existing comment. No brand name.
comments[2] EXPERIENCE: brief first-person note tied to the post. Mention "{brand_name}" at most once, only if the post is about GEO/SEO/AI visibility ({allow_brand}); otherwise no brand.

Rules:
- Length per comment: {lo}-{hi} characters.
- Anchor each comment to something specific from MAIN CONTENT or EXISTING COMMENTS (a claim, number, tool, or phrase).
- If EXISTING COMMENTS exist, comment 1 or 2 should respond to one of them naturally.
- Never quote the full title. Use TOPIC for how you refer to the post. No « ». No hashtags/emojis. No pasted description.
- Banned: consultant frameworks, SparkToro/Ahrefs stats unless in the post, "one owner one metric", "answer engine", "mention rate".
- Do not reuse already_used_comments.

title: short headline, no hashtags.
why: one sentence, no caption paste.
JSON:
{json.dumps(payload, ensure_ascii=False)}"""
    else:
        system = (
            "Escribís comentarios UGC para pegar desde una cuenta personal. Solo JSON: "
            "{title,why,summary,comments:[aporte,pregunta,experiencia]}."
        )
        user = f"""Marca: {brand_name}
País: {country}
Canal: {channel}
Tono: {tone}
Idioma: español (why, summary y comments en español).

Escribí exactamente 3 comentarios con roles DISTINTOS:
comments[0] APORTE: un punto concreto sobre ESTE post (anclas: {anchors[:8]}). Sin nombrar la marca.
comments[1] PREGUNTA: una pregunta útil que invite respuesta (con ?). Referenciá el post o un comentario existente. Sin marca.
comments[2] EXPERIENCIA: nota breve en primera persona ligada al post. Mencioná "{brand_name}" como máximo una vez, solo si el post trata GEO/SEO/visibilidad en IA ({allow_brand}); si no, sin marca.

Reglas:
- Largo por comentario: {lo}-{hi} caracteres.
- Cada comentario anclado a algo del CONTENIDO PRINCIPAL o COMENTARIOS EXISTENTES.
- Si hay COMENTARIOS EXISTENTES, el 1 o 2 responde a uno de forma natural.
- Nunca cites el título completo. Usá TOPIC para referirte al post. Sin « ». Sin hashtags/emojis. Sin pegar la descripción.
- Prohibido: frameworks de consultor, SparkToro/Ahrefs salvo que estén en el post, "un dueño una métrica", "motor de respuestas", "mention rate".
- No reutilices already_used_comments.

title: titular corto, sin hashtags.
why: una frase, sin pegar el caption.
JSON:
{json.dumps(payload, ensure_ascii=False)}"""

    try:
        parsed = _chat_json(client, system, user, temperature=0.85)
        if not parsed:
            return fallback
        draft = _clean_comment_list(
            parsed.get("comments"),
            title=title,
            main=main,
            brand_name=brand_name,
            channel=channel,
            existing=existing,
            used=used,
        )
        if not draft:
            draft = list(fallback["comments"])
        draft = _humanize_comments(
            client,
            draft,
            english=english,
            brand_name=brand_name,
            channel=channel,
            topic=topic,
            title=title,
            main=main,
            existing=existing,
            used=used,
        )
        if not validate_comment_batch(
            draft,
            brand_name=brand_name,
            channel=channel,
            title=title,
            main=main,
            existing=existing,
        ) or comments_overlap(draft, used):
            draft = list(fallback["comments"])
        parsed_title = tidy_ugc_caption(str(parsed.get("title") or "").strip())
        if is_generic_channel_title(parsed_title, channel):
            parsed_title = ""
        out = {
            "title": (parsed_title or tidy_ugc_caption(title) or title or fallback["title"])[:240],
            "why": str(parsed.get("why") or fallback["why"])[:400],
            "summary": str(parsed.get("summary") or fallback["summary"])[:500],
            "comments": draft[:3],
            "model": _model(),
        }
        return refresh_stale_years(out)
    except Exception:
        logger.exception("ugc mentions OpenAI failed")
        return fallback
