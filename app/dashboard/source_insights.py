"""
Métricas por fuente: clave de página (para contar usos), tipo de URL y relevancia vía OpenAI.
"""
from __future__ import annotations

import json
import logging
import os
from collections import defaultdict
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard.scan_api_costs import record_openai_chat_response

logger = logging.getLogger(__name__)

_BATCH = 12

UGC_HINTS = (
    "reddit.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "youtube.com",
    "quora.com",
    "medium.com",
)
REFERENCE_HINTS = (
    "wikipedia.org",
    "wikidata.org",
    "britannica.com",
)
# Medios, comparadores y directorios (G2, TechRadar, etc.) — no "other"
EDITORIAL_HINTS = (
    "g2.com",
    "capterra.com",
    "trustpilot.",
    "getapp.com",
    "softwareadvice.com",
    "producthunt.com",
    "gartner.com",
    "peerinsights.",
    "reviews.io",
    "techradar.com",
    "cnet.com",
    "techcrunch.com",
    "theverge.com",
    "wired.com",
    "forbes.com",
    "bbc.co",
    "bbc.com",
    "cnn.com",
    "nytimes.com",
    "reuters.com",
    "bloomberg.com",
    "infobae.com",
    "lanacion.com",
    "clarin.com",
    "ambito.com",
    "elpais.com",
    "milenio.com",
    "eleconomista.",
    "expansion.com",
    "businessinsider.com",
    "zdnet.com",
    "pcmag.com",
    "tomsguide.com",
    "digitaltrends.com",
)


def normalize_page_key(url: str) -> str:
    """Host + path sin query/fragment, minúsculas, sin www., para agrupar la misma página."""
    u = (url or "").strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    try:
        p = urlparse(u)
        host = (p.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = (p.path or "").rstrip("/")
        return f"{host}{path}".lower()
    except Exception:
        return (url or "").strip().lower()[:240]


def page_display_primary(url: str) -> str:
    """Texto corto: dominio + ruta al inicio de la fila."""
    u = (url or "").strip()
    if not u:
        return "—"
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    try:
        p = urlparse(u)
        host = (p.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = (p.path or "")[:120]
        q = f"{host}{path}" if path else host
        return q or (url[:120] if url else "—")
    except Exception:
        return (url[:120] if url else "—")


def _host(url: str) -> str:
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    try:
        h = (urlparse(u).netloc or "").lower()
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def is_youtube_source(*, url: str = "", label: str = "", host: str = "") -> bool:
    """True si la URL, el host o el título/nombre mencionan YouTube."""
    h = (host or _host(url)).lower()
    blob = f"{h} {(url or '').lower()} {(label or '').lower()}"
    return "youtube" in blob or "youtu.be" in blob


def heuristic_url_category(
    url: str, competitor_domains: List[str], brand_domain: str = ""
) -> str:
    host = _host(url)
    if is_youtube_source(url=url, host=host):
        return "ugc"
    if not host:
        return "other"
    bd = (brand_domain or "").strip().lower().replace("www.", "")
    if bd and (host == bd or host.endswith("." + bd)):
        return "own_brand"
    h = host
    for d in competitor_domains or []:
        dd = (d or "").strip().lower().replace("www.", "")
        if dd and (h == dd or h.endswith("." + dd)):
            return "corporate"
    for hint in UGC_HINTS:
        if hint in h:
            return "ugc"
    for hint in REFERENCE_HINTS:
        if hint in h:
            return "reference"
    for hint in EDITORIAL_HINTS:
        if hint in h:
            return "editorial"
    return "other"


def page_use_counts_for_prompt(raw_rows, prompt_id: str) -> Dict[str, int]:
    counts: Dict[str, int] = defaultdict(int)
    for r in raw_rows:
        sr = getattr(r, "scan_result", None)
        if not sr or sr.prompt_id != prompt_id:
            continue
        src_list = r.sources if isinstance(r.sources, list) else []
        for s in src_list:
            if not isinstance(s, dict):
                continue
            pk = normalize_page_key(s.get("url") or "")
            if pk:
                counts[pk] += 1
    return dict(counts)


def domain_citation_counts_for_prompt(raw_rows, prompt_id: str) -> Tuple[Dict[str, int], int]:
    """
    Por prompt: conteo de citas por dominio (host sin www) y total de citas en esa respuesta.
    Cada entrada en sources cuenta como una cita.
    """
    counts: Dict[str, int] = defaultdict(int)
    total = 0
    for r in raw_rows:
        sr = getattr(r, "scan_result", None)
        if not sr or sr.prompt_id != prompt_id:
            continue
        src_list = r.sources if isinstance(r.sources, list) else []
        for s in src_list:
            if not isinstance(s, dict):
                continue
            total += 1
            dom = _host(s.get("url") or "")
            if dom:
                counts[dom] += 1
    return dict(counts), total


def citation_counts_global(raw_rows) -> Tuple[Dict[str, int], Dict[str, int], int]:
    """
    Todo el scan: conteo de citas por page_key, por dominio y total.
    Cada entrada en sources de cada RawResponse cuenta como una cita.
    """
    by_page: Dict[str, int] = defaultdict(int)
    by_domain: Dict[str, int] = defaultdict(int)
    total = 0
    for r in raw_rows:
        src_list = r.sources if isinstance(r.sources, list) else []
        for s in src_list:
            if not isinstance(s, dict):
                continue
            total += 1
            url = (s.get("url") or "").strip()
            pk = normalize_page_key(url)
            if pk:
                by_page[pk] += 1
            dom = _host(url)
            if dom:
                by_domain[dom] += 1
    return dict(by_page), dict(by_domain), total


def citation_share_pct(count: int, total: int) -> float:
    """% de citas: count ÷ total × 100, 0–100, una decimal. Sin boost ni mínimo artificial."""
    if total <= 0 or count <= 0:
        return 0.0
    return round(min(100.0, (count / total) * 100.0), 1)


def domain_relevance_vs_leader_pct(domain_cites: int, max_domain_cites: int) -> float:
    """
    Relevancia de dominio en la vista agrupada: citas del dominio ÷ citas del dominio líder × 100.
    Escala 0–100, monótona con el volumen de citas y legible (el líder = 100%).
    """
    return citation_share_pct(int(domain_cites or 0), int(max_domain_cites or 0))


def page_relevance_within_domain_pct(page_cites: int, domain_cites: int) -> float:
    """% de las citas del dominio que corresponden a esta URL (página)."""
    return citation_share_pct(int(page_cites or 0), int(domain_cites or 0))


def domain_relevance_share_for_prompt(raw_rows, prompt_id: str) -> Dict[str, float]:
    """
    Por prompt: % de citas del prompt que van a cada dominio.
    (citas al dominio ÷ total de citas en esa respuesta) × 100.
    """
    counts, total = domain_citation_counts_for_prompt(raw_rows, prompt_id)
    if total <= 0:
        return {}
    return {d: citation_share_pct(counts[d], total) for d in counts}


def _batch_openai_categories(
    prompt_text: str,
    brand_url: str,
    competitor_domains: List[str],
    batch: List[Tuple[str, str, str, str, str]],
) -> Dict[str, Dict[str, Any]]:
    """
    batch: (stable_key, url, label, description, excerpt)
    Solo clasificación de URL; la relevancia numérica sale de share-of-voice por dominio (sources_panel).
    """
    from app.setup.ai_logic import _client

    bd_dom = domain_from_brand_url(brand_url or "")

    comp_str = (
        ", ".join([d for d in (competitor_domains or []) if (d or "").strip()][:12]) or "ninguno indicado"
    )
    lines = []
    for i, (sk, url, label, desc, excerpt) in enumerate(batch, start=1):
        lines.append(
            f'[{i}] key="{sk}"\n'
            f"URL: {(url or '')[:420]}\n"
            f"Título: {(label or '')[:240]}\n"
            f"Descripción: {(desc or '')[:320]}\n"
            f"Fragmento respuesta LLM: {(excerpt or '')[:500]}\n"
        )
    body = "\n".join(lines)
    user_prompt = f"""Contexto del prompt del usuario (intención de búsqueda):
{(prompt_text or '')[:1200]}

Marca / sitio del usuario (referencia): {(brand_url or '')[:300]}
Dominios competidores conocidos: {comp_str}

Para cada fuente numerada [1], [2], ... evaluá category: exactamente una de estas etiquetas:
   - "ugc" = foros, redes sociales, comunidad (ej. Reddit, LinkedIn posts, Twitter/X)
   - "corporate" = sitio de empresa del sector o competidor comercial / marca producto
   - "reference" = enciclopedia o definición neutral (Wikipedia, Wikidata, etc.)
   - "editorial" = medios de noticias, blogs editoriales, comparadores y listados (G2, Capterra, TechRadar, Forbes, etc.)
   - "other" = resto que no encaje claramente

Respondé SOLO JSON válido, sin markdown. Formato:
{{"1": {{"category": "reference"}}, "2": {{"category": "ugc"}}, ...}}
usando el número [N] de cada bloque. La key del JSON interno debe ser string numérica "1", "2", ...

Fuentes:

{body}"""

    out: Dict[str, Dict[str, Any]] = {}
    try:
        response = _client().chat.completions.create(
            model="gpt-6-luna",
            messages=[{"role": "user", "content": user_prompt}],
            **openai_chat_sampling_kwargs(0.15, model="gpt-6-luna"),
        )
        record_openai_chat_response(response)
        raw = (response.choices[0].message.content or "").strip()
        if raw.startswith("```"):
            lines_raw = raw.split("\n")
            if lines_raw[0].startswith("```"):
                lines_raw = lines_raw[1:]
            if lines_raw and lines_raw[-1].strip() == "```":
                lines_raw = lines_raw[:-1]
            raw = "\n".join(lines_raw)
        data = json.loads(raw)
        if not isinstance(data, dict):
            data = {}
        allowed = {"ugc", "corporate", "reference", "editorial", "other"}
        for j, (sk, url, label, desc, excerpt) in enumerate(batch):
            cell = data.get(str(j + 1), data.get(j + 1))
            h_cat = heuristic_url_category(url, competitor_domains, bd_dom)
            if is_youtube_source(url=url, label=label):
                cat = "ugc"
            else:
                cat = h_cat
                if isinstance(cell, dict) and h_cat != "own_brand":
                    c = (cell.get("category") or "").strip().lower()
                    if c in allowed:
                        cat = c
            out[sk] = {"url_category": cat}
    except Exception as e:
        logger.warning("OpenAI source category batch failed: %s", e)
        for sk, url, label, desc, excerpt in batch:
            out[sk] = {"url_category": heuristic_url_category(url, competitor_domains, bd_dom)}
    return out


def build_insights_map_for_prompt(
    prompt_text: str,
    brand_url: str,
    competitor_domains: List[str],
    items: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """
    items: stable_key, url, label, description, excerpt
    Devuelve solo url_category por fuente (relevancia numérica = share-of-voice en sources_panel).
    """
    if not items:
        return {}
    brand_dom = domain_from_brand_url(brand_url or "")
    if not (os.getenv("OPENAI_API_KEY") or "").strip():
        out: Dict[str, Dict[str, Any]] = {}
        for it in items:
            url = it.get("url") or ""
            label = it.get("label") or ""
            if is_youtube_source(url=url, label=label):
                cat = "ugc"
            else:
                cat = heuristic_url_category(url, competitor_domains, brand_dom)
            out[it["stable_key"]] = {"url_category": cat}
        return out

    batches: List[List[Tuple[str, str, str, str, str]]] = []
    cur: List[Tuple[str, str, str, str, str]] = []
    for it in items:
        cur.append(
            (
                it["stable_key"],
                it.get("url") or "",
                it.get("label") or "",
                it.get("description") or "",
                it.get("excerpt") or "",
            )
        )
        if len(cur) >= _BATCH:
            batches.append(cur)
            cur = []
    if cur:
        batches.append(cur)
    merged: Dict[str, Dict[str, Any]] = {}
    for b in batches:
        merged.update(_batch_openai_categories(prompt_text, brand_url, competitor_domains, b))
    return merged
