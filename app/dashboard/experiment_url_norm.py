"""
Normalización de URLs para experimentos (citas ChatGPT / SERP).

Guarda siempre URL cruda + normalizada. La normalizada:
- fuerza https
- lower host, quita www.
- quita trailing slash del path
- elimina query params de tracking (utm_*, fbclid, gclid, etc.)
"""
from __future__ import annotations

from typing import Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_TRACKING_QUERY_PREFIXES = ("utm_",)
_TRACKING_QUERY_KEYS = frozenset(
    {
        "fbclid",
        "gclid",
        "gbraid",
        "wbraid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "yclid",
        "twclid",
        "igshid",
        "si",
        "ref",
        "ref_src",
        "source",
        "campaign",
        "medium",
        "content",
        "term",
        "ncid",
        "srsltid",
    }
)


def hostname_from_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw.lstrip("/")
    try:
        host = (urlparse(raw).hostname or "").lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _drop_tracking_query(query: str) -> str:
    if not query:
        return ""
    kept = []
    for k, v in parse_qsl(query, keep_blank_values=True):
        lk = (k or "").lower()
        if lk in _TRACKING_QUERY_KEYS:
            continue
        if any(lk.startswith(p) for p in _TRACKING_QUERY_PREFIXES):
            continue
        kept.append((k, v))
    return urlencode(kept, doseq=True)


def normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw.lstrip("/")
    try:
        p = urlparse(raw)
    except Exception:
        return raw
    scheme = "https"
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return ""
    path = (p.path or "").rstrip("/") or ""
    query = _drop_tracking_query(p.query or "")
    # Conservar puerto no estándar si viene
    netloc = host
    if p.port and p.port not in (80, 443):
        netloc = f"{host}:{p.port}"
    return urlunparse((scheme, netloc, path, "", query, ""))


def url_match_key(url: str) -> str:
    """Clave estructural host+path (sin query) para overlap / dedupe."""
    norm = normalize_url(url)
    if not norm:
        return ""
    try:
        p = urlparse(norm)
        host = (p.hostname or "").lower()
        path = (p.path or "").rstrip("/").lower()
        return f"{host}{path}"
    except Exception:
        return norm.lower()


def split_raw_normalized(url: str) -> Tuple[str, str, str]:
    """(raw, normalized, domain)."""
    raw = (url or "").strip()
    return raw, normalize_url(raw), hostname_from_url(raw)


def domains_match(a: Optional[str], b: Optional[str]) -> bool:
    da = hostname_from_url(a or "") if "://" in (a or "") else (a or "").strip().lower().removeprefix("www.")
    db = hostname_from_url(b or "") if "://" in (b or "") else (b or "").strip().lower().removeprefix("www.")
    if not da or not db:
        return False
    return da == db or da.endswith("." + db) or db.endswith("." + da)
