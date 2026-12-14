"""Generate a full SEO/GEO blog post and Canva-template carousel for one keyword."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import date
from typing import Any, Dict, List, Optional

from app.dashboard.content_gap_extract import content_gap_output_english
from app.dashboard.content_studio_analyze import DEFAULT_TARGET_WORDS
from app.dashboard.content_studio_article import (
    article_word_count,
    assemble_article_html,
    ensure_person_author,
    ensure_useful_tldr,
    fit_article_to_target,
    tldr_text,
    word_count_bounds,
)
from app.dashboard.content_studio_carousel import (
    CANVA_TEMPLATE_ID,
    brand_handle,
    render_carousel_assets,
    short_bullet,
    short_heading,
)
from app.dashboard.content_studio_colors import extract_brand_palette
from app.dashboard.content_studio_media import resolve_youtube
from app.dashboard.content_studio_humanizer import humanize_article_fields, humanize_text
from app.dashboard.content_studio_qa import html_has_leaks, polish_article, sanitize_published_html
from app.dashboard.scan_api_costs import record_openai_chat_response
from app.setup.ai_logic import _client, get_country_name

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "gpt-6-sol"


def _prompt_answer_fallback(
    prompts: List[str],
    keyword: str,
    brand: str,
    country: str,
    english: bool,
) -> Dict[str, str]:
    prompt = next((p for p in prompts if str(p).strip()), "")
    if not prompt:
        return {}
    if english:
        return {
            "prompt": prompt,
            "answer": (
                f"For someone in {country} looking up {keyword}, start with the constraint that changes the job "
                f"(scope, timing or budget), then one proof you can show, then the next step with {brand}."
            ),
            "bullets": [
                f"Say what is in and out of scope for {keyword} in {country}.",
                "Put one checkable number or deadline next to the claim.",
                f"{brand} should own the follow-up when the case is not standard.",
            ],
        }
    return {
        "prompt": prompt,
        "answer": (
            f"Si alguien en {country} busca {keyword}, primero va la traba que cambia el trabajo "
            f"(alcance, plazo o presupuesto), despues una prueba que se pueda mostrar y el siguiente paso con {brand}."
        ),
        "bullets": [
            f"Que entra y que no entra en un trabajo de {keyword} en {country}.",
            "Un numero o un plazo que se pueda chequear, al lado de la afirmacion.",
            f"{brand} tiene que hacerse cargo del seguimiento cuando el caso no es estandar.",
        ],
    }


def _model() -> str:
    return (os.getenv("OPENAI_CONTENT_STUDIO_MODEL") or _DEFAULT_MODEL).strip() or _DEFAULT_MODEL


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


def fallback_article(
    *,
    keyword: str,
    brand_name: str,
    english: bool,
    content_type: str,
    target_words: int,
    serp_titles: List[str],
    country: str,
    brand_prompts: Optional[List[str]] = None,
    site_authors: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    kw = (keyword or "").strip() or ("topic" if english else "tema")
    brand = brand_name or ("the team" if english else "el equipo")
    titles = [t for t in serp_titles if t][:5]
    author = ensure_person_author(
        {},
        keyword=kw,
        brand=brand,
        country=country,
        english=english,
        site_authors=site_authors,
        allow_example_links=not bool(site_authors),
    )
    if english:
        tldr = (
            f"Someone searching {kw} in {country} needs a clear pick: what is in scope, what it costs to get wrong, "
            f"and who follows up. {brand} answers that with the checks used on real jobs, not a slogan."
        )
        sections = [
            {
                "h2": f"What to check before you hire for {kw}",
                "lead": f"The decision usually turns on __scope__, timing and who shows up if something fails.",
                "paragraphs": [
                    f"People comparing {kw} in {country} want to know what is included, how long it takes and who owns the mess if the cheap option breaks. "
                    + (f"Common starting points in this market: {'; '.join(titles)}." if titles else ""),
                    f"{brand} treats {kw} as a job with a written scope: surfaces or items, materials, and a date the work should be finished.",
                ],
                "bullets": [
                    "Ask for a written quote that splits materials, labor and cleanup.",
                    "Confirm who does the work on site, not only who sold the job.",
                    "Agree what happens if the result is not what was promised.",
                ],
                "quote": {
                    "text": "If the quote cannot name the materials, it is not a quote.",
                    "cite": f"{brand} in {country}",
                },
                "stats": [
                    {
                        "value": "2+",
                        "label": f"written quotes is the minimum before locking a {kw} job.",
                        "source": "Practical buying check",
                        "url": "",
                    }
                ],
                "h3s": [{"h3": "Who this is for", "paragraphs": [f"Anyone already comparing options for {kw} and anyone who only needs a first filter before calling."]}],
            },
            {
                "h2": "How to choose without getting a surprise",
                "lead": "Use three checks: __fit__, __proof__, and the __cost of being wrong__.",
                "paragraphs": [
                    f"On {brand} jobs the same questions come up: what breaks, what is overkill, and what can wait until next month.",
                    f"Fit means the option works in {country} with this budget. Proof is a number, a deadline or a finished job you can see.",
                ],
                "bullets": [
                    "Fit: city, rules and budget for this specific job.",
                    "Proof: a number or a finished case you can check.",
                    "Cost of being wrong: what you redo if the cheap option fails in month two.",
                ],
                "quote": {
                    "text": "A cheap first visit that leaves a second visit unpaid is not cheap.",
                    "cite": f"{brand} in {country}",
                },
                "stats": [
                    {
                        "value": str(max(1, len(titles))),
                        "label": f"local references people already use when they search {kw}.",
                        "source": "Public listings in this market",
                        "url": "",
                    }
                ],
                "h3s": [{"h3": "A short checklist", "paragraphs": ["Scope, local constraint, one proof from a real job, and who answers the phone after the work."]}],
            },
            {
                "h2": f"Next step with {brand}",
                "lead": f"Ask {brand} for a scoped visit and a written quote for {kw}.",
                "paragraphs": [
                    "Bring photos, measurements and the date you need the work done. That is enough to get a first number.",
                    "Keep every number next to what it includes. If it is not written, it is not part of the job.",
                ],
                "bullets": [
                    "Send the scope in writing before you pay a deposit.",
                    "Keep the quote next to the photos of the site.",
                    f"Call {brand} if the case is not standard.",
                ],
                "quote": {
                    "text": "The follow-up matters more than the slogan on the van.",
                    "cite": f"{brand} in {country}",
                },
            },
        ]
        faqs = [
            {"q": f"How long should a page on {kw} be?", "a": f"Aim near {target_words} words, in line with the current top results."},
            {"q": f"Does {brand} need to mention every competitor?", "a": "Only the ones a buyer would actually compare. Name them and say why they drop out."},
        ]
        slides = [
            {"n": 1, "heading": kw[:48], "copy": "What the search actually wants"},
            {"n": 2, "heading": "The gap", "copy": "Ranked pages repeat the same outline"},
            {"n": 3, "heading": "Filter 1", "copy": "Fit for this market"},
            {"n": 4, "heading": "Filter 2", "copy": "Proof you can show"},
            {"n": 5, "heading": "Filter 3", "copy": "Cost of a bad pick"},
            {"n": 6, "heading": "Next step", "copy": f"Ask {brand} for the short version"},
        ]
    else:
        tldr = (
            f"Quien busca {kw} en {country} necesita decidir: que entra en el trabajo, cuanto cuesta equivocarse "
            f"y quien responde despues. {brand} lo cuenta con los chequeos de un trabajo real, no con un eslogan."
        )
        sections = [
            {
                "h2": f"Que revisar antes de contratar {kw}",
                "lead": "La decision suele girar en el __alcance__, el plazo y quien aparece si algo falla.",
                "paragraphs": [
                    f"Quien compara {kw} en {country} quiere saber que esta incluido, cuanto tarda y quien se hace cargo si la opcion barata se rompe. "
                    + (f"Referencias habituales en este mercado: {'; '.join(titles)}." if titles else ""),
                    f"En {brand} un trabajo de {kw} empieza con alcance escrito: superficies o items, materiales y una fecha de entrega.",
                ],
                "bullets": [
                    "Pedí un presupuesto escrito que separe materiales, mano de obra y limpieza.",
                    "Confirma quien trabaja en el lugar, no solo quien vendio el trabajo.",
                    "Acorda que pasa si el resultado no es el que se prometio.",
                ],
                "quote": {
                    "text": "Si el presupuesto no nombra los materiales, no es un presupuesto.",
                    "cite": f"{brand} en {country}",
                },
                "stats": [
                    {
                        "value": "2+",
                        "label": f"presupuestos escritos es el minimo antes de cerrar un trabajo de {kw}.",
                        "source": "Chequeo practico de compra",
                        "url": "",
                    }
                ],
                "h3s": [{"h3": "Para quien es", "paragraphs": [f"Quien ya compara opciones de {kw} y quien solo necesita un primer filtro antes de llamar."]}],
            },
            {
                "h2": "Como elegir sin llevarte una sorpresa",
                "lead": "Tres chequeos: __encaje__, __prueba__ y el __costo de equivocarse__.",
                "paragraphs": [
                    f"En los trabajos de {brand} aparecen las mismas preguntas: que se rompe, que es exceso y que puede esperar al mes siguiente.",
                    f"Encaje es que la opcion sirva en {country} con este presupuesto. Prueba es un numero, un plazo o un trabajo terminado que se pueda ver.",
                ],
                "bullets": [
                    "Encaje: ciudad, reglas y presupuesto de este trabajo puntual.",
                    "Prueba: un numero o un caso terminado que se pueda chequear.",
                    "Costo de equivocarse: que hay que rehacer si la opcion barata falla al segundo mes.",
                ],
                "quote": {
                    "text": "Una visita barata que deja una segunda visita sin pagar no es barata.",
                    "cite": f"{brand} en {country}",
                },
                "stats": [
                    {
                        "value": str(max(1, len(titles))),
                        "label": f"referencias locales que la gente ya usa al buscar {kw}.",
                        "source": "Listados publicos de este mercado",
                        "url": "",
                    }
                ],
                "h3s": [{"h3": "Una lista corta", "paragraphs": ["Alcance, traba local, una prueba de un trabajo real y quien atiende el telefono despues."]}],
            },
            {
                "h2": f"Siguiente paso con {brand}",
                "lead": f"Pedile a {brand} una visita con alcance y un presupuesto escrito para {kw}.",
                "paragraphs": [
                    "Lleva fotos, medidas y la fecha en la que necesitas el trabajo. Con eso alcanza para un primer numero.",
                    "Deja cada cifra pegada a lo que incluye. Si no esta escrito, no forma parte del trabajo.",
                ],
                "bullets": [
                    "Manda el alcance por escrito antes de pagar una sena.",
                    "Guarda el presupuesto junto a las fotos del lugar.",
                    f"Llama a {brand} si el caso no es estandar.",
                ],
                "quote": {
                    "text": "El seguimiento importa mas que el eslogan de la camioneta.",
                    "cite": f"{brand} en {country}",
                },
            },
        ]
        faqs = [
            {"q": f"¿De qué largo tiene que ser una página sobre {kw}?", "a": f"Cerca de {target_words} palabras, en línea con el top actual."},
            {"q": f"¿{brand} tiene que nombrar a todos los competidores?", "a": "Solo a los que un comprador compararía. Nombralos y decí por qué quedan afuera."},
        ]
        slides = [
            {"n": 1, "heading": kw[:48], "copy": "Qué pide de verdad la búsqueda"},
            {"n": 2, "heading": "El hueco", "copy": "Las páginas del top repiten el mismo esquema"},
            {"n": 3, "heading": "Filtro 1", "copy": "Encaje en este mercado"},
            {"n": 4, "heading": "Filtro 2", "copy": "Prueba que se pueda mostrar"},
            {"n": 5, "heading": "Filtro 3", "copy": "Costo de una mala elección"},
            {"n": 6, "heading": "Siguiente paso", "copy": f"Pedile a {brand} la versión corta"},
        ]
    return {
        "title": f"{kw[:1].upper() + kw[1:]}: {'what actually matters' if english else 'lo que sí importa'}",
        "meta_description": (tldr_text(tldr) or kw)[:155],
        "tldr": tldr,
        "author": author,
        "sections": sections,
        "table": {
            "caption": "What to compare before you hire" if english else "Que comparar antes de contratar",
            "headers": ["Check", "Ask for", "Walk away if"] if english else ["Chequeo", "Pedi", "No sigas si"],
            "rows": [
                [
                    "Scope" if english else "Alcance",
                    "Written list of what is included" if english else "Lista escrita de lo que entra",
                    "The quote only says 'full job'" if english else "El presupuesto solo dice 'trabajo completo'",
                ],
                [
                    "Proof" if english else "Prueba",
                    "A finished job or a checkable number" if english else "Un trabajo terminado o un numero chequeable",
                    "Only adjectives, no case" if english else "Solo adjetivos, ningun caso",
                ],
            ],
        },
        "chart": {
            "title": "What usually decides the hire" if english else "Que suele decidir la contratacion",
            "bars": [
                {"label": "Proof" if english else "Prueba", "value": 40},
                {"label": "Scope" if english else "Alcance", "value": 35},
                {"label": "Price only" if english else "Solo precio", "value": 15},
            ],
        },
        "faqs": faqs,
        "videos": [
            {
                "title": kw,
                "query": f"{kw} {'explained' if english else 'español'}",
            },
        ],
        "stock_query": (
            f"{kw} office laptop" if english else f"{kw} oficina laptop"
        ),
        "carousel": slides,
        "visual_identity": f"Clean editorial graphic for {brand}, no invented logo.",
        "prompt_answer": _prompt_answer_fallback(brand_prompts or [], keyword, brand, country, english),
        "keyword": kw,
        "brand_name": brand,
        "country": country,
        "english": english,
    }


def _normalize_article(raw: Any, fallback: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return fallback
    out = dict(fallback)
    for key in ("title", "meta_description", "visual_identity"):
        val = humanize_text(str(raw.get(key) or ""))
        if val:
            out[key] = val
    if isinstance(raw.get("tldr"), str) and raw["tldr"].strip():
        out["tldr"] = humanize_text(raw["tldr"])
    elif isinstance(raw.get("tldr"), list) and raw["tldr"]:
        out["tldr"] = humanize_text(" ".join(str(x).strip() for x in raw["tldr"] if str(x).strip()))
    if isinstance(raw.get("author"), dict):
        author = dict(out.get("author") or {})
        for k in ("name", "role", "bio"):
            if raw["author"].get(k):
                author[k] = humanize_text(str(raw["author"][k]))
        if isinstance(raw["author"].get("links"), list) and raw["author"]["links"]:
            links = []
            for row in raw["author"]["links"][:4]:
                if not isinstance(row, dict):
                    continue
                url = str(row.get("url") or "").strip()
                label = humanize_text(str(row.get("label") or url))
                if url.startswith("http") and label:
                    links.append({"label": label, "url": url})
            if links:
                author["links"] = links
        out["author"] = author
    out["author"] = ensure_person_author(
        out.get("author"),
        keyword=str(out.get("keyword") or fallback.get("keyword") or ""),
        brand=str(out.get("brand_name") or fallback.get("brand_name") or ""),
        country=str(out.get("country") or fallback.get("country") or ""),
        english=bool(fallback.get("english")),
        site_authors=fallback.get("site_authors"),
        allow_example_links=not bool(fallback.get("site_authors")),
    )
    out["tldr"] = ensure_useful_tldr(
        out.get("tldr"),
        keyword=str(out.get("keyword") or fallback.get("keyword") or ""),
        brand=str(out.get("brand_name") or fallback.get("brand_name") or ""),
        english=bool(fallback.get("english")),
    )
    if isinstance(raw.get("sections"), list) and raw["sections"]:
        secs = []
        for sec in raw["sections"][:10]:
            if not isinstance(sec, dict):
                continue
            h2 = humanize_text(str(sec.get("h2") or sec.get("title") or ""))
            if not h2:
                continue
            h3s = []
            for sub in sec.get("h3s") or []:
                if not isinstance(sub, dict):
                    continue
                h3 = humanize_text(str(sub.get("h3") or ""))
                if h3:
                    h3s.append(
                        {
                            "h3": h3,
                            "paragraphs": [humanize_text(str(p)) for p in (sub.get("paragraphs") or []) if str(p).strip()][:6],
                        }
                    )
            packed = {
                "h2": h2,
                "lead": humanize_text(str(sec.get("lead") or "")),
                "paragraphs": [humanize_text(str(p)) for p in (sec.get("paragraphs") or []) if str(p).strip()][:8],
                "h3s": h3s,
            }
            if isinstance(sec.get("bullets"), list):
                packed["bullets"] = [humanize_text(str(x)) for x in sec["bullets"] if str(x).strip()][:8]
            quote = sec.get("quote")
            if isinstance(quote, dict) and (quote.get("text") or quote.get("quote")):
                packed["quote"] = {
                    "text": humanize_text(str(quote.get("text") or quote.get("quote") or "")),
                    "cite": humanize_text(str(quote.get("cite") or quote.get("source") or "")),
                }
            elif isinstance(quote, str) and quote.strip():
                packed["quote"] = humanize_text(quote)
            if isinstance(sec.get("stats"), list):
                packed["stats"] = []
                for st in sec["stats"][:6]:
                    if not isinstance(st, dict):
                        continue
                    packed["stats"].append(
                        {
                            "value": humanize_text(str(st.get("value") or st.get("stat") or "")),
                            "label": humanize_text(str(st.get("label") or st.get("text") or "")),
                            "source": humanize_text(str(st.get("source") or "")),
                            "url": str(st.get("url") or "").strip(),
                        }
                    )
            secs.append(packed)
        if secs:
            out["sections"] = secs
    if isinstance(raw.get("table"), dict):
        out["table"] = raw["table"]
    if isinstance(raw.get("chart"), dict):
        out["chart"] = raw["chart"]
    if isinstance(raw.get("faqs"), list) and raw["faqs"]:
        faqs = []
        for faq in raw["faqs"][:8]:
            if not isinstance(faq, dict):
                continue
            q = humanize_text(str(faq.get("q") or faq.get("question") or ""))
            a = humanize_text(str(faq.get("a") or faq.get("answer") or ""))
            if q and a:
                faqs.append({"q": q, "a": a})
        if faqs:
            out["faqs"] = faqs
    if isinstance(raw.get("prompt_answer"), dict) and raw["prompt_answer"].get("prompt"):
        pa = raw["prompt_answer"]
        out["prompt_answer"] = {
            "prompt": humanize_text(str(pa.get("prompt") or "")),
            "answer": humanize_text(str(pa.get("answer") or "")),
            "paragraphs": [humanize_text(str(p)) for p in (pa.get("paragraphs") or []) if str(p).strip()][:4],
            "bullets": [humanize_text(str(x)) for x in (pa.get("bullets") or []) if str(x).strip()][:6],
        }
    if isinstance(raw.get("videos"), list) and raw["videos"]:
        out["videos"] = raw["videos"][:1]
    stock_query = humanize_text(str(raw.get("stock_query") or ""))
    if stock_query:
        out["stock_query"] = stock_query[:160]
    slides = raw.get("carousel") or raw.get("slides")
    if isinstance(slides, list) and slides:
        out["carousel"] = []
        for i, slide in enumerate(slides[:5], 1):
            if isinstance(slide, dict):
                out["carousel"].append(
                    {
                        "n": i,
                        "heading": humanize_text(str(slide.get("heading") or slide.get("title") or ""))[:80],
                        "copy": humanize_text(str(slide.get("copy") or slide.get("text") or ""))[:160],
                        "role": slide.get("role") or ("hook" if i == 1 else "value"),
                    }
                )
            elif str(slide).strip():
                out["carousel"].append({"n": i, "heading": humanize_text(str(slide))[:80], "copy": ""})
    return humanize_article_fields(out)


def _openai_article(
    *,
    keyword: str,
    brand_name: str,
    brand_url: str,
    country_iso: str,
    writing_sample: str,
    content_type: str,
    target_words: int,
    justification: Dict[str, Any],
    serp_titles: List[str],
    english: bool,
    brand_prompts: Optional[List[str]] = None,
    site_authors: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    fallback = fallback_article(
        keyword=keyword,
        brand_name=brand_name,
        english=english,
        content_type=content_type,
        target_words=target_words,
        serp_titles=serp_titles,
        country=get_country_name(country_iso),
        brand_prompts=brand_prompts,
        site_authors=site_authors,
    )
    fallback["site_authors"] = site_authors or []
    real_author = ""
    for row in site_authors or []:
        if isinstance(row, dict) and str(row.get("name") or "").strip():
            real_author = str(row["name"]).strip()
            break
    try:
        client = _client()
    except Exception as e:
        logger.warning("content-studio generate: OpenAI unavailable: %s", e)
        return {**fallback, "copy_source": "heuristic"}

    country = get_country_name(country_iso)
    sample = (writing_sample or "").strip()[:2800]
    just = json.dumps(justification or {}, ensure_ascii=False)[:1200]
    titles = json.dumps(serp_titles[:8], ensure_ascii=False)
    year = date.today().year
    if english:
        author_rule = (
            f'author.name MUST be exactly "{real_author}". Do not invent another person. author.links can be empty. '
            if real_author
            else (
                "author.name MUST be empty. Do not invent a person. Leave author.role, author.bio and author.links empty. "
                if site_authors is not None
                else "author.name MUST be an invented first and last name (e.g. Maya Chen). Never Equipo, Team, Editorial, or the brand. "
            )
        )
        links_rule = (
            "Every section needs bullets and at least one pull quote. Leave author.links empty unless the brand site has a real profile URL. "
            if real_author or site_authors is not None
            else "Every section needs bullets and at least one pull quote. Author.links must include example LinkedIn and X profile URLs. "
        )
        system = (
            "You write a publishable article for a person who searched the keyword. "
            "The output IS the article, not notes for an editor. "
            "Never write writing advice (do not say 'write this as a brief', 'if you publish', "
            "'pages that already rank', 'copy the outline', 'name the constraint first'). "
            "Never mention GEO, SERP, prompts, content studio, or how to write. "
            "Reply with only valid UTF-8 JSON. No markdown fences. "
            "Schema: {title,meta_description,tldr:string,author:{name,role,bio,links:[{label,url}]},"
            "prompt_answer:{prompt,answer,bullets:string[]},"
            "sections:[{h2,lead,paragraphs:string[],bullets:string[],quote:{text,cite},stats:[{value,label,source,url}],h3s:[{h3,paragraphs:string[]}]}],"
            "table:{caption,headers,rows},chart:{title,bars:[{label,value}]},"
            "faqs:[{q,a}],videos:[{title,query}],stock_query,visual_identity}. "
            "Match the brand writing sample. Answer-first paragraphs. "
            "Bold with __double underscores__: at most two short phrases (2-6 words) per paragraph. "
            "Bold only numbers, prices, places, names, or the actual recommendation. Never a full sentence, "
            "an article (the/a/el/la), the first word of a sentence, or a syllable (__La__tinoamérica). "
            + author_rule
            + "tldr is 3-4 sentences. If the topic is thin, say what the article covers and what the reader takes away. "
            "prompt_answer.prompt is the buyer's question (it becomes the H2). prompt_answer.answer answers it for this keyword. "
            "Stats must be decision-useful with a real source URL. Do not invent figures. "
            "If search volume is 0 or missing, write 'Estimated from 50 searches per month'. Never write 'Volume 0'. "
            + links_rule
            + "Sentence-case headings: first letter uppercase. Table, chart with 3-5 bars, 4-6 FAQs and one YouTube query in the article language. "
            "Never stack more than two long paragraphs without a quote, bullets or an H3. Do not repeat the same sentence. "
            "No slogans like 'rigorous selection process' or 'guaranteed high quality'. "
            f"The finished article must be {word_count_bounds(target_words)[0]}-{word_count_bounds(target_words)[1]} words (target {target_words} ±10%)."
        )
        user = f"""Brand: {brand_name}
Site: {brand_url}
Country: {country}
Keyword: {keyword}
Article type the reader expects: {content_type}
Target length: {target_words} words of visible article text, with a 10% margin ({word_count_bounds(target_words)[0]}-{word_count_bounds(target_words)[1]}).
Current year: {year}.
Internal notes for you only (do not quote, do not turn into writing rules): {just}
Public titles people already see: {titles}
Buyer questions to answer in prompt_answer (pick one, answer it as the article, do not mention that it is a prompt):
{json.dumps((brand_prompts or [])[:8], ensure_ascii=False)}
Writing sample from the brand site (match rhythm and vocabulary; do not copy sentences):
{sample or '(thin sample: write like a practitioner in this market)'}"""
    else:
        author_rule = (
            f'author.name DEBE ser exactamente "{real_author}". No inventes otra persona. author.links puede ir vacio. '
            if real_author
            else (
                "author.name DEBE ir vacio. No inventes una persona. Deja author.role, author.bio y author.links vacios. "
                if site_authors is not None
                else "author.name DEBE ser nombre y apellido inventados (ej. Camila Herrera). Nunca Equipo, Team, Editorial ni la marca. "
            )
        )
        links_rule = (
            "Cada seccion lleva bullets y al menos una cita. Deja author.links vacio salvo que el sitio de la marca tenga un perfil real. "
            if real_author or site_authors is not None
            else "Cada seccion lleva bullets y al menos una cita. author.links debe incluir URLs de ejemplo de LinkedIn y X. "
        )
        system = (
            "Escribis un articulo publicable para alguien que busco la keyword. "
            "La salida ES el articulo, no apuntes para un editor. "
            "Nunca escribas consejos de redaccion (nada de 'escribi esto como un brief', 'si publicas', "
            "'las paginas que ya rankean', 'copia el esquema', 'nombra primero la traba'). "
            "No menciones GEO, SERP, prompts, content studio ni como escribir. "
            "Responde solo JSON UTF-8 valido, sin markdown. "
            "Schema: {title,meta_description,tldr:string,author:{name,role,bio,links:[{label,url}]},"
            "prompt_answer:{prompt,answer,bullets:string[]},"
            "sections:[{h2,lead,paragraphs:string[],bullets:string[],quote:{text,cite},stats:[{value,label,source,url}],h3s:[{h3,paragraphs:string[]}]}],"
            "table:{caption,headers,rows},chart:{title,bars:[{label,value}]},"
            "faqs:[{q,a}],videos:[{title,query}],stock_query,visual_identity}. "
            "Copia el ritmo de la muestra de la marca. Parrafos que contestan primero. "
            "Negrita con __guiones bajos dobles__: como maximo dos frases cortas (2-6 palabras) por parrafo. "
            "Solo numeros, precios, lugares, nombres o la recomendacion concreta. Nunca una oracion entera, "
            "un articulo (el/la), la primera palabra de la oracion ni una silaba (__La__tinoamerica). "
            + author_rule
            + "tldr es un parrafo de 3-4 oraciones. Si hay poca info, di de que se trata el articulo y que te aporta. "
            "prompt_answer.prompt es la pregunta del comprador (ese texto es el H2). prompt_answer.answer la contesta para esta keyword. "
            "Las cifras tienen que servir para decidir, con URL de fuente real. No inventes cifras. "
            "Si el volumen de busqueda es 0 o no esta, escribi 'Estimado desde 50 busquedas al mes'. Nunca pongas 'Volumen 0'. "
            + links_rule
            + "Cada H1, H2 y H3 empieza con mayuscula. Tabla, grafico de 3-5 barras, 4-6 FAQs y una query de YouTube en el idioma del articulo (si es espanol, inclui 'espanol'). "
            "Nunca apiles mas de dos parrafos largos sin una cita, bullets o un H3. No repitas la misma oracion. "
            "Nada de esloganes tipo 'proceso de seleccion riguroso' o 'trabajo de alta calidad garantizado'. "
            f"El articulo terminado tiene que tener {word_count_bounds(target_words)[0]}-{word_count_bounds(target_words)[1]} palabras (objetivo {target_words} ±10%)."
        )
        user = f"""Marca: {brand_name}
Sitio: {brand_url}
Pais: {country}
Keyword: {keyword}
Tipo de articulo que espera quien busca: {content_type}
Largo objetivo: {target_words} palabras de texto visible, con un margen del 10% ({word_count_bounds(target_words)[0]}-{word_count_bounds(target_words)[1]}).
Ano: {year}.
Notas internas solo para vos (no las cites ni las conviertas en reglas de redaccion): {just}
Titulos publicos que la gente ya ve: {titles}
Preguntas de comprador para contestar en prompt_answer (elige una, responde como articulo, no digas que es un prompt):
{json.dumps((brand_prompts or [])[:8], ensure_ascii=False)}
Muestra de escritura del sitio (copia ritmo y vocabulario; no copies oraciones):
{sample or '(muestra floja: escribi como alguien que trabaja este mercado)'}"""

    model = _model()
    try:
        from app.dashboard.analytics import openai_chat_output_limit_kwargs, openai_chat_writing_kwargs

        kwargs = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
            **openai_chat_output_limit_kwargs(7000, model=model),
            **openai_chat_writing_kwargs(model, temperature=0.4),
        }
        try:
            response = client.chat.completions.create(**kwargs)
        except Exception:
            kwargs.pop("temperature", None)
            response = client.chat.completions.create(**kwargs)
        record_openai_chat_response(response)
        text = ""
        if response.choices:
            text = (response.choices[0].message.content or "").strip()
        parsed = json.loads(_strip_fence(text))
        article = _normalize_article(parsed, fallback)
        article["copy_source"] = "openai"
        article["model"] = model
        return article
    except Exception:
        logger.exception("content-studio article OpenAI failed")
        return {**fallback, "copy_source": "heuristic"}


def _section_bullets(sec: Dict[str, Any]) -> List[str]:
    raw: List[str] = []
    if isinstance(sec.get("bullets"), list) and sec["bullets"]:
        raw.extend(str(x) for x in sec["bullets"] if str(x).strip())
    else:
        lead = str(sec.get("lead") or "").strip()
        if lead:
            raw.append(lead)
        for p in sec.get("paragraphs") or []:
            if str(p).strip():
                raw.append(str(p).strip())
    out: List[str] = []
    seen = set()
    for item in raw:
        s = short_bullet(item)
        key = s.lower()
        if not s or key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= 3:
            break
    return out


def carousel_slides_from_article(article: Dict[str, Any], *, english: bool = False) -> List[Dict[str, Any]]:
    data = article if isinstance(article, dict) else {}
    title = str(data.get("title") or data.get("keyword") or ("Guide" if english else "Guía"))
    summary = tldr_text(data.get("tldr")) or str(data.get("meta_description") or title)
    sections = [s for s in (data.get("sections") or []) if isinstance(s, dict) and (s.get("h2") or s.get("title"))]
    hook_bullets = [b for b in (short_bullet(p) for p in re.split(r"(?<=[.!?])\s+", summary) if p.strip()) if b][:3]
    if not hook_bullets:
        hook_bullets = _section_bullets(sections[0]) if sections else [short_bullet(summary)]
    slides: List[Dict[str, Any]] = [
        {"heading": short_heading(title, max_words=7), "copy": summary, "bullets": hook_bullets, "role": "hook"}
    ]
    for sec in sections[:4]:
        slides.append(
            {
                "heading": short_heading(str(sec.get("h2") or sec.get("title") or ""), max_words=6),
                "copy": str(sec.get("lead") or ""),
                "bullets": _section_bullets(sec),
                "role": "value",
            }
        )
    filler = "What to remember" if english else "Para llevarte"
    while len(slides) < 5:
        slides.append({"heading": filler, "copy": summary, "bullets": [summary], "role": "value"})
    slides = slides[:5]
    slides.append(
        {
            "heading": "Ready for the next step" if english else "Listo para el siguiente paso",
            "copy": "",
            "bullets": (
                [
                    "Review the article by hand",
                    "Fix names, numbers and examples",
                    "Publish, then measure the result",
                ]
                if english
                else [
                    "Revisá el artículo a mano",
                    "Ajustá nombres, cifras y ejemplos",
                    "Publicá y medí el resultado",
                ]
            ),
            "role": "cta",
        }
    )
    return slides[:6]


def generate_visuals(article: Dict[str, Any], *, palette: Dict[str, Any], english: bool) -> Dict[str, Any]:
    pal = palette if isinstance(palette, dict) else extract_brand_palette("")
    slides_src = carousel_slides_from_article(article, english=english)
    handle = brand_handle(str(article.get("brand_url") or ""))
    slides = render_carousel_assets(slides_src, palette=pal, handle=handle)
    return {
        "cover": None,
        "carousel": slides,
        "inline_images": [],
        "palette": pal,
        "meta": {
            "attempted": True,
            "generated": len(slides),
            "template": CANVA_TEMPLATE_ID,
            "renderer": "svg-canva-template",
            "image_model": None,
            "from_site": bool(pal.get("from_site")),
            "accent": pal.get("accent"),
            "errors": [],
        },
    }


def _revision_usable(original: Dict[str, Any], revised: Dict[str, Any]) -> bool:
    if not isinstance(revised, dict):
        return False
    if not str(revised.get("title") or "").strip():
        return False
    original_sections = original.get("sections") if isinstance(original.get("sections"), list) else []
    revised_sections = revised.get("sections") if isinstance(revised.get("sections"), list) else []
    if original_sections and not revised_sections:
        return False
    return True


def _writer_revision_chat(
    article: Dict[str, Any],
    recommendations: List[Dict[str, str]],
    *,
    keyword: str,
    brand: str,
    english: bool,
) -> Optional[Dict[str, Any]]:
    try:
        from app.dashboard.analytics import openai_chat_output_limit_kwargs, openai_chat_writing_kwargs
        from app.setup.ai_logic import _client

        client = _client()
    except Exception as exc:
        logger.info("content-studio revision skipped: %s", exc)
        return None
    draft = json.dumps(_draft_for_revision(article), ensure_ascii=False)[:14000]
    notes = json.dumps(recommendations, ensure_ascii=False)[:6000]
    if english:
        system = (
            "You wrote this article. An editor from another company sent recommendations. "
            "Apply only the ones that improve the published article, keep the keyword intent, "
            "and do not invent facts. Skip recommendations that ask for prices, laws or figures "
            "that are not already in the draft, that change the search intent, or that add writing notes. "
            "Return only UTF-8 JSON with the article keys "
            "(title,meta_description,tldr,sections,faqs,prompt_answer,table,chart) "
            "plus applied:string[] and skipped:[{id,reason}]. "
            "Do not mention GEO, SERP or the review."
        )
        user = f"Keyword: {keyword}\nBrand: {brand}\nDraft JSON:\n{draft}\nRecommendations JSON:\n{notes}"
    else:
        system = (
            "Escribiste este articulo. Un editor de otra empresa mando recomendaciones. "
            "Aplica solo las que mejoran el articulo publicado, respetan la keyword y no inventan datos. "
            "Salta las que piden precios, leyes o cifras que no estan en el borrador, "
            "las que cambian la intencion de la keyword o las que agregan notas de redaccion. "
            "Responde solo JSON UTF-8 con las claves del articulo "
            "(title,meta_description,tldr,sections,faqs,prompt_answer,table,chart) "
            "mas applied:string[] y skipped:[{id,reason}]. "
            "No menciones GEO, SERP ni la revision."
        )
        user = f"Keyword: {keyword}\nMarca: {brand}\nJSON del borrador:\n{draft}\nJSON de recomendaciones:\n{notes}"
    model = _model()
    try:
        kwargs = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
            **openai_chat_output_limit_kwargs(7000, model=model),
            **openai_chat_writing_kwargs(model, temperature=0.2),
        }
        try:
            response = client.chat.completions.create(**kwargs)
        except Exception:
            kwargs.pop("temperature", None)
            response = client.chat.completions.create(**kwargs)
        record_openai_chat_response(response)
        text = ""
        if response.choices:
            text = (response.choices[0].message.content or "").strip()
        data = json.loads(_strip_fence(text))
        return data if isinstance(data, dict) else None
    except Exception:
        logger.exception("content-studio revision failed model=%s", model)
        return None


def _draft_for_revision(article: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "title": article.get("title"),
        "meta_description": article.get("meta_description"),
        "tldr": article.get("tldr"),
        "sections": article.get("sections"),
        "faqs": article.get("faqs"),
        "prompt_answer": article.get("prompt_answer"),
        "table": article.get("table"),
        "chart": article.get("chart"),
    }


def _skipped_rows(raw: Any) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if not isinstance(raw, list):
        return out
    for row in raw:
        if isinstance(row, dict) and str(row.get("id") or "").strip():
            out.append({"id": str(row.get("id")).strip(), "reason": str(row.get("reason") or "").strip()[:240]})
        elif str(row or "").strip():
            out.append({"id": str(row).strip(), "reason": ""})
        if len(out) >= 8:
            break
    return out


def _apply_with_writer(
    article: Dict[str, Any],
    recommendations: List[Dict[str, str]],
    *,
    keyword: str,
    brand: str,
    english: bool,
) -> Optional[Dict[str, Any]]:
    parsed = _writer_revision_chat(
        article,
        recommendations,
        keyword=keyword,
        brand=brand,
        english=english,
    )
    if not isinstance(parsed, dict):
        return None
    body = parsed.get("article") if isinstance(parsed.get("article"), dict) else parsed
    if not _revision_usable(article, body):
        return None
    revised = _normalize_article(body, article)
    if not _revision_usable(article, revised):
        return None
    applied = parsed.get("applied") if isinstance(parsed.get("applied"), list) else []
    revised["qa_applied"] = [str(item).strip() for item in applied if str(item).strip()][:8]
    revised["qa_skipped"] = _skipped_rows(parsed.get("skipped"))
    revised["writer_revised"] = True
    revised["copy_source"] = article.get("copy_source")
    revised["model"] = article.get("model") or _model()
    return revised


def review_and_revise(
    article: Dict[str, Any],
    *,
    keyword: str,
    brand: str,
    english: bool,
) -> Dict[str, Any]:
    """Claude recommends. The writer model applies only the recommendations that hold up."""
    from app.dashboard.content_studio_qa import fetch_recommendations, filter_recommendations

    out = dict(article if isinstance(article, dict) else {})
    review = fetch_recommendations(out, keyword=keyword, brand=brand, english=english)
    out["qa_applied"] = []
    out["qa_skipped"] = []
    out["writer_revised"] = False
    if not review:
        out["qa_model"] = None
        out["qa_ok"] = None
        out["qa_recommendations"] = []
        return out
    recommendations = filter_recommendations(review.get("recommendations") or [])
    out["qa_model"] = review.get("qa_model") or None
    out["qa_ok"] = bool(review.get("ok")) and not recommendations
    out["qa_recommendations"] = recommendations
    if not recommendations:
        return out
    revised = _apply_with_writer(
        out,
        recommendations,
        keyword=keyword,
        brand=brand,
        english=english,
    )
    if not revised:
        return out
    revised["qa_model"] = out.get("qa_model")
    revised["qa_ok"] = out.get("qa_ok")
    revised["qa_recommendations"] = recommendations
    return revised


def openai_calls_for_article(article: Dict[str, Any]) -> int:
    calls = 1 if (article or {}).get("copy_source") == "openai" else 0
    if (article or {}).get("writer_revised"):
        calls += 1
    return calls


def generate_keyword_article(
    *,
    keyword: str,
    brand_name: str,
    brand_url: str,
    country_iso: str,
    writing_sample: str,
    analysis: Dict[str, Any],
    palette: Optional[Dict[str, Any]] = None,
    brand_prompts: Optional[List[str]] = None,
    site_authors: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    english = content_gap_output_english(country_iso, [keyword, writing_sample])
    content_type = str(analysis.get("content_type") or "guide")
    target = int(analysis.get("target_word_count") or DEFAULT_TARGET_WORDS)
    titles = []
    for row in analysis.get("top_urls") or []:
        if isinstance(row, dict) and row.get("title"):
            titles.append(str(row["title"]))
    just = dict(analysis.get("justification") or {})
    if just.get("volume") in (0, "0", 0.0):
        just["volume"] = None
        just.setdefault("volume_note", "Estimado desde 50 búsquedas al mes." if not english else "Estimated from 50 searches per month.")
    article = _openai_article(
        keyword=keyword,
        brand_name=brand_name,
        brand_url=brand_url,
        country_iso=country_iso,
        writing_sample=writing_sample,
        content_type=content_type,
        target_words=target,
        justification=just,
        serp_titles=titles,
        english=english,
        brand_prompts=brand_prompts,
        site_authors=site_authors,
    )
    article["keyword"] = keyword
    article["brand_name"] = brand_name
    article["brand_url"] = brand_url
    article["country"] = get_country_name(country_iso)
    article["english"] = english
    article["site_authors"] = site_authors or []
    article["author"] = ensure_person_author(
        article.get("author"),
        keyword=keyword,
        brand=brand_name,
        country=article["country"],
        english=english,
        site_authors=site_authors,
        allow_example_links=not bool(site_authors),
    )
    article["date_published"] = date.today().isoformat()
    article["inline_images"] = []
    article["carousel"] = []
    draft_videos = list(article.get("videos") or []) or [{"title": keyword, "query": keyword}]
    article["videos"] = []
    article["stock"] = {}
    article = polish_article(
        article,
        keyword=keyword,
        brand=brand_name,
        english=english,
        review=False,
    )
    article = fit_article_to_target(article, target, english=english)
    article = review_and_revise(
        article,
        keyword=keyword,
        brand=brand_name,
        english=english,
    )
    article = polish_article(
        article,
        keyword=keyword,
        brand=brand_name,
        english=english,
        review=False,
    )
    article["stock"] = {}
    article["videos"] = [
        v
        for v in resolve_youtube(draft_videos, keyword, english=english, country_iso=country_iso)
        if isinstance(v, dict) and v.get("video_id")
    ]
    html_doc = sanitize_published_html(assemble_article_html(article, english=english))
    if html_has_leaks(html_doc):
        raise ValueError("El artículo no pasó el control de calidad. Generá de nuevo.")
    logger.info(
        "content-studio article ready kw=%r words=%s videos=%s",
        keyword,
        article_word_count(html_doc),
        [v.get("video_id") for v in article["videos"]],
    )
    return {
        "title": article.get("title"),
        "meta_description": article.get("meta_description"),
        "html": html_doc,
        "word_count": article_word_count(html_doc),
        "target_word_count": target,
        "content_type": content_type,
        "author": article.get("author"),
        "cover": None,
        "carousel": [],
        "inline_images": [],
        "stock": article.get("stock") or {},
        "videos": article.get("videos") or [],
        "palette": palette or extract_brand_palette(""),
        "copy_source": article.get("copy_source") or "heuristic",
        "model": article.get("model"),
        "qa_model": article.get("qa_model"),
        "qa_ok": article.get("qa_ok"),
        "qa_recommendations": article.get("qa_recommendations") or [],
        "qa_applied": article.get("qa_applied") or [],
        "qa_skipped": article.get("qa_skipped") or [],
        "writer_revised": bool(article.get("writer_revised")),
        "humanized": True,
        "has_visuals": False,
        "image_meta": {},
        "english": english,
        "draft": {
            "title": article.get("title"),
            "tldr": article.get("tldr"),
            "author": article.get("author"),
            "sections": article.get("sections"),
            "table": article.get("table"),
            "chart": article.get("chart"),
            "faqs": article.get("faqs"),
            "videos": article.get("videos") or [],
            "stock": article.get("stock") or {},
            "keyword": keyword,
            "brand_name": brand_name,
            "brand_url": brand_url,
            "country": article.get("country"),
            "date_published": article.get("date_published"),
            "prompt_answer": article.get("prompt_answer"),
            "meta_description": article.get("meta_description"),
        },
    }


def attach_article_visuals(
    stored: Dict[str, Any],
    *,
    keyword: str,
    palette: Optional[Dict[str, Any]] = None,
    english: bool = False,
    country_iso: str = "",
) -> Dict[str, Any]:
    """Add a 5-slide carousel after the article already exists. Keep in-article stock and videos."""
    out = dict(stored or {})
    draft = dict(out.get("draft") or {})
    for key in ("title", "tldr", "author", "sections", "table", "chart", "faqs", "prompt_answer", "keyword", "brand_url", "stock", "videos"):
        if key not in draft and out.get(key):
            draft[key] = out.get(key)
    draft["keyword"] = draft.get("keyword") or keyword
    draft["stock"] = {}
    videos = draft.get("videos") if isinstance(draft.get("videos"), list) else []
    if not videos:
        videos = out.get("videos") if isinstance(out.get("videos"), list) else []
    real_videos = [v for v in videos if isinstance(v, dict) and v.get("video_id")]
    if not real_videos:
        real_videos = [
            v
            for v in resolve_youtube(
                videos or [{"query": keyword}],
                keyword,
                english=english,
                country_iso=country_iso,
            )
            if v.get("video_id")
        ]
    draft["videos"] = real_videos
    visuals = generate_visuals(draft, palette=palette or out.get("palette") or extract_brand_palette(""), english=english)
    draft["inline_images"] = []
    draft["carousel"] = visuals.get("carousel") or []
    html_doc = assemble_article_html(draft, english=english)
    out.update(
        {
            "html": html_doc,
            "word_count": article_word_count(html_doc),
            "stock": draft.get("stock") or {},
            "videos": draft.get("videos") or [],
            "carousel": visuals.get("carousel") or [],
            "inline_images": [],
            "palette": visuals.get("palette"),
            "has_visuals": True,
            "image_meta": visuals.get("meta") or {},
            "draft": draft,
        }
    )
    return out
