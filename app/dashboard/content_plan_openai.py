"""
Títulos y copy del plan de contenidos (admin demo) vía OpenAI: alinear canal + intención + KWs Ahrefs.
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from app.dashboard.analytics import openai_chat_writing_kwargs
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.ai_logic import _client, get_country_name

logger = logging.getLogger(__name__)

_DEFAULT_CONTENT_PLAN_MODEL = "gpt-6-sol"


def prompts_suggest_english(prompt_texts: List[str]) -> bool:
    """Heurística: prompts redactados en inglés (sin depender de librerías de idioma)."""
    joined = " ".join((t or "").strip() for t in (prompt_texts or []) if t).strip()
    if len(joined) < 24:
        return False
    low = joined.lower()
    if any(
        x in low
        for x in (
            "¿",
            "¡",
            " dónde ",
            " cómo ",
            " cuál ",
            " cuáles ",
            " recomendá ",
            " recomendame ",
            " podés ",
            " mejores ",
            " para vos ",
            " busco ",
            " necesito ",
        )
    ):
        return False
    span_chars = sum(low.count(c) for c in "áéíóúñü")
    if span_chars >= 3 and span_chars >= len(joined) // 80:
        return False
    padded = f" {low} "
    en_hits = sum(
        1
        for w in (
            " the ",
            " how ",
            " what ",
            " which ",
            " best ",
            " top ",
            " where ",
            " should ",
            " your ",
            " for you ",
            " recommend ",
        )
        if w in padded
    )
    return en_hits >= 2


def content_plan_output_english(country_iso: str, prompt_texts: List[str]) -> bool:
    cc = (country_iso or "").strip().upper()[:2]
    if cc in ("US", "CA", "IE"):
        return True
    return prompts_suggest_english(prompt_texts)


def _strip_code_fence(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("```"):
        lines = s.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    return s


def _usage_from_response(response: Any) -> Dict[str, Any]:
    u = getattr(response, "usage", None)
    if not u:
        return {}
    out: Dict[str, Any] = {
        "prompt_tokens": getattr(u, "prompt_tokens", None),
        "completion_tokens": getattr(u, "completion_tokens", None),
        "total_tokens": getattr(u, "total_tokens", None),
    }
    pd = getattr(u, "prompt_tokens_details", None)
    if pd is not None:
        ct = getattr(pd, "cached_tokens", None)
        if ct is not None:
            out["cached_prompt_tokens"] = ct
    return {k: v for k, v in out.items() if v is not None}


def looks_like_lazy_title_template(text: str) -> bool:
    """Evita títulos formulaicos tipo plantilla (p. ej. fallback heurístico viejo)."""
    t = (text or "").strip().lower()
    if not t:
        return True
    if "enfoque práctico sobre" in t or "enfoque practico sobre" in t:
        return True
    if "enfoque práctico" in t and " sobre " in t:
        return True
    if "temas relacionados" in t or "consultas relacionadas" in t:
        return True
    if "propuesta de valor del sitio" in t:
        return True
    if "your site value proposition" in t:
        return True
    if "introduction to " in t and len(t) < 80:
        return True
    if "overview of " in t and len(t) < 80:
        return True
    if re.match(r"^how to [a-z ]{4,50}$", t) and len(t) < 45:
        return True
    if "esta intención de prompt" in t or "esta intencion de prompt" in t:
        return True
    if "this prompt intent" in t or "this prompt intention" in t:
        return True
    if "carrusel sobre esta" in t or "carousel about this" in t:
        return True
    if "contenido sugerido:" in t and ("intención" in t or "intencion" in t or "prompt" in t):
        return True
    if "los prompts de tu marca" in t or "your brand prompts" in t:
        return True
    return False


def _ensure_publication_title_leading_upper(title: str, channel: str) -> str:
    """Primera letra alfabética en mayúscula (YouTube, RRSS, blog)."""
    ch = str(channel or "")
    if ch not in ("youtube", "social_media", "owned_blog"):
        return title or ""
    t = (title or "").strip()
    if not t:
        return t
    for i, c in enumerate(t):
        if c.isalpha():
            return t[:i] + c.upper() + t[i + 1 :]
    return t


def _refine_youtube_social_titles_with_openai(
    ideas: List[Dict[str, str]],
    slots: List[Dict[str, Any]],
    *,
    official_name: str,
    domain: str,
    ahrefs_keywords: List[str],
    prompt_texts: List[str],
    english_output: bool,
    model: str,
) -> List[Dict[str, str]]:
    """
    Segunda llamada OpenAI: titulares más con gancho para YouTube y carruseles (RRSS).
    Se puede desactivar con OPENAI_CONTENT_PLAN_REFINE_TITLES=0.
    """
    if os.getenv("OPENAI_CONTENT_PLAN_REFINE_TITLES", "1").strip().lower() in ("0", "false", "no"):
        return ideas
    targets: List[Dict[str, Any]] = []
    for idx, s in enumerate(slots):
        ch = str(s.get("channel") or "")
        if ch not in ("youtube", "social_media") or idx >= len(ideas):
            continue
        targets.append(
            {
                "order": int(s["order"]),
                "channel": ch,
                "title": (ideas[idx].get("title") or "")[:120],
            }
        )
    if not targets:
        return ideas
    kw_sample = ", ".join(
        k.strip() for k in (ahrefs_keywords or [])[:14] if isinstance(k, str) and k.strip()
    )
    prompts_sample = "\n".join(
        f"- {(t or '').strip()[:220]}" for t in (prompt_texts or [])[:8] if (t or "").strip()
    ) or "(none)"
    payload = json.dumps(targets, ensure_ascii=False)
    if english_output:
        system = (
            "You are a senior YouTube and social growth editor. Reply with only valid UTF-8 JSON, "
            "no markdown and no text outside the JSON."
        )
        user = f"""Brand: {(official_name or domain or '').strip()} | domain (do not put in titles): {domain}
User prompts (each title must reflect one concrete prompt intent — never say "your brand prompts"):
{prompts_sample}
Organic keywords (context only): {kw_sample or "(none)"}

Refine ONLY the YouTube and social_media titles below. Return JSON exactly: {{"refinements":[{{"order":<int>,"title":"<string>"}},...]}}
One refinement object per input order; same orders as input.

Rules:
- First alphabetic character of each title must be uppercase.
- YouTube (max 95 chars): scroll-stopping, curiosity-first headlines (surprising angle, specificity, contrast like "vs", myth-busting, a sharp promise). Avoid bland SEO shells: no weak "Introduction to…", "Overview of…", or generic "How to…" unless the rest is highly specific.
- social_media (max 95 chars): punchy carousel / series hook; same capitalization rule.
- Natural English. No URLs, no bare hostname.

Current titles:
{payload}"""
    else:
        system = (
            "Sos editor senior de YouTube y redes. Respondés solo JSON UTF-8 válido, sin markdown ni texto fuera del JSON."
        )
        user = f"""Marca: {(official_name or domain or '').strip()} | dominio (no lo pongas en titulares): {domain}
Prompts del usuario (cada titular debe reflejar la intención de un prompt concreto — nunca «los prompts de tu marca»):
{prompts_sample}
Keywords orgánicas (solo contexto): {kw_sample or "(ninguna)"}

Refiná SOLO titulares YouTube y social_media. JSON exacto: {{"refinements":[{{"order":<int>,"title":"<string>"}},...]}}
Un objeto por cada order del input.

Reglas:
- Primera letra alfabética en MAYÚSCULA.
- YouTube (máx 95): titular con intriga (dato fuerte, contraste, "vs", promesa concreta). Evitá "Introducción a…", "Guía genérica sobre…", "Todo sobre…".
- social_media (máx 95): gancho de carrusel contundente; misma mayúscula inicial.
- Español natural. Sin URLs ni dominio pelado.

Titulares actuales:
{payload}"""
    try:
        refine_model = (model or _DEFAULT_CONTENT_PLAN_MODEL).strip()
        response = _client().chat.completions.create(
            model=refine_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            **openai_chat_writing_kwargs(refine_model, temperature=0.62),
        )
        record_openai_chat_response(response)
        raw = _strip_code_fence(response.choices[0].message.content or "")
        data = json.loads(raw)
    except Exception as e:
        logger.debug("refine youtube/social titles skipped: %s", e)
        return ideas
    arr = data.get("refinements") if isinstance(data, dict) else None
    if not isinstance(arr, list):
        return ideas
    by_order: Dict[int, str] = {}
    for it in arr:
        if not isinstance(it, dict):
            continue
        try:
            o = int(it.get("order"))
        except (TypeError, ValueError):
            continue
        nt = str(it.get("title") or "").strip()
        if 8 <= len(nt) <= 120 and not looks_like_user_question(nt) and not looks_like_lazy_title_template(nt):
            by_order[o] = nt[:200]
    if not by_order:
        return ideas
    out: List[Dict[str, str]] = [dict(row) for row in ideas]
    for idx, s in enumerate(slots):
        ch = str(s.get("channel") or "")
        if ch not in ("youtube", "social_media") or idx >= len(out):
            continue
        o = int(s["order"])
        nt = by_order.get(o)
        if nt:
            out[idx]["title"] = nt
    return out


def _strip_reddit_meta_disclaimers(text: str) -> str:
    """Quita frases meta sobre spam/autopromo/venta agresiva que suenan a plantilla."""
    raw = (text or "").strip()
    if not raw:
        return raw
    patterns = (
        r"(?i)\bwithout\s+hard\s+selling\.?\s*",
        r"(?i)\bno\s+hard\s+selling\.?\s*",
        r"(?i)\bwithout\s+self[\s-]?promo\w*\.?\s*",
        r"(?i)\bno\s+self[\s-]?promo\w*\.?\s*",
        r"(?i)\bforced\s+links?\.?\s*",
        r"(?i)\bforced\s+self[\s-]?promo\w*\.?\s*",
        r"(?i)\bavoid\s+spam\.?\s*",
        r"(?i)\bno\s+spam\.?\s*",
        r"(?i)\bsin\s+spam[^.]*\.?\s*",
        r"(?i)\bsin\s+autopromo[^.]*\.?\s*",
        r"(?i)\bsin\s+auto[\s-]?bombo[^.]*\.?\s*",
        r"(?i)\bsin\s+hacer\s+auto[\s-]?bombo[^.]*\.?\s*",
        r"(?i)\benlaces\s+forzados[^.]*\.?\s*",
        r"(?i)\bno\s+autopromo[^.]*\.?\s*",
    )
    out = raw
    for pat in patterns:
        out = re.sub(pat, " ", out)
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    return out.strip(" \t,.;:").strip()


def sanitize_reddit_suggested_comment(
    text: str,
    *,
    domain: str,
    commercial_name: str,
) -> str:
    """
    Reemplaza dominio / URL del sitio por el nombre comercial (ej. rankerstudio.com → Ranker Studio).
    No intenta corregir otros sitios; solo el dominio de la marca.
    """
    raw = (text or "").strip()
    if not raw:
        return ""
    dom = (domain or "").strip().lower()
    dom = re.sub(r"^www\.", "", dom)
    if not dom:
        return raw
    esc = re.escape(dom)
    repl = (commercial_name or "").strip()
    if not repl:
        repl = dom.split(".")[0].replace("-", " ").replace("_", " ").strip().title() or "tu marca"
    out = raw
    _r = lambda m, text=repl: text
    # URLs con subdominio (https://app.marca.com/…)
    out = re.sub(rf"https?://[\w.-]+\.{esc}(?:/[^\s]*)?", _r, out, flags=re.I)
    out = re.sub(rf"https?://www\.{esc}(?:/[^\s]*)?", _r, out, flags=re.I)
    out = re.sub(rf"https?://{esc}(?:/[^\s]*)?", _r, out, flags=re.I)
    out = re.sub(rf"www\.{esc}(?:/[^\s]*)?", _r, out, flags=re.I)
    # Dominio pelado (rankerstudio.com) sin comer TLDs vecinos: límite no alfanumérico antes/después
    out = re.sub(rf"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])", _r, out, flags=re.I)
    out = re.sub(r"[ \t]{2,}", " ", out).strip()
    return _strip_reddit_meta_disclaimers(out)


def looks_like_forbidden_suggested_comment(text: str, *, domain: str = "") -> bool:
    """Evita comentarios robóticos; no usar URL ni dominio: solo nombre de marca en el copy."""
    tl = (text or "").lower()
    raw = text or ""
    meta_bad = (
        "without hard selling",
        "no hard selling",
        "without self-promo",
        "without self promo",
        "no self-promo",
        "no self promo",
        "forced links",
        "forced self-promo",
        "avoid spam",
        "no spam",
        "sin spam",
        "sin autopromo",
        "auto bombo",
        "autobombo",
        "sin hacer auto",
        "enlaces forzados",
        "hard selling",
        "self-promo",
        "self promo",
        "not spamming",
        "don't spam",
        "do not spam",
        "sin autopromoción",
        "sin venta agresiva",
        "sin vender de forma agresiva",
        "no aggressive selling",
        "not selling aggressively",
    )
    if any(b in tl for b in meta_bad):
        return True
    if "temas relacionados" in tl or "consultas relacionadas" in tl:
        return True
    if re.search(r"«[^»]*\.(com|ar|net|io|org|app)[^»]*»", raw, re.I):
        return True
    if re.search(r"https?://", raw, re.I):
        return True
    if re.search(r"\bwww\.", raw, re.I):
        return True
    dom = (domain or "").strip().lower()
    dom = re.sub(r"^www\.", "", dom)
    if dom:
        esc = re.escape(dom)
        if re.search(rf"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])", raw, re.I):
            return True
    return False


def _reddit_suggested_comments_too_similar(
    rows: List[Dict[str, str]],
    slots: List[Dict[str, Any]],
    *,
    strict: bool,
) -> bool:
    """Los 3 comentarios Reddit no pueden ser el mismo texto ni casi copia."""
    if not strict:
        return False
    texts: List[str] = []
    for idx, spec in enumerate(slots):
        if str(spec.get("channel") or "") != "reddit":
            continue
        if idx >= len(rows):
            continue
        t = re.sub(r"\s+", " ", (rows[idx].get("suggested_comment") or "").strip().lower())
        if len(t) >= 32:
            texts.append(t)
    if len(texts) < 2:
        return False
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if texts[i] == texts[j]:
                return True
            if len(texts[i]) >= 72 and len(texts[j]) >= 72:
                if difflib.SequenceMatcher(a=texts[i], b=texts[j]).quick_ratio() >= 0.87:
                    return True
    return False


def looks_like_user_question(text: str) -> bool:
    """Heurística para evitar títulos tipo prompt en fallback."""
    t = (text or "").strip().lower()
    if not t:
        return False
    if "?" in t or "¿" in t:
        return True
    if re.search(
        r"\b(recomend|recomendá|recomiend|podés|puedes|busco|necesito|dónde|donde|cuál|cual|me podés|me puedes)\b",
        t,
    ):
        return True
    return False


def _build_content_plan_messages(
    *,
    slots: List[Dict[str, Any]],
    official_name: str,
    domain: str,
    country_iso: str,
    brand_variations: List[str],
    prompt_texts: List[str],
    ahrefs_keywords: List[str],
    on_page_excerpt: str,
    reddit_slot_context: str,
    english_output: bool = False,
) -> tuple[str, str]:
    country = get_country_name((country_iso or "AR").upper()[:2])
    name = (official_name or domain or "la marca").strip()
    vars_joined = ", ".join((v or "").strip() for v in (brand_variations or [])[:12] if (v or "").strip()) or "(sin variaciones cargadas)"
    prompts_block = "\n".join(f"- {(t or '').strip()[:400]}" for t in (prompt_texts or [])[:12]) or "- (sin prompts: inferí nicho desde dominio y keywords)"
    kws = [k.strip() for k in (ahrefs_keywords or []) if isinstance(k, str) and k.strip()][:35]
    kw_block = ", ".join(kws) if kws else "(sin keywords: usá el extracto on-page y los prompts; NUNCA inventes un titular genérico «temas relacionados al dominio».)"

    on_page_block = (on_page_excerpt or "").strip()
    if len(on_page_block) > 4500:
        on_page_block = on_page_block[:4500] + "…"

    slots_json = json.dumps(
        [{"order": s["order"], "channel": s["channel"], "format": s["format"]} for s in slots],
        ensure_ascii=False,
    )
    total_slots = len(slots)
    reddit_slots = [s for s in slots if str(s.get("channel") or "") == "reddit"]
    reddit_count = len(reddit_slots)

    if english_output:
        system = (
            "You are a GEO + SEO content strategist for the US and English-speaking markets. "
            "Reply with only valid UTF-8 JSON, no markdown and no text outside the JSON. "
            f"For the {reddit_count} reddit slots, produce clearly different suggested_comment texts tied to their respective thread blocks."
        )
    else:
        system = (
            "Sos estratega de contenido GEO + SEO para Latinoamérica. Respondés solo un JSON válido UTF-8, "
            "sin markdown ni texto fuera del JSON. "
            f"En los {reddit_count} slots reddit, generá comentarios distintos, cada uno atado solo a su bloque de hilo."
        )

    if english_output:
        user = f"""Brand context:
- Commercial name or site: {name}
- Domain: {domain}
- Primary country: {country}
- Brand variations (for indirect mentions; never forced): {vars_joined}

Prompts the user runs for AI visibility (INTENT signals; do NOT copy them as titles or literal questions):
{prompts_block}

Organic / business keywords (Ahrefs and/or site seeds; "title" must be the final publishable headline, not a placeholder):
{kw_block}

Excerpt from the real homepage content (DataForSEO on_page content_parsing; understand what the site sells/does and reflect it in headlines and comments):
{on_page_block}

Reddit threads (each block is tied to ONE slot order — use ONLY that block for that order's suggested_comment):
{reddit_slot_context}

Fixed slots (order and channel MUST NOT change). For each slot: title, subtitle, objective, and always suggested_comment (string).

YouTube, social (social_media) and blog (owned_blog):
- "title" is the FINAL HEADLINE you would publish (real video hook, carousel series name, or blog headline). No filler: NEVER use phrases like "practical focus on…", "guide to…", "everything about…", "introduction to…" as a substitute for a real headline.
- First alphabetic character of "title" must be UPPERCASE for YouTube, social_media, and owned_blog.
- YouTube titles: write like a strong creator thumbnail headline — curiosity, specificity, tension or surprise (stats, "vs", myth vs reality, a sharp promise). Avoid bland generic hooks.
- social_media titles: same capitalization; punchy carousel / series name that could work as slide 1.
- Base the headline on: on-page excerpt + user prompts + keywords from the list. Sound editorial / professional SEO, not a generic meta description.
- For YouTube and social_media: map each slot order to one concrete prompt from the list above (e.g. order 1 → first prompt); the headline must address THAT prompt's intent — never meta placeholders like "your brand prompts".
- "subtitle": 1–2 sentences connecting search intent to the headline (do not repeat the title word for word).
- "suggested_comment": empty string "".

reddit (channel reddit in that slot; there are EXACTLY {reddit_count} reddit rows with different "order" values):
- Each row above is labeled "Idea order N (reddit)" — that N is the slot order. For that slot ONLY, use ONLY the thread block with the same N. The threads are different: write different comments (different angle, structure, examples; do NOT reuse the same sentences or templates).
- When THREAD CONTENT is present for that block, read it: OP + comments excerpt. "title": short action line for that thread. "subtitle": one line (no URL; backend adds URL).
- "suggested_comment": 2–6 sentences, natural voice. Answer what the OP actually asked or add a concrete point to the thread's debate — quote or paraphrase specifics from SERP title, snippet, and THREAD CONTENT so it could not apply to a random thread. One clear point of view (framework, tradeoff, checklist, example).
- Subtle brand: at most ONE reddit comment may mention the commercial name "{name}" once, in passing, only if it fits the thread (experience, tool, or context). The rest must be valuable with zero brand name. Never sound like an ad.
- Each suggested_comment MUST reuse or clearly echo specific words or facts from THAT slot's SERP title, snippet, or THREAD CONTENT (not generic business advice that could apply to unrelated threads). If you cannot do that, write a shorter reply that still references the OP's wording.
- NEVER write the bare hostname (e.g. "{domain}") or any URL. No "https://", no "www.". FORBIDDEN meta-disclaimers in the comment body: do not mention spam, self-promo, "hard selling", "forced links", "I'm not selling", "sin autopromo", "sin spam", or similar (readers notice that instantly). FORBIDDEN: "related topics…", angle quotes «» inventing keywords. No markdown.

gmb:
- Concrete local post. suggested_comment: "".

linkedin:
- Native LinkedIn article headline + angle. suggested_comment: "".

Strict rules:
1) Do not copy user prompts verbatim as the title.
2) Natural English for {country}. Max 95 characters per title. Subtitle up to 280 characters. Objective up to 420 characters. suggested_comment up to 900 characters (reddit only with content).
3) Mention the commercial brand in at most 2 of the {total_slots} pieces.

Slots:
{slots_json}

Respond exactly with this JSON ({total_slots} objects; each with order, title, subtitle, objective, suggested_comment):
{{"ideas":[{{"order":1,"title":"...","subtitle":"...","objective":"...","suggested_comment":""}},...]}}"""
        return system, user

    user = f"""Contexto de marca:
- Nombre comercial o sitio: {name}
- Dominio: {domain}
- País principal: {country}
- Variaciones de marca (para menciones indirectas y raras, nunca forzadas): {vars_joined}

Prompts que el usuario usa en análisis de visibilidad en IA (son SEÑALES de intención y temas; NO los copies como títulos ni como preguntas literales):
{prompts_block}

Keywords orgánicas / de negocio (Ahrefs y/o semillas del sitio; el "title" debe ser el titular final publicable, no un placeholder):
{kw_block}

Extracto del contenido real de la página principal (DataForSEO on_page content_parsing; entendé qué vende/hace el sitio y reflejalo en titulares y comentarios):
{on_page_block}

Hilos Reddit (cada bloque corresponde a UN solo order de slot; usá SOLO ese bloque para el suggested_comment de ese mismo order):
{reddit_slot_context}

Slots fijos (el orden y el canal NO se cambian). Para cada slot: title, subtitle, objective, y siempre el campo suggested_comment (string).

YouTube, RRSS (social_media) y blog (owned_blog):
- El campo "title" es el TITULAR FINAL que publicarías (gancho real de video, nombre de serie de carrusel, o titular de blog). Sin rellenos: NUNCA uses frases tipo «enfoque práctico sobre…», «guía sobre…», «todo sobre…», «introducción a…» como sustituto del titular.
- La primera letra alfabética del "title" debe ir en MAYÚSCULA en YouTube, social_media y owned_blog.
- YouTube: titular con intriga (dato contundente, contraste, "vs", promesa concreta); evitá ganchos genéricos vacíos.
- RRSS: mismo criterio de mayúscula inicial; nombre de carrusel / serie que pueda ser la primera slide.
- Basá el titular en: extracto on-page + prompts del usuario + keywords de la lista (Ahrefs/semillas). Soná a editorial / SEO profesional, no a metadescripción genérica.
- Para YouTube y social_media: asigná cada order del slot a un prompt concreto de la lista (p. ej. order 1 → primer prompt); el titular debe resolver ESA intención — nunca placeholders meta como «los prompts de tu marca».
- "subtitle": 1-2 frases que conecten intención de búsqueda con el titular (sin repetir el título palabra por palabra).
- "suggested_comment": cadena vacía "".

reddit (channel reddit; hay EXACTAMENTE {reddit_count} filas reddit con distintos "order"):
- Cada bloque arriba dice "Idea order N (reddit)" — ese N es el order del slot. Para ese slot usá SOLO el hilo de ese bloque. Los hilos son distintos: los suggested_comment tienen que ser distintos (distinto ángulo, estructura y ejemplos; NO reutilizar plantilla).
- Si hay CONTENIDO DEL HILO en ese bloque, leé el post del OP y el recorte. "title": acción corta en ese hilo. "subtitle": una línea (sin URL; la agrega el backend).
- "suggested_comment": 2-6 frases, tono humano. Respondé lo que el OP preguntó o aportá un punto concreto al debate — referenciá el título SERP, el snippet y el CONTENIDO DEL HILO para que no sirva para cualquier thread. Un solo punto de vista claro (marco, trade-off, checklist, ejemplo).
- Marca disimulada: como máximo UN comentario reddit puede mencionar una sola vez el nombre comercial "{name}", solo si encaja (experiencia, herramienta, contexto). El resto: valor puro, sin nombre de marca. Nada que suene a aviso publicitario.
- Cada suggested_comment DEBE retomar palabras o datos concretos del título SERP, del snippet o del CONTENIDO DEL HILO de ESE order (no consejos genéricos de negocio que sirvan para otro tema). Si no podés, escribí una respuesta más corta pero igual atada al lenguaje del OP.
- NUNCA dominio pelado (ej. "{domain}") ni URL. Sin "https://", sin "www.". PROHIBIDO en el cuerpo del comentario: hablar de spam, autopromo, "venta agresiva", "enlaces forzados", "no es autopromo", "sin hacer autobombo", ni frases meta parecidas. PROHIBIDO: "temas relacionados…", "consultas relacionadas…", comillas angulares «» inventando keywords. Sin markdown.

gmb:
- Post local concreto. suggested_comment: "".

linkedin:
- Titular y ángulo de artículo nativo en LinkedIn. suggested_comment: "".

Reglas estrictas:
1) No copies literalmente los prompts del usuario como título.
2) Español natural para {country}. Máximo 95 caracteres por título. Subtítulo hasta 280 caracteres. Objetivo hasta 420 caracteres. suggested_comment máximo 900 caracteres (solo reddit con contenido).
3) Mencioná la marca comercial como máximo en 2 de las {total_slots} piezas.

Slots:
{slots_json}

Respondé exactamente este JSON ({total_slots} objetos; cada uno con order, title, subtitle, objective, suggested_comment):
{{"ideas":[{{"order":1,"title":"...","subtitle":"...","objective":"...","suggested_comment":""}},...]}}"""
    return system, user


def _parse_ideas_payload(
    data: Any,
    slots: List[Dict[str, Any]],
    *,
    strict_titles: bool,
    domain: str = "",
    commercial_name: str = "",
) -> Optional[List[Dict[str, str]]]:
    arr = data.get("ideas") if isinstance(data, dict) else None
    if not isinstance(arr, list):
        return None
    by_order: Dict[int, dict] = {}
    for item in arr:
        if not isinstance(item, dict):
            continue
        try:
            o = int(item.get("order"))
        except (TypeError, ValueError):
            continue
        by_order[o] = item
    want_orders = {int(s["order"]) for s in slots}
    if not want_orders.issubset(by_order.keys()):
        return None
    out: List[Dict[str, str]] = []
    for s in slots:
        o = int(s["order"])
        item = by_order.get(o) or {}
        title = str(item.get("title") or "").strip()
        subtitle = str(item.get("subtitle") or "").strip()
        objective = str(item.get("objective") or "").strip()
        ch = str(s.get("channel") or "")
        raw_sc = item.get("suggested_comment")
        sc = str(raw_sc).strip() if raw_sc is not None else ""
        if len(title) < 8:
            return None
        if strict_titles and looks_like_user_question(title):
            return None
        if strict_titles and ch in ("youtube", "social_media", "owned_blog") and looks_like_lazy_title_template(title):
            return None
        if ch == "reddit":
            sc = sanitize_reddit_suggested_comment(sc, domain=domain, commercial_name=commercial_name)
            if len(sc) < 40:
                return None
            if strict_titles and looks_like_forbidden_suggested_comment(sc, domain=domain):
                return None
        else:
            sc = ""
        row: Dict[str, str] = {
            "title": title[:200],
            "subtitle": subtitle[:320],
            "objective": objective[:500] if objective else "",
        }
        if ch == "reddit":
            row["suggested_comment"] = sc[:1200]
        out.append(row)
    if _reddit_suggested_comments_too_similar(out, slots, strict=strict_titles):
        return None
    return out


def generate_plan_creative_copy_debug(
    *,
    slots: List[Dict[str, Any]],
    official_name: str,
    domain: str,
    country_iso: str,
    brand_variations: List[str],
    prompt_texts: List[str],
    ahrefs_keywords: List[str],
    model: str,
    strict_titles: bool = True,
    on_page_excerpt: str = "",
    reddit_slot_context: str = "",
    english_output: bool = False,
) -> Dict[str, Any]:
    """
    Una llamada con metadatos (uso en Testing / comparación de modelos).
    """
    if not slots:
        return {"ok": False, "error": "sin slots", "ideas": None, "usage": {}, "raw_preview": None}
    try:
        _client()
    except ValueError as e:
        return {"ok": False, "error": str(e), "ideas": None, "usage": {}, "raw_preview": None}

    system, user = _build_content_plan_messages(
        slots=slots,
        official_name=official_name,
        domain=domain,
        country_iso=country_iso,
        brand_variations=brand_variations,
        prompt_texts=prompt_texts,
        ahrefs_keywords=ahrefs_keywords,
        on_page_excerpt=(on_page_excerpt or "").strip(),
        reddit_slot_context=(reddit_slot_context or "").strip()
        or (
            "(no SERP threads yet: generate a useful comment aligned to on-page excerpt and prompts.)"
            if english_output
            else "(sin hilos SERP aún: generá comentario útil alineado al extracto on-page y prompts.)"
        ),
        english_output=english_output,
    )
    try:
        plan_model = (model or _DEFAULT_CONTENT_PLAN_MODEL).strip()
        response = _client().chat.completions.create(
            model=plan_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            **openai_chat_writing_kwargs(plan_model, temperature=0.45),
        )
        record_openai_chat_response(response)
        raw = _strip_code_fence(response.choices[0].message.content or "")
        usage = _usage_from_response(response)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            return {
                "ok": False,
                "error": f"JSON inválido: {e}",
                "ideas": None,
                "usage": usage,
                "raw_preview": raw[:3500],
            }
        ideas = _parse_ideas_payload(
            data,
            slots,
            strict_titles=strict_titles,
            domain=domain,
            commercial_name=official_name,
        )
        if not ideas:
            return {
                "ok": False,
                "error": "parseo o validación de títulos falló",
                "ideas": None,
                "usage": usage,
                "raw_preview": raw[:3500],
            }
        ideas = _refine_youtube_social_titles_with_openai(
            ideas,
            slots,
            official_name=official_name,
            domain=domain,
            ahrefs_keywords=ahrefs_keywords,
            prompt_texts=prompt_texts,
            english_output=english_output,
            model=(model or _DEFAULT_CONTENT_PLAN_MODEL).strip(),
        )
        for idx, s in enumerate(slots):
            if idx >= len(ideas):
                break
            ch = str(s.get("channel") or "")
            t0 = ideas[idx].get("title") or ""
            ideas[idx]["title"] = _ensure_publication_title_leading_upper(t0, ch)
        return {"ok": True, "error": None, "ideas": ideas, "usage": usage, "raw_preview": raw[:1500]}
    except Exception as e:
        logger.warning("content_plan_openai model=%s: %s", model, e)
        return {"ok": False, "error": str(e)[:500], "ideas": None, "usage": {}, "raw_preview": None}


def generate_plan_creative_copy(
    *,
    slots: List[Dict[str, Any]],
    official_name: str,
    domain: str,
    country_iso: str,
    brand_variations: List[str],
    prompt_texts: List[str],
    ahrefs_keywords: List[str],
    model: Optional[str] = None,
    strict_titles: bool = True,
    on_page_excerpt: str = "",
    reddit_slot_context: str = "",
    english_output: bool = False,
) -> Optional[List[Dict[str, str]]]:
    """
    Producción: lista de filas creative o None.
    Modelo: OPENAI_CONTENT_PLAN_MODEL o gpt-6-sol por defecto.
    """
    m = (model or os.getenv("OPENAI_CONTENT_PLAN_MODEL", "") or "").strip() or _DEFAULT_CONTENT_PLAN_MODEL
    meta = generate_plan_creative_copy_debug(
        slots=slots,
        official_name=official_name,
        domain=domain,
        country_iso=country_iso,
        brand_variations=brand_variations,
        prompt_texts=prompt_texts,
        ahrefs_keywords=ahrefs_keywords,
        model=m,
        strict_titles=strict_titles,
        on_page_excerpt=on_page_excerpt,
        reddit_slot_context=reddit_slot_context,
        english_output=english_output,
    )
    return meta["ideas"] if meta.get("ok") else None
