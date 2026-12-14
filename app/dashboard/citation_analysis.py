"""
Si cada fuente citada nombra a la marca, leyendo el texto de la página.
No confundir con brand_mentioned en la respuesta completa del LLM.
"""
from __future__ import annotations

import hashlib
import logging
import os
from typing import Any, Dict, List, Optional

from app.dashboard.analytics import _literal_brand_appears_in_text

logger = logging.getLogger(__name__)


def citation_stable_key(url: Optional[str], label: Optional[str]) -> str:
    u = (url or "").strip().lower()
    lab = (label or "").strip().lower()
    return f"{u}|{lab}"


def _keys_hash(keys: List[str]) -> str:
    return hashlib.sha256("|".join(sorted(keys)).encode("utf-8")).hexdigest()[:40]


def sources_panel_cache_fingerprint(
    *,
    source_stable_keys: List[str],
    country_iso: str,
    brand_domain: str,
    variations: List[str],
    scan_summary: Any,
    prompt_ids_in_scan: List[str],
    logic_version: str = "sources_panel_v15",
) -> str:
    """
    Huella para invalidar sources_analysis_cache del scan cuando cambian citas, país, dominio de marca,
    variaciones, prompts presentes en el scan o lista de competidores en summary.
    """
    ckh = _keys_hash(sorted(source_stable_keys))
    vars_part = "|".join(sorted((v or "").strip().lower() for v in variations if (v or "").strip()))
    pid_part = "|".join(sorted(prompt_ids_in_scan))
    comp_part = ""
    if isinstance(scan_summary, dict):
        comps = scan_summary.get("competitors")
        if isinstance(comps, list):
            parts: List[str] = []
            for c in comps:
                if isinstance(c, dict):
                    parts.append(
                        f"{(c.get('name') or '').strip().lower()}|{(c.get('domain') or '').strip().lower()}"
                    )
            comp_part = "|".join(sorted(parts))
    raw = (
        f"{ckh}|{(country_iso or '').strip().upper()}|{(brand_domain or '').strip().lower()}|"
        f"{vars_part}|{pid_part}|{comp_part}|{logic_version}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _literal_match_on_page_text(page_text: str, variations: List[str]) -> bool:
    """Misma regla que las respuestas LLM: variaciones compuestas = frase exacta (may/min irrelevantes)."""
    return _literal_brand_appears_in_text(page_text or "", variations)


def _literal_match_citation_fallback(
    variations: List[str],
    url: str,
    label: str,
    description: str,
    page_text: str,
) -> bool:
    """
    Respaldo cuando el HTML descargado es corto o vacío: misma regla literal sobre URL + metadatos + texto disponible.
    (_literal_brand_appears_in_text ya normaliza y quita ruido de URLs antes de comparar.)
    """
    parts = [url or "", label or "", description or "", page_text or ""]
    combined = "\n".join(p for p in parts if (p or "").strip())
    return _literal_brand_appears_in_text(combined, variations)


def _citation_url_is_brand_domain(page_url: str, brand_url: str) -> bool:
    """True si la URL citada es del mismo sitio que la marca (dominio o subdominio)."""
    from app.dashboard.ahrefs_client import domain_from_brand_url
    from app.dashboard.source_insights import _host

    bd = domain_from_brand_url(brand_url or "")
    ph = _host(page_url or "")
    if not bd or not ph:
        return False
    return ph == bd or ph.endswith("." + bd)


def _prefetch_page_readings(items: List[Dict[str, Any]]):
    """Un GET por URL única (en paralelo). Desactivar con CITATION_FETCH_PAGE_CONTENT=0."""
    from app.dashboard.source_page_fetch import CitationReading, fetch_citation_reading

    if os.getenv("CITATION_FETCH_PAGE_CONTENT", "1").strip().lower() in ("0", "false", "no"):
        return {}
    from concurrent.futures import ThreadPoolExecutor, as_completed

    urls = sorted({(it.get("url") or "").strip() for it in items if (it.get("url") or "").strip()})
    if not urls:
        return {}
    out = {}
    try:
        configured = int(os.getenv("CITATION_FETCH_WORKERS", "3") or "3")
    except (TypeError, ValueError):
        configured = 3
    max_workers = max(1, min(4, configured, len(urls)))
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(fetch_citation_reading, u): u for u in urls}
        for fut in as_completed(futs):
            u = futs[fut]
            try:
                out[u] = fut.result()
            except Exception:
                out[u] = CitationReading("", False)
    return out


def stored_brand_mention(value: Any) -> Optional[bool]:
    """true/false del mapa guardado. null significa que la página no se pudo leer."""
    if value is None:
        return None
    if isinstance(value, str) and value.strip().lower() in ("", "unknown", "unverified", "null", "none"):
        return None
    return bool(value)


def merge_brand_mention(current: Optional[bool], new: Optional[bool]) -> Optional[bool]:
    if current is True or new is True:
        return True
    if current is False or new is False:
        return False
    return None


def mention_for_citation(
    variations: List[str],
    url: str,
    label: str,
    description: str,
    reading,
    brand_url: str = "",
) -> Optional[bool]:
    """
    Sí/No solo si leímos la página. None = sin verificar (muro de login o descarga vacía).
    """
    if _citation_url_is_brand_domain(url, brand_url):
        return True
    text = (getattr(reading, "text", "") or "").strip()
    readable = bool(getattr(reading, "readable", False)) and bool(text)
    if not readable:
        return None
    if _literal_match_on_page_text(text, variations):
        return True
    min_chars = int(os.getenv("CITATION_PAGE_MIN_CHARS_STRICT", "180"))
    if len(text) >= min_chars:
        return False
    if _literal_match_citation_fallback(variations, url, label, description, text):
        return True
    if len(text) >= 80:
        return False
    return None


def _citation_map_keys_hash(keys: List[str], brand_url: str = "") -> str:
    """Incluye versión de lógica y dominio de marca para invalidar caché al cambiar reglas o URL de marca."""
    from app.dashboard.ahrefs_client import domain_from_brand_url

    bd = domain_from_brand_url(brand_url or "")
    return _keys_hash(sorted(keys) + [bd, "citation_page_content_v7_unverified"])


def build_citation_brand_map(
    variations: List[str],
    items: List[Dict[str, Any]],
    brand_url: str = "",
) -> Dict[str, Optional[bool]]:
    """
    items: dicts con stable_key, url, label, description.
    True/False si se leyó la página. None si no se pudo leer (muro de login o descarga vacía).
    """
    from app.dashboard.source_page_fetch import CitationReading

    if not items:
        return {}
    readings = _prefetch_page_readings(items)
    out: Dict[str, Optional[bool]] = {}
    for it in items:
        url = (it.get("url") or "").strip()
        reading = readings.get(url) if readings else None
        if reading is None:
            reading = CitationReading("", False)
        out[it["stable_key"]] = mention_for_citation(
            variations,
            url,
            it.get("label") or "",
            it.get("description") or "",
            reading,
            brand_url,
        )
    return out


def read_cached_citation_map(
    scan,
    unique_items: List[Dict[str, Any]],
    brand_url: str = "",
) -> Optional[Dict[str, Optional[bool]]]:
    """Devuelve el mapa persistido si coincide con las citas actuales. None = sin verificar."""
    if not unique_items:
        return {}
    keys = sorted({it["stable_key"] for it in unique_items})
    h = _citation_map_keys_hash(keys, brand_url)
    cached = scan.citation_brand_map if isinstance(getattr(scan, "citation_brand_map", None), dict) else None
    if cached and cached.get("keys_hash") == h and isinstance(cached.get("map"), dict):
        return {str(k): stored_brand_mention(v) for k, v in cached["map"].items()}
    return None


def get_or_build_citation_map_for_scan(
    db,
    scan,
    brand_variations: List[str],
    unique_items: List[Dict[str, Any]],
    brand_url: str = "",
) -> Dict[str, Optional[bool]]:
    """unique_items must include stable_key, url, label, description, excerpt."""
    cached_map = read_cached_citation_map(scan, unique_items, brand_url)
    if cached_map is not None:
        return cached_map
    keys = sorted({it["stable_key"] for it in unique_items})
    h = _citation_map_keys_hash(keys, brand_url)
    m = build_citation_brand_map(brand_variations, unique_items, brand_url)
    scan.citation_brand_map = {"keys_hash": h, "map": m}
    db.commit()
    db.refresh(scan)
    return m
