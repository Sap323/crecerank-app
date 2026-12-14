"""
Plan de recomendaciones de contenido (demo admin): armado determinístico + validación JSON Schema.

Inventario vía sitemap HTTP (sitemap_direct). Reddit puede usar DataForSEO SERP para enlazar hilos.
"""
from __future__ import annotations

import json
import logging
import re
import sys
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.dashboard import dataforseo_client as dfs
from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.content_plan_openai import (
    _ensure_publication_title_leading_upper,
    looks_like_user_question,
    sanitize_reddit_suggested_comment,
)
from app.dashboard.content_plan_page_context import fallback_search_phrases_from_prompts
from app.dashboard.content_plan_reddit_serp import (
    _reddit_thread_post_id_key,
    fetch_reddit_threads_for_content_plan,
    reddit_serp_after_date_iso,
)
from app.setup.ai_logic import get_country_name

logger = logging.getLogger(__name__)

_SCHEMA_REL = Path("schemas") / "content_recommendations_plan.schema.json"
_SCHEMA_VERSION = "1.4.1"

try:
    import jsonschema

    _JSONSCHEMA = jsonschema
except ImportError:
    _JSONSCHEMA = None


def jsonschema_installed() -> bool:
    return _JSONSCHEMA is not None


# 10 ideas: 2 por canal (Reddit, YouTube, LinkedIn, GMB, RRSS). Títulos vía OpenAI o heurística.
_IDEA_BLUEPRINTS: List[Dict[str, Any]] = [
    {
        "channel": "reddit",
        "format": "Comentar en hilo real, abierto y reciente",
        "default_subtitle": "Hilo verificado (/comments/) con comentario sugerido alineado al prompt.",
    },
    {
        "channel": "reddit",
        "format": "Participar en hilo de Reddit (SERP o comunidad)",
        "default_subtitle": "Aportar valor en conversación existente o abrir hilo con ángulo concreto.",
    },
    {
        "channel": "youtube",
        "format": "Video nuevo: tutorial paso a paso",
        "default_subtitle": "Responde directo a la intención del prompt con pasos accionables.",
    },
    {
        "channel": "youtube",
        "format": "Video nuevo: comparativa / versus",
        "default_subtitle": "Contrasta opciones con criterio claro para la decisión del usuario.",
    },
    {
        "channel": "linkedin",
        "format": "Artículo de opinión / thought leadership",
        "default_subtitle": "Insight práctico del nicho enlazado a la intención del prompt.",
    },
    {
        "channel": "linkedin",
        "format": "Caso de éxito / lecciones aprendidas",
        "default_subtitle": "Historia concreta con takeaway accionable para tu audiencia B2B.",
    },
    {
        "channel": "gmb",
        "format": "Post local: novedad + CTA",
        "default_subtitle": "Actualización en ficha Google con oferta o novedad local.",
    },
    {
        "channel": "gmb",
        "format": "Post local: FAQ / tip del sector",
        "default_subtitle": "Refuerza confianza local respondiendo duda frecuente del rubro.",
    },
    {
        "channel": "social_media",
        "format": "Carrusel 1:1: dato + marco + takeaway",
        "default_subtitle": "Serie cuadrada con un insight por slide.",
    },
    {
        "channel": "social_media",
        "format": "Carrusel 1:1: checklist / pasos",
        "default_subtitle": "Guía visual accionable alineada al prompt de la marca.",
    },
]

# Misma longitud que _IDEA_BLUEPRINTS: copy EN para format + default_subtitle cuando english_plan_copy.
_IDEA_BLUEPRINTS_EN: List[Dict[str, str]] = [
    {
        "format": "Comment on a real, open, recent thread",
        "default_subtitle": "Verified /comments/ thread with suggested reply aligned to prompt intent.",
    },
    {
        "format": "Participate in a Reddit thread (SERP or community)",
        "default_subtitle": "Add value in an existing conversation or open a thread with a concrete angle.",
    },
    {
        "format": "New YouTube video: step-by-step tutorial",
        "default_subtitle": "Directly answers prompt intent with actionable steps.",
    },
    {
        "format": "New YouTube video: comparison / versus",
        "default_subtitle": "Compares options with explicit decision criteria.",
    },
    {
        "format": "Opinion article / thought leadership",
        "default_subtitle": "Practical niche insight tied to prompt intent.",
    },
    {
        "format": "Case study / lessons learned",
        "default_subtitle": "Concrete story with actionable takeaway for a B2B audience.",
    },
    {
        "format": "Local post: news + CTA",
        "default_subtitle": "Google Business update with offer or local news.",
    },
    {
        "format": "Local post: FAQ / industry tip",
        "default_subtitle": "Build local trust by answering a frequent sector question.",
    },
    {
        "format": "1:1 carousel: stat + framework + takeaway",
        "default_subtitle": "Square series with one insight per slide.",
    },
    {
        "format": "1:1 carousel: checklist / steps",
        "default_subtitle": "Visual actionable guide aligned to brand prompt intent.",
    },
]


def content_plan_slots() -> List[Dict[str, Any]]:
    """Slots fijos (order, channel, format) para OpenAI o heurística."""
    return [{"order": i + 1, "channel": b["channel"], "format": b["format"]} for i, b in enumerate(_IDEA_BLUEPRINTS)]


def format_reddit_threads_for_openai(
    slots: List[Dict[str, Any]],
    threads: List[Dict[str, Any]],
    *,
    english_output: bool = False,
) -> str:
    """Texto para el prompt: orden de idea reddit → hilo SERP + recorte del cuerpo del hilo (.json)."""
    reddit_orders = [int(s["order"]) for s in slots if str(s.get("channel") or "") == "reddit"]
    if not reddit_orders:
        return ""
    lines: List[str] = []
    rc = len(reddit_orders)
    if english_output:
        lines.append(
            f"CRITICAL: Exactly {rc} reddit slot orders appear below. Each line is ONE thread for ONE order only. "
            "You must output different suggested_comment texts—never copy-paste the same comment across orders; "
            "each reply must reflect that line's OP/question and thread excerpt only."
        )
    else:
        lines.append(
            f"CRÍTICO: abajo aparecen exactamente {rc} orders reddit. Cada línea es UN hilo para UN solo order. "
            "Debés devolver suggested_comment distintos—nunca el mismo texto entre orders; cada respuesta debe "
            "basarse solo en la pregunta del OP y el recorte de ese hilo."
        )
    for i, order in enumerate(reddit_orders):
        if i < len(threads):
            th = threads[i]
            url = (th.get("url") or "").strip()
            serp_title = (th.get("title") or "")[:220]
            snippet = (th.get("snippet") or "")[:260]
            qkw = (th.get("serp_keyword") or "")[:220]
            body = (th.get("thread_text") or "").strip()
            if english_output:
                body_block = ""
                if body:
                    body_block = (
                        f" | THREAD CONTENT (excerpt from OP + comments; read the main question or debate): "
                        f"{body[:2800]}"
                    )
                lines.append(
                    f"- Idea order {order} (reddit): thread URL: {url} | SERP title: {serp_title} | "
                    f"snippet: {snippet}{body_block} | search query: {qkw}"
                )
            else:
                body_block = ""
                if body:
                    body_block = (
                        f" | CONTENIDO DEL HILO (recorte post + comentarios; leé la pregunta o el debate central): "
                        f"{body[:2800]}"
                    )
                lines.append(
                    f"- Idea order {order} (reddit): URL hilo: {url} | título SERP: {serp_title} | "
                    f"snippet: {snippet}{body_block} | query: {qkw}"
                )
        else:
            if english_output:
                lines.append(
                    f"- Idea order {order} (reddit): no concrete thread in this run; "
                    f"suggested_comment aligned to on-page niche and prompts (do not invent a URL)."
                )
            else:
                lines.append(
                    f"- Idea order {order} (reddit): sin hilo concreto en esta corrida; "
                    f"comentario sugerido alineado a prompts/nicho del cliente (sin inventar URL)."
                )
    return "\n".join(lines)


_REDDIT_OVERLAP_STOP = frozenset(
    """
    the this that with from what when your have been will would could should about after before there their
    which while where those these into than then them they very more most much some such only also just even
    like well make does here many each both same such para como esta este estos estas unos unas todo toda
    todos todas pero porque cuando donde quien cual cosa algo nadie nunca siempre mismo misma muy mas menos
    sobre entre hasta desde hacia cada cualquier otro otra otros otras algo alguna alguno
    """.split()
)


def _reddit_thread_overlap_blob(th: Dict[str, Any]) -> str:
    parts = [
        str(th.get("title") or ""),
        str(th.get("snippet") or ""),
        (str(th.get("thread_text") or ""))[:1800],
    ]
    return " ".join(parts)


def _clean_reddit_title_hook(title: str) -> str:
    t = (title or "").strip()
    t = re.sub(r"\s*:?\s*r/\w+\s*$", "", t, flags=re.I)
    t = re.sub(r"^\s*¿+\s*|\s*¿+\s*", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return (t[:130] + "…") if len(t) > 130 else t


def _fold_ascii_lower(s: str) -> str:
    """Minúsculas sin tildes para cruzar título en español con comentario en inglés."""
    if not s:
        return ""
    nfd = unicodedata.normalize("NFD", s)
    folded = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return folded.lower()


def reddit_comment_covers_thread(
    comment: str,
    th: Dict[str, Any],
    *,
    english_output: bool = False,
) -> bool:
    """True si el comentario comparte vocabulario sustantivo con título/snippet/cuerpo del hilo."""
    blob_raw = _reddit_thread_overlap_blob(th).strip()
    if len(blob_raw) < 14:
        return True
    blob = _fold_ascii_lower(blob_raw)
    cm = _fold_ascii_lower(comment or "")
    words = {w for w in re.findall(r"[a-z]{4,}", blob) if w not in _REDDIT_OVERLAP_STOP}
    if not words:
        return True
    hits = sum(1 for w in words if w in cm)
    need = 2 if len(words) >= 10 else 1
    if hits >= need:
        return True
    hook = _fold_ascii_lower(_clean_reddit_title_hook(th.get("title") or ""))
    if len(hook) >= 10:
        for step in (10, 12, 14):
            for i in range(0, max(1, len(hook) - step + 1), 5):
                chunk = hook[i : i + step].strip()
                if len(chunk) >= 10 and chunk in cm:
                    return True
    sn = _fold_ascii_lower(" ".join((th.get("snippet") or "").split())[:220])
    if len(sn) >= 12:
        for step in (12, 16):
            for i in range(0, max(1, len(sn) - step + 1), 6):
                chunk = sn[i : i + step].strip()
                if len(chunk) >= 12 and chunk in cm:
                    return True
    hook_tokens = [t for t in re.findall(r"[a-z]{3,}", hook) if t not in _REDDIT_OVERLAP_STOP]
    if hook_tokens:
        tok_hits = sum(1 for t in hook_tokens if t in cm)
        if tok_hits >= min(2, max(1, (len(hook_tokens) + 1) // 3)):
            return True
    if english_output and _reddit_prompt_bucket(th) == "insurance":
        ins_en = (
            "insurance",
            "policy",
            "coverage",
            "deductible",
            "claim",
            "premium",
            "phone",
            "mobile",
            "cell",
            "theft",
            "loss",
            "stolen",
            "replacement",
        )
        if sum(1 for m in ins_en if m in cm) >= 2:
            return True
    return False


def _reddit_prompt_bucket(th: Dict[str, Any]) -> str:
    """Clasificación liviana para no usar copy de seguros en hilos off-topic."""
    b = _reddit_thread_overlap_blob(th).lower()
    keys = (
        "seguro",
        "póliza",
        "poliza",
        "asegur",
        "hurto",
        "robo",
        "celular",
        "móvil",
        "movil",
        "siniestro",
        "cobertura",
        "franquic",
        "deducible",
        "chiva",
        "bicicleta",
        "patente",
        "vehículo",
        "vehiculo",
    )
    if any(k in b for k in keys):
        return "insurance"
    return "general"


def heuristic_reddit_general_thread_comment(
    th: Dict[str, Any],
    *,
    ri: int,
    english_output: bool,
    commercial_name: str,
) -> str:
    """Respaldo cuando el hilo no parece de seguros: anclado al hook, sin inventar datos del OP."""
    hook = _clean_reddit_title_hook(th.get("title") or "")
    if not hook:
        hook = " ".join((th.get("snippet") or "").split())[:120]
    if not hook:
        hook = " ".join((th.get("thread_text") or "").split())[:120]
    name = (commercial_name or "").strip()
    if english_output:
        if ri == 0:
            base = (
                f"I read your post about «{hook}». The fastest way to make this thread useful is to anchor on one real "
                f"constraint you have (time, budget, risk) and what “good” looks like for you in 2–3 weeks."
            )
        elif ri == 1:
            base = (
                f"On «{hook}», I'd separate “must-haves” from “nice-to-haves” and ask what you’d compromise first—"
                f"that usually reveals the real tradeoff people are actually debating here."
            )
        else:
            base = (
                f"For «{hook}», one practical angle: propose a tiny decision rule (if X then Y) so others can react with "
                f"experience instead of generic opinions."
            )
        if name and ri == 1:
            base += f" I’ve seen teams at {name} use that framing when the thread mixes apples and oranges."
    else:
        if ri == 0:
            base = (
                f"Leí tu publicación sobre «{hook}». Para que el hilo aporte, yo explicitaría una restricción real "
                f"(tiempo, presupuesto, riesgo) y qué considerarías “bien resuelto” en un par de semanas."
            )
        elif ri == 1:
            base = (
                f"Sobre «{hook}», separaría “indispensable” vs “deseable” y qué aflojarías primero: eso suele mostrar "
                f"el tradeoff real que están discutiendo."
            )
        else:
            base = (
                f"Para «{hook}», una regla de decisión chica (si pasa X, entonces Y) ayuda a que la gente responda con "
                f"experiencia y no con opiniones sueltas."
            )
        if name and ri == 1:
            base += f" En {name} usamos ese encuadre cuando el hilo mezcla contextos distintos."
    return base[:900]


def heuristic_reddit_comment_for_thread(
    th: Dict[str, Any],
    *,
    ri: int,
    english_output: bool,
    commercial_name: str,
) -> str:
    """
    Comentario de respaldo anclado al título/snippet del hilo (no plantilla de 'métricas' genérica).
    """
    if _reddit_prompt_bucket(th) != "insurance":
        return heuristic_reddit_general_thread_comment(
            th, ri=ri, english_output=english_output, commercial_name=commercial_name
        )
    hook = _clean_reddit_title_hook(th.get("title") or "")
    if not hook:
        hook = " ".join((th.get("snippet") or "").split())[:120]
    if not hook:
        hook = " ".join((th.get("thread_text") or "").split())[:120]
    name = (commercial_name or "").strip()
    if english_output:
        if ri == 0:
            base = (
                f"I read your post about «{hook}». I'd line up coverage vs exclusions first (what's in / out, "
                f"deductibles, waiting periods) and then compare how people in the thread priced it vs what insurers quote online."
            )
        elif ri == 1:
            base = (
                f"On «{hook}», I'd also ask about payment cadence (monthly vs annual), what proof you need if something happens, "
                f"and whether the policy replaces new-for-new or with a refurbished unit—those details change the math fast."
            )
        else:
            base = (
                f"For «{hook}», if you're choosing between options, I'd map the worst-case scenario you care about "
                f"(theft vs breakage vs loss) and pick the policy that actually pays out in that path—not the cheapest headline."
            )
        if name and ri == 1:
            base += f" At {name} we usually sanity-check those clauses before recommending a path."
        elif name and ri == 0:
            base += f" {name} aside, the thread's own numbers are a good anchor for what's realistic locally."
    else:
        if ri == 0:
            base = (
                f"Leí tu consulta sobre «{hook}». Yo alinearía dos cosas antes de cerrar: qué cubre la póliza "
                f"(robo, hurto, rotura, pérdida) y cuánto te queda a vos en franquicia/deducible. Lo que comentan "
                f"en el hilo sobre cuotas sirve para contrastarlo con lo que te pasen por web o WhatsApp de la aseguradora."
            )
        elif ri == 1:
            base = (
                f"Sobre «{hook}», sumaría si el costo es mensual o anual y si hay exclusiones típicas (pantalla, "
                f"batería, uso fuera de casa). A veces conviene guardar factura y fotos del equipo; eso acelera reclamos."
            )
        else:
            base = (
                f"Para «{hook}», además del precio miraría plazos de reposición y si entregan equipo nuevo o reacondicionado. "
                f"Si el OP cuenta un siniestro, ayuda pedir por escrito qué documentación piden antes de elegir."
            )
        if name and ri == 1:
            base += f" En {name} solemos leer esas letras chicas antes de orientar, pero acá lo central es lo que encaje con tu caso."
        elif name and ri == 0:
            base += f" Si sirve de referencia, en {name} comparamos opciones según tipo de cobertura."
    return base[:900]


def align_reddit_suggested_comments_with_threads(
    creative_rows: List[Dict[str, str]],
    slots: List[Dict[str, Any]],
    reddit_threads: List[Dict[str, Any]],
    *,
    domain: str,
    commercial_name: str,
    english_output: bool,
) -> List[Dict[str, str]]:
    """
    Si un suggested_comment no comparte sustancia con el hilo enlazado (mismo índice reddit), reemplazarlo
    por un texto heurístico anclado al título/snippet/cuerpo.
    """
    if not creative_rows or len(creative_rows) != len(slots):
        return creative_rows
    out: List[Dict[str, str]] = [dict(r) for r in creative_rows]
    ri = 0
    for idx, spec in enumerate(slots):
        if str(spec.get("channel") or "") != "reddit":
            continue
        if idx >= len(out) or ri >= len(reddit_threads):
            ri += 1
            continue
        th = reddit_threads[ri]
        sc = (out[idx].get("suggested_comment") or "").strip()
        if not reddit_comment_covers_thread(sc, th, english_output=english_output):
            fixed = heuristic_reddit_comment_for_thread(
                th,
                ri=ri,
                english_output=english_output,
                commercial_name=commercial_name,
            )
            out[idx]["suggested_comment"] = sanitize_reddit_suggested_comment(
                fixed,
                domain=domain,
                commercial_name=commercial_name,
            )[:1200]
        ri += 1
    return out


def build_heuristic_creative_rows(
    *,
    kw_pool: List[str],
    country_iso: str,
    domain: str,
    page_topic_seeds: Optional[List[str]] = None,
    english_output: bool = False,
    reddit_threads: Optional[List[Dict[str, Any]]] = None,
    commercial_name: str = "",
) -> List[Dict[str, str]]:
    """Respaldo sin OpenAI: títulos desde keywords + país, nunca texto tipo pregunta del usuario."""
    cc = (country_iso or "AR").upper()[:2]
    country = get_country_name(cc)
    kwp = [k.strip() for k in kw_pool if k and str(k).strip()]
    if not kwp:
        kwp = [s.strip() for s in (page_topic_seeds or []) if isinstance(s, str) and s.strip()]
    if not kwp:
        kwp = ["propuesta de valor del sitio"] if not english_output else ["your site value proposition"]
    rows: List[Dict[str, str]] = []
    for i, spec in enumerate(_IDEA_BLUEPRINTS):
        kw = kwp[i % len(kwp)]
        ch = spec["channel"]
        paste = ""
        if ch == "youtube":
            vi = sum(1 for j in range(i) if _IDEA_BLUEPRINTS[j]["channel"] == "youtube")
            if english_output:
                if vi == 0:
                    title = f"{kw[:1].upper()}{kw[1:58]}: what people are Googling right now ({country})"
                elif vi == 1:
                    title = f"{kw[:52]} — on-screen walkthrough (with timestamps)"
                else:
                    title = f"{kw[:48]}: myths vs facts with real examples"
                obj = (
                    f"Indexable, retention-focused video around «{kw}»; leverage organic intent and brand prompts."
                )
            else:
                if vi == 0:
                    title = f"{kw[:1].upper()}{kw[1:58]}: lo que busca Google hoy en {country}"
                elif vi == 1:
                    title = f"{kw[:52]} — paso a paso en pantalla (con timestamps)"
                else:
                    title = f"{kw[:48]}: mitos vs hechos con ejemplos reales"
                obj = f"Video indexable y retenible alrededor de «{kw}»; apalancar intención orgánica y prompts de la marca."
        elif ch == "reddit":
            ri = sum(1 for j in range(i) if _IDEA_BLUEPRINTS[j]["channel"] == "reddit")
            th_r = reddit_threads[ri] if reddit_threads and ri < len(reddit_threads) else None
            has_th = bool(
                th_r and ((str(th_r.get("title") or "").strip()) or (str(th_r.get("snippet") or "").strip()))
            )
            if english_output:
                title = f"Helpful reply in a thread about «{kw}» ({country})"
                obj = (
                    f"Reply in the SERP-matched thread (DataForSEO) about «{kw}»; mirror the OP's situation with specifics."
                )
                if has_th and th_r is not None:
                    paste = sanitize_reddit_suggested_comment(
                        heuristic_reddit_comment_for_thread(
                            th_r,
                            ri=ri,
                            english_output=True,
                            commercial_name=commercial_name,
                        ),
                        domain=domain,
                        commercial_name=commercial_name,
                    )[:900]
                elif ri == 0:
                    paste = (
                        "Thanks for laying this out — the constraint you mention is usually the bottleneck. "
                        "I'd start by shrinking scope to one measurable slice (time window + one KPI) so you can tell "
                        "if the direction works before layering complexity. Happy to compare notes on what that first slice could look like."
                    )[:900]
                elif ri == 1:
                    paste = (
                        "The tradeoff you're debating is real: sequencing beats parallel bets early on. "
                        "What worked on similar threads was locking an order of operations (what has to be true first) "
                        "and only then expanding the surface area. Curious how you'd order the steps given your constraints."
                    )[:900]
                else:
                    paste = (
                        "One angle that often unblocks this: define a falsifiable hypothesis from the OP's scenario "
                        "(\"if X, we expect Y within Z days\"). That turns the thread into something actionable for readers "
                        "without needing everyone to agree on tooling upfront."
                    )[:900]
            else:
                title = f"Comentario útil en hilo sobre «{kw}» ({country})"
                obj = (
                    f"Responder en el hilo enlazado por SERP (DataForSEO) sobre «{kw}»; reflejar la situación del OP con detalle."
                )
                if has_th and th_r is not None:
                    paste = sanitize_reddit_suggested_comment(
                        heuristic_reddit_comment_for_thread(
                            th_r,
                            ri=ri,
                            english_output=False,
                            commercial_name=commercial_name,
                        ),
                        domain=domain,
                        commercial_name=commercial_name,
                    )[:900]
                elif ri == 0:
                    paste = (
                        "Gracias por el contexto: el cuello de botella que marcás suele ser el primer acote. "
                        "Yo arrancaría con una ventana corta y una sola métrica para ver si el rumbo aporta señal antes "
                        "de sumar complejidad. Si querés, comentamos cómo definiría ese primer corte en tu caso."
                    )[:900]
                elif ri == 1:
                    paste = (
                        "El dilema de orden tiene sentido: en etapas tempranas conviene fijar secuencia más que abrir frentes en paralelo. "
                        "En hilos parecidos ayudó explicitar qué tiene que ser cierto primero y recién después ampliar alcance. "
                        "¿Cómo ordenarías vos los pasos con las restricciones que contás?"
                    )[:900]
                else:
                    paste = (
                        "Una forma de avanzar sin que el hilo quede en opinión vaga: sacar del relato del OP una hipótesis "
                        "falsable (\"si pasa X, esperamos Y en Z días\"). Eso deja el debate anclado al caso concreto y "
                        "sirve a quien lee después."
                    )[:900]
        elif ch == "linkedin":
            li = sum(1 for j in range(i) if _IDEA_BLUEPRINTS[j]["channel"] == "linkedin")
            if english_output:
                if li == 0:
                    title = f"What nobody tells you about {kw[:48]} ({country})"
                    obj = f"LinkedIn article with a sharp angle on «{kw}» tied to brand prompt intent."
                else:
                    title = f"How we solved {kw[:44]} — lessons for {country}"
                    obj = f"Case-style LinkedIn post on «{kw}» with concrete takeaway."
            else:
                if li == 0:
                    title = f"Lo que pocos cuentan sobre {kw[:48]} ({country})"
                    obj = f"Artículo LinkedIn con ángulo claro sobre «{kw}» ligado al prompt de la marca."
                else:
                    title = f"Cómo resolvimos {kw[:44]} — lecciones para {country}"
                    obj = f"Post tipo caso en LinkedIn sobre «{kw}» con takeaway concreto."
        elif ch == "social_media":
            si = sum(1 for j in range(i) if _IDEA_BLUEPRINTS[j]["channel"] == "social_media")
            if english_output:
                if si == 0:
                    title = f"{kw[:56]}: 1:1 carousel for {country}"
                    obj = f"Native carousel on «{kw}»; one insight per slide and a soft CTA at the end."
                else:
                    title = f"{kw[:52]} — stat + framework + takeaway (carousel)"
                    obj = f"Square series on «{kw}» with consistent visuals and a clear message per slide."
            else:
                if si == 0:
                    title = f"{kw[:56]}: carrusel 1:1 en {country}"
                    obj = f"Carrusel nativo sobre «{kw}»; un insight por slide y CTA suave al cierre."
                else:
                    title = f"{kw[:52]} — dato + marco + takeaway (carrusel)"
                    obj = f"Serie cuadrada sobre «{kw}» con consistencia visual y mensaje claro por slide."
        elif ch == "gmb":
            if english_output:
                title = f"Local post: «{kw}» + CTA in {country}"
                obj = f"Short Google Business post: offer or update tied to «{kw}»; track clicks or calls."
            else:
                title = f"Post local: «{kw}» + CTA en {country}"
                obj = f"Post corto en ficha Google: oferta o novedad ligada a «{kw}»; medir clics o llamadas."
        else:
            if english_output:
                title = f"{kw[:1].upper()}{kw[1:56]}: short guide with checklist"
                obj = (
                    f"Indexable article on «{kw}» with entities and {country} context; gap vs generic competition."
                )
            else:
                title = f"{kw[:1].upper()}{kw[1:56]}: guía breve con checklist"
                obj = f"Artículo indexable sobre «{kw}» con entidades y contexto {country}; hueco vs competencia genérica."
        if looks_like_user_question(title):
            title = f"{kw[:50]} — {ch} ({country})"
        title = _ensure_publication_title_leading_upper(title, ch)
        sub = (spec.get("default_subtitle") or "")[:320]
        row: Dict[str, str] = {
            "title": title[:200],
            "subtitle": sub,
            "objective": obj[:500],
        }
        if ch == "reddit" and paste:
            row["suggested_comment"] = paste
        rows.append(row)
    return rows

_GMB_PLAYBOOK = (
    "Cómo funciona Google Business Profile (ficha del negocio en Google Maps / búsqueda local): "
    "los “Posts” son avisos cortos (suelen caducar a la semana) para ofertas, novedades o eventos; aparecen "
    "en tu ficha y ayudan a quien ya te busca o está cerca. Las fotos y videos recientes mejoran interacción "
    "y confianza. La sección de preguntas y respuestas permite (con moderación) aclarar dudas frecuentes; "
    "podés sugerir preguntas reales de clientes y responder con tono útil. Los atributos y servicios bien "
    "elegidos alinean la ficha con lo que la gente busca (“abierto ahora”, “entrega a domicilio”, etc.). "
    "Este contenido no reemplaza el sitio web, pero refuerza intención local y coherencia NAP (nombre, "
    "dirección, teléfono) con el resto de canales."
)

_GMB_PLAYBOOK_EN = (
    "Google Business Profile (your Maps / local listing): Posts are short updates (often expiring in ~7 days) "
    "for offers, news, or events; they show on your profile for people already searching nearby. Recent photos "
    "and videos improve trust. Q&A can clarify FAQs when used carefully. Attributes and services should match "
    "what people search for. This does not replace your website but strengthens local intent and NAP consistency."
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _load_schema() -> dict:
    path = _repo_root() / _SCHEMA_REL
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _dedupe_reddit_threads_preserve_order(threads: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Un hilo por id de post (/comments/ID), por si el fetch o capas previas repiten el mismo thread."""
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for th in threads or []:
        if not isinstance(th, dict):
            continue
        u = (th.get("url") or "").strip()
        pid = _reddit_thread_post_id_key(u)
        key = pid or u.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(th)
    return out


def fetch_sitemap_url_count(origin: str, timeout: float = 12.0) -> Tuple[int, str, str]:
    """
    Cuenta URLs en sitemap.xml accesible por HTTP (sin DataForSEO).
    Retorna (count, source_enum, nota).
    """
    base = (origin or "").rstrip("/")
    if not base.startswith("http"):
        base = "https://" + base.lstrip("/")
    url = f"{base}/sitemap.xml"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            r = client.get(url)
            if r.status_code != 200 or not (r.text or "").strip():
                return 0, "manual_seed", f"sitemap HTTP {r.status_code} en {url}"
            text = r.text
            locs = len(re.findall(r"<loc>\s*([^<]+)\s*</loc>", text, flags=re.I))
            if locs == 0:
                locs = len(re.findall(r"<url[\s>]", text, flags=re.I))
            return locs, "sitemap_direct", f"GET {url}"
    except Exception as e:
        logger.warning("sitemap fetch failed %s: %s", url, e)
        return 0, "manual_seed", f"Error al leer sitemap: {e}"


def origin_from_brand_url(url: str) -> str:
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    from urllib.parse import urlparse

    p = urlparse(u)
    host = (p.netloc or p.path or "").split("/")[0].lower()
    if not host:
        return ""
    return f"{p.scheme or 'https'}://{host}"


def validate_content_plan(plan: dict) -> Tuple[bool, List[str]]:
    if _JSONSCHEMA is None:
        exe = sys.executable
        return False, [
            "Falta el paquete jsonschema en el mismo Python que ejecuta el servidor. "
            f"Instalación: `{exe} -m pip install jsonschema` y reiniciá uvicorn."
        ]

    schema = _load_schema()
    validator = _JSONSCHEMA.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(plan), key=lambda e: list(e.path))
    if not errors:
        return True, []
    msgs = []
    for err in errors[:40]:
        loc = ".".join(str(p) for p in err.path) if err.path else "(root)"
        msgs.append(f"{loc}: {err.message}")
    if len(errors) > 40:
        msgs.append(f"... y {len(errors) - 40} error(es) más.")
    return False, msgs


def build_admin_demo_content_plan(
    *,
    brand_domain: str,
    brand_display_name: Optional[str],
    brand_locale: Optional[str],
    country_iso: str,
    prompt_rows: List[Tuple[str, str]],
    ahrefs_sample_keywords: List[str],
    ahrefs_dr: Optional[float],
    inventory_urls_count: int,
    inventory_source: str,
    inventory_notes: str,
    creative_rows: List[Dict[str, str]],
    precalc_reddit_threads: Optional[List[Dict[str, Any]]] = None,
    precalc_reddit_fetch_err: Optional[str] = None,
    page_topic_seeds: Optional[List[str]] = None,
    english_plan_copy: bool = False,
) -> dict:
    """
    prompt_rows: list of (prompt_id, text).
    creative_rows: 10 dicts con title, subtitle, objective (OpenAI o heurística).
    Hilos Reddit: foco en 4 recomendaciones, cada una con URL /comments/ real y verificable.
    """
    domain = (brand_domain or "").strip().lower()
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    plan_id = str(uuid.uuid4())

    def _pl(es: str, en: str) -> str:
        return en if english_plan_copy else es

    if not prompt_rows:
        prompt_rows = [
            (
                "synthetic-default",
                _pl(
                    f"Visibilidad y posicionamiento del sitio {domain} (sin prompts configurados en la marca).",
                    f"Visibility and positioning for {domain} (no prompts configured for this brand).",
                ),
            )
        ]

    kw_pool = [k.strip() for k in ahrefs_sample_keywords if isinstance(k, str) and k.strip()]
    if not kw_pool:
        kw_pool = [s.strip() for s in (page_topic_seeds or []) if isinstance(s, str) and s.strip()]
    if not kw_pool:
        kw_pool = fallback_search_phrases_from_prompts(
            prompt_rows,
            (brand_display_name or "").strip() or domain,
        )
    if not kw_pool:
        kw_pool = [(brand_display_name or domain or _pl("sitio", "site")).strip()[:72]]

    snapshot = [{"prompt_id": pid, "text": (txt or "")[:500]} for pid, txt in prompt_rows[:50]]

    if len(creative_rows) != len(_IDEA_BLUEPRINTS):
        raise ValueError("creative_rows debe tener 10 filas")

    if precalc_reddit_threads is not None:
        reddit_threads = _dedupe_reddit_threads_preserve_order(list(precalc_reddit_threads))
        reddit_fetch_err = precalc_reddit_fetch_err
    else:
        reddit_threads, reddit_fetch_err = fetch_reddit_threads_for_content_plan(
            country_iso=country_iso or "AR",
            ahrefs_keywords=kw_pool,
            prompt_texts=[t for _, t in prompt_rows],
            max_threads=10,
            min_threads=4,
            serp_depth=20,
        )
        reddit_threads = _dedupe_reddit_threads_preserve_order(reddit_threads)
    reddit_after = reddit_serp_after_date_iso(6)
    reddit_slot_i = 0

    ideas: List[dict] = []
    for idx, spec in enumerate(_IDEA_BLUEPRINTS, start=1):
        channel = spec["channel"]
        spec_en = _IDEA_BLUEPRINTS_EN[idx - 1] if idx - 1 < len(_IDEA_BLUEPRINTS_EN) else {}
        fmt = (spec_en.get("format") if english_plan_copy else spec["format"]) or spec["format"]
        cr = creative_rows[idx - 1]
        paste_comment = (cr.get("suggested_comment") or "").strip() if isinstance(cr, dict) else ""
        brand_hint = (brand_display_name or "").strip() or domain
        p_id, p_text = prompt_rows[(idx - 1) % len(prompt_rows)]
        kw = kw_pool[(idx - 1) % len(kw_pool)]

        th = None
        if channel == "reddit":
            if reddit_slot_i >= len(reddit_threads):
                continue
            th = reddit_threads[reddit_slot_i]
            reddit_slot_i += 1

        title = (cr.get("title") or "").strip()[:200]
        default_sub = (
            (spec_en.get("default_subtitle") or "").strip()
            if english_plan_copy
            else (spec.get("default_subtitle") or "")
        )
        subtitle = ((cr.get("subtitle") or "").strip() or default_sub or (spec.get("default_subtitle") or ""))[:320]
        base_obj = (cr.get("objective") or "").strip()

        if channel == "reddit" and th:
            rt = (th.get("title") or "").strip()
            title = (rt[:200] if rt else _pl("Hilo Reddit sugerido", "Suggested Reddit thread"))[:200]
            se = (th.get("snippet") or "").strip()
            created = int(th.get("created_utc") or 0)
            dt = datetime.fromtimestamp(created, tz=timezone.utc).date().isoformat() if created else ""
            ncom = int(th.get("num_comments") or 0)
            subr = (th.get("subreddit") or "").strip()
            subtitle = (
                f"{('r/' + subr) if subr else 'reddit'}"
                + (f" · {dt}" if dt else "")
                + (f" · {ncom} comentarios" if ncom else "")
                + ((" · " + se) if se else "")
            )[:320]
            base_obj = _pl(
                "Comentá para aportar valor concreto al caso del OP y mencionar la marca solo como recurso cuando encaje (sin spam).",
                "Comment to add concrete value to the OP's case and mention the brand only as a fitting resource (no spam).",
            )
            fmt = _pl(
                f"Hilo Reddit verificado (DataForSEO + Reddit JSON, after:{reddit_after})",
                f"Verified Reddit thread (DataForSEO + Reddit JSON, after:{reddit_after})",
            )
            if paste_comment:
                lc = paste_comment.lower()
                bh = brand_hint.lower()
                if bh and bh not in lc:
                    paste_comment = (
                        paste_comment.rstrip()
                        + _pl(
                            f" Como referencia, en {brand_hint} solemos acotar a un solo hilo de trabajo hasta ver señal clara.",
                            f" For context, at {brand_hint} we usually narrow to one workstream until the signal is clear.",
                        )
                    )[:1200]

        dr_note = ""
        if ahrefs_dr is not None:
            dr_note = _pl(
                f" Contexto de autoridad (Ahrefs DR {ahrefs_dr:.0f}).",
                f" Authority context (Ahrefs DR {ahrefs_dr:.0f}).",
            )

        objective = (base_obj + dr_note)[:500] if base_obj else (
            _pl(
                f"Conectar intención del análisis con demanda orgánica «{kw}» en {channel}.{dr_note}",
                f"Connect analysis intent with organic demand «{kw}» on {channel}.{dr_note}",
            )
        )[:500]

        exec_notes: Optional[str] = None
        if channel == "reddit":
            if th:
                mapped_prompt = (th.get("prompt_text") or p_text or "").strip()
                exec_notes = _pl(
                    "Enlace directo al hilo en evidencia (Google SERP vía DataForSEO, consulta con site:reddit.com y "
                    f"after:{reddit_after}). Prompt analizado: «{mapped_prompt[:220]}». "
                    "Leé el tono del sub y el post del OP antes de publicar; aportá detalle útil al hilo.",
                    "Direct link to the thread in evidence (Google SERP via DataForSEO, query with site:reddit.com and "
                    f"after:{reddit_after}). Prompt analyzed: «{mapped_prompt[:220]}». "
                    "Read the sub's tone and the OP before posting; add specific value to the thread.",
                )[:2000]
            elif reddit_fetch_err:
                exec_notes = _pl(
                    "No se adjuntó hilo automático: "
                    f"{reddit_fetch_err[:400]} "
                    "Revisá credenciales DataForSEO o las keywords/prompts de la marca.",
                    "No thread was attached automatically: "
                    f"{reddit_fetch_err[:400]} "
                    "Check DataForSEO credentials or the brand's keywords/prompts.",
                )[:2000]
            else:
                exec_notes = _pl(
                    "No hubo suficientes resultados orgánicos tipo /comments/ en reddit.com con los términos probados. "
                    "Probá de nuevo con más keywords Ahrefs o prompts más específicos.",
                    "Not enough organic /comments/ results on reddit.com for the queries tried. "
                    "Retry with more Ahrefs keywords or more specific prompts.",
                )[:2000]
        elif channel == "youtube":
            exec_notes = _pl(
                "Miniatura: pocas palabras grandes, alto contraste, objeto o rostro claro; alineada al título. "
                "En esta demo no se genera imagen automática para YouTube.",
                "Thumbnail: few big words, high contrast, clear object or face; aligned to the title. "
                "This admin demo does not auto-generate YouTube images.",
            )[:2000]
        elif channel == "linkedin":
            exec_notes = _pl(
                "Artículo nativo en LinkedIn (no solo enlace externo): primer párrafo con gancho, "
                "cuerpo con subtítulos y CTA suave al final. Evitá tono vendedor; priorizá insight útil.",
                "Native LinkedIn article (not link-only): hook in the first paragraph, "
                "body with subheads and a soft CTA at the end. Avoid salesy tone; prioritize useful insight.",
            )[:2000]
        elif channel == "gmb":
            exec_notes = (
                (_GMB_PLAYBOOK_EN if english_plan_copy else _GMB_PLAYBOOK)
                + _pl(
                    " En la demo de admin se genera una imagen cuadrada con titular + CTA (gpt-image-2); revisá texto antes de publicar.",
                    " This admin demo generates a square image with headline + CTA (gpt-image-2); review copy before publishing.",
                )
            )[:2000]
        elif channel == "social_media":
            exec_notes = _pl(
                "RRSS en este plan = carruseles (no priorizar reels/clips como pieza principal). "
                "Definí plantilla fija (tipografías, márgenes, numeración de slide, paleta). "
                "En esta demo no se generan imágenes automáticas para RRSS.",
                "Social in this plan = carousels (do not prioritize reels/clips as the main deliverable). "
                "Lock a fixed template (fonts, margins, slide numbers, palette). "
                "This demo does not auto-generate social images.",
            )[:2000]

        hint: Optional[str] = None
        if channel == "youtube":
            hint = _pl(
                "YouTube Search + recomendaciones relacionadas",
                "YouTube Search + related recommendations",
            )
        elif channel == "reddit":
            hint = (
                _pl("URL del hilo en evidencia (DataForSEO SERP)", "Thread URL in evidence (DataForSEO SERP)")
                if th
                else _pl(
                    "Sin hilo SERP en esta corrida; revisá DataForSEO o keywords",
                    "No SERP thread this run; check DataForSEO or keywords",
                )
            )
        elif channel == "linkedin":
            hint = _pl(
                "Feed de LinkedIn + newsletter opcional",
                "LinkedIn feed + optional newsletter",
            )
        elif channel == "social_media":
            hint = _pl(
                "Carrusel cuadrado 1:1; export N imágenes y subir como galería en la red elegida",
                "Square 1:1 carousel; export N images and upload as a gallery on your network",
            )
        elif channel == "gmb":
            hint = _pl(
                "Google Maps / búsqueda local “cerca de mí”",
                'Google Maps / local "near me" search',
            )
        elif channel == "owned_blog":
            hint = _pl(
                "Rutas del sitio que no canibalicen URLs del sitemap",
                "Site paths that do not cannibalize sitemap URLs",
            )

        if channel == "reddit" and th:
            mk_sig = _pl(
                "Google SERP (DataForSEO, serp/google/organic/live/advanced) con `site:reddit.com` y operador "
                f"`after:{reddit_after}` (~3 meses). Resultado orgánico con ruta /comments/ listo para abrir y comentar. "
                f"Consulta SERP (extracto): «{(th.get('serp_keyword') or '')[:200]}».",
                "Google SERP (DataForSEO, serp/google/organic/live/advanced) with `site:reddit.com` and "
                f"`after:{reddit_after}` (~3 months). Organic result with /comments/ path ready to open and reply. "
                f"SERP query (excerpt): «{(th.get('serp_keyword') or '')[:200]}».",
            )[:600]
            diff = _pl(
                "Enlace concreto a hilo existente (no genérico “cómo buscar”): priorizá participación directa respetando reglas del sub.",
                "Concrete link to an existing thread (not generic “how to search”): prioritize direct participation and sub rules.",
            )[:600]
        else:
            mk_sig = _pl(
                f"En Ahrefs, entre las keywords no branded consideradas aparece «{kw}» "
                f"como referencia de intención de búsqueda (sin usar DataForSEO para ranking).",
                f"In Ahrefs, among non-branded keywords considered, «{kw}» appears "
                f"as search-intent reference (DataForSEO not used for ranking).",
            )[:600]
            diff = _pl(
                f"Inventario vía sitemap: {inventory_urls_count} URLs detectadas ({inventory_source}). "
                f"Se prioriza {channel} para no depender solo de artículos de blog repetitivos.",
                f"Sitemap inventory: {inventory_urls_count} URLs detected ({inventory_source}). "
                f"{channel} is prioritized to avoid relying only on repetitive blog articles.",
            )[:600]

        j_base = {
            "user_intent": _pl(
                f"El prompt de la marca incluye: «{(p_text or '')[:280]}». "
                f"Esta pieza apoya esa intención en {channel}.",
                f"The brand prompt includes: «{(p_text or '')[:280]}». "
                f"This piece supports that intent on {channel}.",
            )[:600],
            "market_signal": mk_sig,
            "differentiation": diff,
        }
        if exec_notes:
            j_base["execution_notes"] = exec_notes[:2000]

        if channel == "reddit":
            if th:
                suggested_kpis = [
                    _pl(
                        "Copiar el comentario sugerido, adaptar 2-3 frases al tono del hilo y pegar",
                        "Copy the suggested comment, tweak 2–3 lines to match the thread, and post",
                    ),
                    _pl(
                        "Un comentario por hilo; evitar el mismo texto en masivos el mismo día",
                        "One comment per thread; avoid identical copy in bulk the same day",
                    ),
                ]
            else:
                suggested_kpis = [
                    _pl(
                        "Configurar DataForSEO o enriquecer keywords/prompts para reintentar SERP",
                        "Set up DataForSEO or enrich keywords/prompts to retry SERP",
                    ),
                    _pl(
                        "Si aparece hilo en la próxima corrida, comentá con detalle propio al caso del OP",
                        "If a thread appears next run, reply with specifics tied to the OP's situation",
                    ),
                ]
        elif channel == "social_media":
            suggested_kpis = [
                _pl(
                    "Storyboard de carrusel (1 mensaje por slide) + plantilla visual fija",
                    "Carousel storyboard (1 message per slide) + fixed visual template",
                ),
                _pl(
                    "Export de imágenes y publicación nativa; medir guardados y comentarios",
                    "Export images and post natively; track saves and comments",
                ),
            ]
        elif channel == "youtube":
            suggested_kpis = [
                _pl(
                    "Video publicado con miniatura custom (pocas palabras, alto contraste)",
                    "Ship the video with a custom thumbnail (few words, high contrast)",
                ),
                _pl(
                    "CTR de miniatura y retención a 30s en las primeras 72h",
                    "Thumbnail CTR and 30s retention in the first 72h",
                ),
            ]
        elif channel == "gmb":
            suggested_kpis = [
                _pl(
                    "Post con imagen cuadrada y CTA local (llamar / reservar / visitar)",
                    "Post with square image and local CTA (call / book / visit)",
                ),
                _pl(
                    "Clics o llamadas desde la ficha en 14 días",
                    "Clicks or calls from the listing in 14 days",
                ),
            ]
        else:
            suggested_kpis = [
                _pl("1 entrega en los próximos 14 días", "One deliverable in the next 14 days"),
                _pl(
                    "KPI acorde al canal (tráfico orgánico, tiempo en página, shares)",
                    "Channel-appropriate KPI (organic traffic, time on page, shares)",
                ),
            ]

        evid: List[dict] = [
            {
                "source": "user_prompt",
                "prompt_id": p_id,
                "summary": _pl(
                    "La idea está anclada a un prompt configurado para esta marca.",
                    "The idea is anchored to a prompt configured for this brand.",
                ),
                "prompt_excerpt": (p_text or "")[:160],
            },
            {
                "source": "ahrefs",
                "kind": "organic_keyword",
                "summary": _pl(
                    f"Keyword de muestra en el conjunto orgánico analizado para {domain}.",
                    f"Sample keyword from the organic set analyzed for {domain}.",
                ),
                "keyword": kw,
                "metric_name": "domain_rating_context",
                "metric_value": ahrefs_dr if ahrefs_dr is not None else "n/d",
            },
            {
                "source": "inventory",
                "kind": "cluster_gap",
                "summary": _pl(
                    "El plan mezcla canales para reducir solapamiento con URLs ya publicadas.",
                    "The plan mixes channels to reduce overlap with URLs already published.",
                ),
                "related_urls": [],
            },
        ]
        if channel == "reddit" and th:
            evid.append(
                {
                    "source": "dataforseo_serp",
                    "kind": "reddit_thread_result",
                    "summary": _pl(
                        "Hilo indexado en Google (resultado orgánico) acotado a reddit.com, verificado con Reddit JSON (fecha, estado abierto y engagement).",
                        "Thread indexed in Google (organic result) on reddit.com, verified with Reddit JSON (date, open status, and engagement).",
                    ),
                    "result_url": th["url"],
                    "result_title": (th.get("title") or "")[:280],
                    "snippet": (th.get("snippet") or "")[:400],
                    "serp_keyword": (th.get("serp_keyword") or "")[:500],
                }
            )

        idea = {
            "idea_id": f"demo-{idx}",
            "order": idx,
            "channel": channel,
            "title": title,
            "subtitle": subtitle[:320],
            "objective": objective,
            "format": fmt,
            "priority_score": max(42.0, 96.0 - (idx - 1) * 5.5),
            "effort": "M" if channel in ("youtube", "owned_blog") else "S",
            "justification": j_base,
            "evidence": evid,
            "linked_prompt_ids": [p_id],
            "suggested_kpis": suggested_kpis,
        }
        if hint:
            idea["target_surface_hint"] = hint[:200]
        if channel == "reddit" and paste_comment:
            paste_comment = sanitize_reddit_suggested_comment(
                paste_comment,
                domain=domain,
                commercial_name=(brand_display_name or "").strip(),
            )
            idea["suggested_comment"] = paste_comment[:1200]
        if channel == "reddit" and th:
            tu = (th.get("url") or "").strip()
            if tu:
                idea["thread_url"] = tu
        ideas.append(idea)

    plan: Dict[str, Any] = {
        "schema_version": _SCHEMA_VERSION,
        "plan_id": plan_id,
        "brand": {
            "domain": domain,
            "display_name": (brand_display_name or "").strip() or None,
            "locale": (brand_locale or "").strip() or None,
        },
        "generated_at": now,
        "inventory": {
            "source": inventory_source,
            "urls_considered_count": inventory_urls_count,
            "notes": inventory_notes[:800],
        },
        "user_prompts_snapshot": snapshot,
        "ideas": ideas,
        "reddit_serp": {
            "configured": bool(dfs.configured()),
            "error": (reddit_fetch_err or "")
            if reddit_fetch_err
            else ("" if len(reddit_threads) >= 4 else "Se encontraron menos de 4 hilos únicos con /comments/."),
            "after_date": reddit_after,
            "threads_returned": len(reddit_threads),
        },
    }
    plan["brand"] = {k: v for k, v in plan["brand"].items() if v is not None}
    return plan
