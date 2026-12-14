"""Empresas citadas en una respuesta: mapa y sources primero, luego listas del texto."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from app.corpus.textutil import normalize_match

_SKIP_HOST_SUFFIXES = (
    "wikipedia.org",
    "youtube.com",
    "youtu.be",
    "reddit.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "linkedin.com",
    "tiktok.com",
    "google.com",
    "google.es",
    "goo.gl",
    "tripadvisor.com",
    "yelp.com",
    "amazon.com",
    "amazon.es",
    "mercadolibre.com",
    "mercadolibre.com.mx",
)

_BOLD = re.compile(r"(?:^|\n)\s*(?:\d+[\.\)]\s*|[-*]\s+)?\*\*([^*]{2,80})\*\*")
_NUMBERED = re.compile(r"(?:^|\n)\s*\d+[\.\)]\s+([^\n]{2,80})")


def _host(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    host = (urlparse(raw).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _is_directory(host: str) -> bool:
    if not host:
        return False
    for skip in _SKIP_HOST_SUFFIXES:
        if host == skip or host.endswith("." + skip):
            return True
    return False


def domain_of(url: str) -> str:
    host = _host(url)
    if not host or "." not in host or _is_directory(host):
        return ""
    return host


def _name_from_mapping(item: Dict[str, Any]) -> str:
    for key in ("name", "title", "label", "businessName", "business_name"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _url_from_mapping(item: Dict[str, Any]) -> str:
    for key in ("website", "url", "link", "uri", "sourceUrl"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _walk_named(node: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(node, dict):
        if _name_from_mapping(node):
            yield node
        for value in node.values():
            if isinstance(value, (dict, list)):
                yield from _walk_named(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_named(item)


def _add(
    found: List[dict],
    seen: set,
    nombre: str,
    dominio: str,
) -> None:
    clean = re.sub(r"\s+", " ", (nombre or "").strip(" \t-–—:"))
    if len(clean) < 2 or len(clean) > 120:
        return
    if clean.lower() in {"aquí", "aqui", "más información", "mas informacion", "fuente"}:
        return
    norm = normalize_match(clean)
    if len(norm) < 2:
        return
    if norm in seen:
        if dominio:
            for row in found:
                if row["nombre_norm"] == norm and not row["dominio"]:
                    row["dominio"] = dominio
        return
    seen.add(norm)
    found.append(
        {
            "nombre": clean,
            "nombre_norm": norm,
            "dominio": dominio or "",
            "posicion": len(found) + 1,
        }
    )


def extract_empresas(
    *,
    text: str,
    sources: Optional[list],
    extracts: Optional[dict],
) -> List[dict]:
    found: List[dict] = []
    seen: set = set()
    structured: List[Dict[str, Any]] = []
    if isinstance(extracts, dict):
        for key in ("map", "places", "hotels", "inlineProducts", "shopping"):
            structured.extend(list(_walk_named(extracts.get(key))))
    if isinstance(sources, list):
        for source in sources:
            if isinstance(source, dict):
                structured.append(source)
    for item in structured:
        url = _url_from_mapping(item)
        if url and _is_directory(_host(url)):
            continue
        _add(found, seen, _name_from_mapping(item), domain_of(url))
    body = text or ""
    for match in _BOLD.finditer(body):
        _add(found, seen, match.group(1), "")
    for match in _NUMBERED.finditer(body):
        line = re.sub(r"\*+", "", match.group(1))
        line = re.split(r"\s+[-—–:]\s+|\s+es\s+", line, maxsplit=1)[0]
        if len(line.split()) > 5:
            continue
        _add(found, seen, line.strip(), "")
    return found
