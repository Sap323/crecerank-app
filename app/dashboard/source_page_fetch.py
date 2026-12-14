"""
Descarga ligera del HTML de una URL citada y extracción de texto plano para analizar
si la marca aparece en el contenido de la fuente (no solo en metadatos de la cita).
"""
from __future__ import annotations

import logging
import os
import re
import json
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from functools import lru_cache
from typing import Any, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_UA = (
    "Mozilla/5.0 (compatible; CreceRank/1.0; +https://crecerank.com) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_MAX_BYTES = int(os.getenv("CITATION_PAGE_MAX_BYTES", "2000000"))
_TIMEOUT = float(os.getenv("CITATION_PAGE_FETCH_TIMEOUT", "12"))
_MAX_TEXT_CHARS = int(os.getenv("CITATION_PAGE_MAX_TEXT_CHARS", "16000"))
_PUBLICATION_META_NAMES = {
    "article:published_time",
    "article:published",
    "og:published_time",
    "datepublished",
    "date",
    "publishdate",
    "publish_date",
    "publication_date",
    "sailthru.date",
}

# Reddit sirve el hilo (post + comentarios) vía JSON; el HTML suele no incluir hilos completos.
_REDDIT_JSON_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 CreceRank/1.0"
)


def _is_reddit_thread_url(url: str) -> bool:
    """URLs de publicación /r/.../comments/... donde importan comentarios para la marca."""
    try:
        p = urlparse((url or "").strip())
        host = (p.netloc or "").lower()
        if "reddit.com" not in host:
            return False
        return "/comments/" in (p.path or "").lower()
    except Exception:
        return False


def _reddit_thread_json_url(url: str) -> str:
    """Anexa .json al path (sin query) para la API pública de Reddit."""
    u = (url or "").strip()
    if not u:
        return ""
    u = u.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if u.lower().endswith(".json"):
        return u
    return f"{u}.json"


def _walk_reddit_json_for_text(node: Any, parts: List[str]) -> None:
    """Recolecta título, selftext del post y todos los body de comentarios (t1)."""
    if isinstance(node, dict):
        name = node.get("name") or ""
        if isinstance(node.get("body"), str):
            b = node["body"].strip()
            if b and b not in ("[deleted]", "[removed]"):
                parts.append(b)
        st = node.get("selftext")
        if isinstance(st, str) and st.strip() and st not in ("[deleted]", "[removed]"):
            parts.append(st.strip())
        if isinstance(node.get("title"), str) and str(name).startswith("t3_"):
            t = node["title"].strip()
            if t:
                parts.append(t)
        for v in node.values():
            _walk_reddit_json_for_text(v, parts)
    elif isinstance(node, list):
        for item in node:
            _walk_reddit_json_for_text(item, parts)


def _fetch_reddit_thread_text_via_json(url: str) -> str:
    """
    Texto del hilo incluyendo comentarios (donde suele aparecer la variación de marca en Reddit).
    Vacío si no es Reddit, falla la red o el JSON no es válido.
    """
    if not _is_reddit_thread_url(url):
        return ""
    ju = _reddit_thread_json_url(url)
    if not ju.startswith(("http://", "https://")):
        return ""
    try:
        with httpx.Client(
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={
                "User-Agent": _REDDIT_JSON_UA,
                "Accept": "application/json",
            },
        ) as client:
            r = client.get(ju)
            if r.status_code >= 400:
                return ""
            data = r.json()
    except Exception as e:
        logger.debug("reddit thread .json fetch failed %s: %s", ju[:140], e)
        return ""
    parts: List[str] = []
    _walk_reddit_json_for_text(data, parts)
    text = " ".join(parts)
    s = re.sub(r"\s+", " ", text).strip()
    if not s:
        return ""
    return s[:_MAX_TEXT_CHARS] if len(s) > _MAX_TEXT_CHARS else s


def normalize_published_at(value: Any) -> Optional[str]:
    """Normaliza una fecha explícita de publicación; no infiere fechas desde la URL."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 10_000_000_000:
            timestamp /= 1000
        try:
            return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()
        except (ValueError, OSError, OverflowError):
            return None
    raw = str(value).strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            datetime.strptime(raw, "%Y-%m-%d")
            return raw
        except ValueError:
            return None
    candidate = raw.replace("Z", "+00:00") if raw.endswith(("Z", "z")) else raw
    try:
        return datetime.fromisoformat(candidate).isoformat()
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(raw).isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def _html_attrs(tag: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for match in re.finditer(
        r"""([:\w.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""",
        tag,
        flags=re.IGNORECASE,
    ):
        attrs[match.group(1).lower()] = unescape(
            next((part for part in match.groups()[1:] if part is not None), "")
        ).strip()
    return attrs


def _walk_json_dates(value: Any) -> Optional[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() == "datepublished":
                normalized = normalize_published_at(item)
                if normalized:
                    return normalized
        for item in value.values():
            found = _walk_json_dates(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _walk_json_dates(item)
            if found:
                return found
    return None


def extract_published_at_from_html(html: str) -> Optional[str]:
    """Extrae solo metadatos que declaran de forma explícita una fecha de publicación."""
    if not html:
        return None
    for tag in re.findall(r"<meta\b[^>]*>", html, flags=re.IGNORECASE):
        attrs = _html_attrs(tag)
        name = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        if name in _PUBLICATION_META_NAMES:
            normalized = normalize_published_at(attrs.get("content"))
            if normalized:
                return normalized
    scripts = re.findall(
        r"<script\b[^>]*type\s*=\s*[\"']application/ld\+json[^>]*>(.*?)</script>",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    for script in scripts:
        try:
            found = _walk_json_dates(json.loads(unescape(script).strip()))
        except (json.JSONDecodeError, TypeError):
            continue
        if found:
            return found
    return None


@lru_cache(maxsize=4096)
def fetch_page_published_at(url: str) -> Optional[str]:
    """Obtiene una fecha declarada por la página o la API pública de Reddit."""
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        return None
    if _is_reddit_thread_url(u):
        try:
            with httpx.Client(
                timeout=_TIMEOUT,
                follow_redirects=True,
                headers={"User-Agent": _REDDIT_JSON_UA, "Accept": "application/json"},
            ) as client:
                response = client.get(_reddit_thread_json_url(u))
                if response.status_code < 400:
                    post = response.json()[0]["data"]["children"][0]["data"]
                    normalized = normalize_published_at(post.get("created_utc"))
                    if normalized:
                        return normalized
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            pass
    try:
        with httpx.Client(
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": _DEFAULT_UA, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"},
        ) as client:
            with client.stream("GET", u) as response:
                if response.status_code >= 400:
                    return None
                buf = bytearray()
                for chunk in response.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) >= _MAX_BYTES:
                        break
        return extract_published_at_from_html(bytes(buf).decode("utf-8", errors="replace"))
    except Exception as exc:
        logger.debug("fetch_page_published_at failed for %s: %s", u[:120], exc)
        return None


def fetch_reddit_thread_text_for_plan(url: str, *, max_chars: int = 4000) -> str:
    """
    Texto plano del hilo (post + comentarios vía .json) para prompts del plan de contenidos.
    Recorte acotado para tokens; cadena vacía si falla.
    """
    raw = _fetch_reddit_thread_text_via_json(url)
    if not raw:
        return ""
    mc = max(800, min(int(max_chars or 4000), _MAX_TEXT_CHARS))
    return raw[:mc] + ("…" if len(raw) > mc else "")


@lru_cache(maxsize=4096)
def _probe_http_status(url: str) -> Optional[int]:
    u = (url or "").strip()
    if not u or not u.startswith(("http://", "https://")):
        return None
    try:
        with httpx.Client(
            timeout=min(_TIMEOUT, 8.0),
            follow_redirects=True,
            headers={"User-Agent": _DEFAULT_UA, "Accept": "*/*"},
        ) as client:
            r = client.head(u)
            if r.status_code in (405, 501):
                r = client.get(u)
            return int(r.status_code)
    except Exception:
        return None


def is_url_not_404(url: str) -> bool:
    """
    True si la URL no está claramente caída.
    Solo excluye cuando hay confirmación explícita de 404/410.
    """
    status = _probe_http_status((url or "").strip())
    if status in (404, 410):
        return False
    return True


_BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
_LOGIN_WALL_HOSTS = (
    "linkedin.com",
    "instagram.com",
    "facebook.com",
    "fb.com",
    "x.com",
    "twitter.com",
    "threads.net",
    "tiktok.com",
)
_WALL_MARKERS = (
    "join linkedin",
    "sign in",
    "iniciar sesión",
    "inicia sesión",
    "authwall",
    "agree & join",
    "new to linkedin",
    "log in to facebook",
    "log into facebook",
    "log in to instagram",
    "login to x",
    "sign up for twitter",
    "join twitter",
)
_CHALLENGE_MARKERS = (
    "sgcaptcha",
    "just a moment",
    "verify you are human",
    "enable javascript and cookies",
    "attention required",
    "cf-browser-verification",
)
_META_DESC_RE = re.compile(
    r"<meta\b[^>]*(?:property|name)=[\"'](?:og:description|twitter:description|description)[\"'][^>]*>",
    re.I,
)
_CONTENT_OPEN_RE = re.compile(r"\bcontent=(['\"])", re.I)


class CitationReading:
    """Texto que sí se pudo leer, o readable=False cuando solo llegó un muro de login."""

    __slots__ = ("text", "readable")

    def __init__(self, text: str, readable: bool) -> None:
        self.text = text or ""
        self.readable = bool(readable) and bool((text or "").strip())


def _url_host(url: str) -> str:
    host = (urlparse((url or "").strip()).hostname or "").lower()
    if host.startswith("www."):
        return host[4:]
    return host


def is_login_wall_host(url: str) -> bool:
    host = _url_host(url)
    return any(host == name or host.endswith("." + name) for name in _LOGIN_WALL_HOSTS)


def looks_like_login_wall(text: str) -> bool:
    low = (text or "").lower()
    if not low.strip():
        return True
    hits = sum(1 for marker in _WALL_MARKERS if marker in low)
    if hits and len(low) < 2500:
        return True
    return hits >= 2


def looks_like_challenge(text: str) -> bool:
    low = (text or "")[:4000].lower()
    return any(marker in low for marker in _CHALLENGE_MARKERS)


def extract_public_description(html: str) -> str:
    """og:description y similares: LinkedIn suele dejar ahí el texto del post."""
    parts: List[str] = []
    seen = set()
    for tag in _META_DESC_RE.findall(html or ""):
        opened = _CONTENT_OPEN_RE.search(tag)
        if not opened:
            continue
        quote = opened.group(1)
        start = opened.end()
        end = tag.find(quote, start)
        if end < 0:
            continue
        value = unescape(tag[start:end]).strip()
        key = value.lower()
        if value and key not in seen:
            seen.add(key)
            parts.append(value)
    return " ".join(parts)[:_MAX_TEXT_CHARS]


def reading_from_html(url: str, html: str, status: int) -> CitationReading:
    if status >= 400 or not (html or "").strip():
        return CitationReading("", False)
    meta = extract_public_description(html)
    body = _strip_html_to_text(html)
    if is_login_wall_host(url):
        meta_ok = bool(meta) and not looks_like_login_wall(meta) and len(meta) >= 40
        body_ok = bool(body) and not looks_like_login_wall(body) and len(body) >= 80
        if not meta_ok and not body_ok:
            return CitationReading("", False)
        chunks = [part for part, ok in ((meta, meta_ok), (body, body_ok)) if ok]
        return CitationReading("\n".join(chunks)[:_MAX_TEXT_CHARS], True)
    if looks_like_challenge(body) or looks_like_challenge(meta):
        return CitationReading("", False)
    text = body or meta
    if len((text or "").strip()) < 80:
        return CitationReading("", False)
    return CitationReading(text, True)


def _fetch_html(url: str, *, browser: bool) -> Tuple[int, str]:
    headers = {
        "User-Agent": _BROWSER_UA if browser else _DEFAULT_UA,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es,en;q=0.8",
    }
    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=True, headers=headers) as client:
            with client.stream("GET", url) as resp:
                if resp.status_code >= 400:
                    return int(resp.status_code), ""
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) >= _MAX_BYTES:
                        break
                return int(resp.status_code), bytes(buf).decode("utf-8", errors="replace")
    except Exception as e:
        logger.debug("citation html fetch failed %s: %s", url[:120], e)
        return 0, ""


def fetch_citation_reading(url: str) -> CitationReading:
    """
    Lectura para «Tu marca».
    Artículos: un GET directo. Redes con login: la descripción pública, no el muro.
    No llama a DataForSEO.
    """
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        return CitationReading("", False)
    if os.getenv("CITATION_REDDIT_JSON", "1").strip().lower() not in ("0", "false", "no"):
        reddit = _fetch_reddit_thread_text_via_json(u)
        if (reddit or "").strip():
            return CitationReading(reddit, True)
    status, html = _fetch_html(u, browser=is_login_wall_host(u))
    reading = reading_from_html(u, html, status)
    if reading.readable or is_login_wall_host(u):
        return reading
    status2, html2 = _fetch_html(u, browser=True)
    reading2 = reading_from_html(u, html2, status2)
    return reading2 if reading2.readable else reading


def fetch_page_text_for_citation(url: str) -> str:
    """
    Texto de la página para análisis de marca: primero DataForSEO content_parsing (crawler),
    si hay credenciales y no está desactivado; si no, GET directo + strip HTML.

    Reddit: si es un hilo /comments/..., intentamos primero la API .json del mismo hilo para
    incluir comentarios (el HTML a menudo no los trae todos); si falla, seguimos con el flujo normal.
    """
    if os.getenv("CITATION_REDDIT_JSON", "1").strip().lower() not in ("0", "false", "no"):
        rt = _fetch_reddit_thread_text_via_json(url)
        if (rt or "").strip():
            return rt

    use_dfs = (os.getenv("CITATION_USE_DATAFORSEO", "1").strip().lower() not in ("0", "false", "no"))
    if use_dfs:
        try:
            from app.dashboard.dataforseo_client import configured as dfs_configured
            from app.dashboard.dataforseo_client import fetch_page_text_content_parsing_live

            if dfs_configured():
                t = fetch_page_text_content_parsing_live(url)
                if (t or "").strip():
                    return t[:_MAX_TEXT_CHARS] if len(t) > _MAX_TEXT_CHARS else t
        except Exception as e:
            logger.debug("DataForSEO content_parsing skipped: %s", e)
    return fetch_page_text(url)


def _strip_html_to_text(html: str) -> str:
    if not html:
        return ""
    s = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    s = re.sub(r"<[^>]+>", " ", s)
    s = unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:_MAX_TEXT_CHARS]


def fetch_page_text(url: str) -> str:
    """
    GET del recurso y texto visible aproximado. Cadena vacía si falla (timeout, bloqueo, no HTML).
    """
    u = (url or "").strip()
    if not u or not u.startswith(("http://", "https://")):
        return ""
    try:
        with httpx.Client(
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": _DEFAULT_UA, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"},
        ) as client:
            with client.stream("GET", u) as resp:
                if resp.status_code >= 400:
                    return ""
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) >= _MAX_BYTES:
                        break
                raw = bytes(buf).decode("utf-8", errors="replace")
                if not raw.strip():
                    return ""
                return _strip_html_to_text(raw)
    except Exception as e:
        logger.debug("fetch_page_text failed for %s: %s", u[:120], e)
        return ""
