"""
Validación de URL de marca: dominio propio, no redes/plataformas bloqueadas, sitio accesible.
"""
from __future__ import annotations

import re
import socket
from typing import Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.setup.brand_url_norm import normalized_brand_url_key

_BLOCKED_HOSTS = frozenset(
    {
        "instagram.com",
        "instagr.am",
        "youtube.com",
        "youtu.be",
        "netlify.app",
        "netlify.com",
    }
)

_BLOCKED_SUFFIXES = (
    ".instagram.com",
    ".youtube.com",
    ".youtu.be",
    ".netlify.app",
)

_BLOCKED_RAW_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"instagram\.com|instagr\.am", re.I), "instagram"),
    (re.compile(r"youtube\.com|youtu\.be", re.I), "youtube"),
    (re.compile(r"netlify\.app|netlify\.com", re.I), "netlify"),
)

_USER_AGENT = "Mozilla/5.0 (compatible; CreceRank/1.0; +https://crecerank.com)"
_DEFAULT_TIMEOUT = 6.0


def _blocked_kind_message(kind: str) -> str:
    if kind == "instagram":
        return (
            "No aceptamos perfiles de Instagram. "
            "Ingresa la URL de tu sitio web propio."
        )
    if kind == "youtube":
        return (
            "No aceptamos canales de YouTube. "
            "Ingresa la URL de tu sitio web propio."
        )
    return (
        "No aceptamos sitios alojados en Netlify. "
        "Usa el dominio propio de tu marca."
    )


def blocked_domain_in_raw_url(url: str) -> Optional[str]:
    """Detecta dominios bloqueados aunque la URL esté mal formada (ej. https://https://…)."""
    blob = (url or "").strip()
    if not blob:
        return None
    for pattern, kind in _BLOCKED_RAW_PATTERNS:
        if pattern.search(blob):
            return _blocked_kind_message(kind)
    return None


def _normalize_fetch_url(url: str) -> str:
    u = (url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        u = "https://" + u
    return u


def blocked_brand_host_reason(host: str) -> Optional[str]:
    """Devuelve mensaje de error si el host está bloqueado; si no, None."""
    h = (host or "").strip().lower()
    if h.startswith("www."):
        h = h[4:]
    if not h:
        return "URL inválida."
    if h in _BLOCKED_HOSTS:
        if "instagram" in h or h == "instagr.am":
            return _blocked_kind_message("instagram")
        if "youtube" in h or h == "youtu.be":
            return _blocked_kind_message("youtube")
        return _blocked_kind_message("netlify")
    for suffix in _BLOCKED_SUFFIXES:
        if h.endswith(suffix):
            if "instagram" in suffix:
                return _blocked_kind_message("instagram")
            if "youtube" in suffix or "youtu.be" in suffix:
                return _blocked_kind_message("youtube")
            return _blocked_kind_message("netlify")
    return None


def _host_from_url(url: str) -> str:
    host = urlparse(url).netloc or urlparse(url).path.split("/")[0]
    host = (host or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _http_responded(url: str, *, timeout: float) -> bool:
    """
    True si el servidor respondió HTTP (aunque sea 403/503 por WAF o captcha).
    Muchos sitios bloquean bots del datacenter pero siguen siendo URLs válidas.
    """
    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    }
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for method in ("GET", "HEAD"):
                try:
                    r = client.request(method, url, headers=headers)
                    if 100 <= r.status_code < 600:
                        return True
                except httpx.HTTPError:
                    continue
    except Exception:
        pass
    return False


def _host_tcp_reachable(host: str, *, timeout: float) -> bool:
    if not host:
        return False
    try:
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    try:
        with socket.create_connection((host, 443), timeout=timeout):
            return True
    except OSError:
        return False


def _site_reachable(url: str, *, timeout: float = _DEFAULT_TIMEOUT) -> bool:
    if _http_responded(url, timeout=timeout):
        return True

    host = _host_from_url(url)
    tcp_timeout = min(timeout, 4.0)
    if _host_tcp_reachable(host, timeout=tcp_timeout):
        return True

    www_host = f"www.{host}" if host and not host.startswith("www.") else ""
    if www_host and _http_responded(f"https://{www_host}", timeout=timeout):
        return True
    if www_host and _host_tcp_reachable(www_host, timeout=tcp_timeout):
        return True

    return False


def validate_brand_url(url: str, *, timeout: float = _DEFAULT_TIMEOUT) -> Tuple[bool, str]:
    """
    Valida URL de marca para setup/análisis.
    Devuelve (True, "") si es válida; (False, mensaje) si no.
    """
    u = (url or "").strip()
    if not u or u in ("https://", "http://"):
        return False, "Completa la URL de la marca."
    if not normalized_brand_url_key(u):
        return False, "URL inválida."

    blocked_raw = blocked_domain_in_raw_url(u)
    if blocked_raw:
        return False, blocked_raw

    fetch_url = _normalize_fetch_url(u)
    try:
        host = urlparse(fetch_url).netloc or urlparse(fetch_url).path.split("/")[0]
    except Exception:
        return False, "URL inválida."

    blocked = blocked_brand_host_reason(host)
    if blocked:
        return False, blocked

    if not _site_reachable(fetch_url, timeout=timeout):
        return (
            False,
            "No pudimos acceder a ese sitio. Verificá que la URL sea correcta y que la web esté online.",
        )

    return True, ""
