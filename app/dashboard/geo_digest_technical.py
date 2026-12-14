"""
Checks técnicos extra para el Digest GEO (además de sitemap / robots / bots IA / H1 / medición):

- snippet_directives: robots meta / X-Robots-Tag con nosnippet o max-snippet:0 → las IAs no pueden citar.
- indexability: noindex (meta o header), Disallow: / para todos o Googlebot, canonical a otro dominio.
- http_errors: muestra de URLs del sitemap con 4xx/5xx (los bots de IA no pueden entrar).
- ssr_content: el contenido clave está en el HTML crudo (no solo renderizado por JavaScript).
- structured_data: JSON-LD (schema.org) en la home.
- internal_linking: enlaces internos en la home (clusters de temas).

Todo con fetch liviano y sin DataForSEO; cada check usa el mismo formato `_mk` de geo_recommendations.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx

logger = logging.getLogger(__name__)

EXTENDED_TECHNICAL_ORDER: Tuple[str, ...] = (
    "snippet_directives",
    "indexability",
    "http_errors",
    "ssr_content",
    "structured_data",
    "internal_linking",
)

HTTP_SAMPLE_SIZE = 8
SSR_WORDS_PASS = 250
SSR_WORDS_WARN = 80
INTERNAL_LINKS_PASS = 20
INTERNAL_LINKS_WARN = 8

_UA = "CreceRankBot/1.0 (GEO audit)"
_META_ROBOTS_RE = re.compile(
    r'<meta[^>]+name=["\'](?:robots|googlebot|bingbot)["\'][^>]*content=["\']([^"\']*)["\']|'
    r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*name=["\'](?:robots|googlebot|bingbot)["\']',
    re.I,
)
_CANONICAL_RE = re.compile(r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']|<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\']canonical["\']', re.I)
_HREF_RE = re.compile(r'<a\b[^>]*\bhref=["\']([^"\'#]+)', re.I)
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)


def _mk(id_: str, title: str, relevance: int, status: str, summary: str, detail: str = "", sources: Optional[List[str]] = None) -> Dict[str, Any]:
    from app.dashboard.geo_recommendations import _mk as mk

    return mk(id_, title, relevance, status, summary, detail, sources, category="technical")


def _host(url: str) -> str:
    try:
        h = (urlparse(url).netloc or "").lower().split(":")[0]
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def fetch_status(url: str, timeout: float = 10.0) -> Tuple[int, Dict[str, str]]:
    """Estado HTTP + headers (HEAD, GET si HEAD no está permitido)."""
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": _UA}) as client:
            r = client.head(url)
            if r.status_code in (405, 403, 501) or r.status_code >= 500:
                r = client.get(url)
            return r.status_code, {k.lower(): v for k, v in r.headers.items()}
    except Exception as e:
        logger.debug("fetch_status %s: %s", url, e)
        return 0, {}


# ---------------------------------------------------------------------------
# Analizadores puros (testeables sin red)
# ---------------------------------------------------------------------------


def robots_meta_directives(html: str, x_robots_tag: str = "") -> List[str]:
    out: List[str] = []
    for m in _META_ROBOTS_RE.finditer(html or ""):
        raw = m.group(1) or m.group(2) or ""
        out.extend(d.strip().lower() for d in raw.split(",") if d.strip())
    out.extend(d.strip().lower() for d in (x_robots_tag or "").split(",") if d.strip())
    return out


def analyze_snippets(html: str, x_robots_tag: str = "") -> Dict[str, Any]:
    directives = robots_meta_directives(html, x_robots_tag)
    nosnippet = "nosnippet" in directives
    max0 = any(re.fullmatch(r"max-snippet:\s*0", d) for d in directives)
    data_nosnippet = len(re.findall(r"\bdata-nosnippet\b", html or "", re.I))
    return {"nosnippet": nosnippet, "max_snippet_zero": max0, "data_nosnippet_count": data_nosnippet, "directives": directives}


def analyze_indexability(html: str, robots_txt: str, x_robots_tag: str, site_url: str) -> Dict[str, Any]:
    directives = robots_meta_directives(html, x_robots_tag)
    noindex = "noindex" in directives or "none" in directives
    disallow_all = False
    ua_current: List[str] = []
    for line in (robots_txt or "").splitlines():
        s = line.split("#", 1)[0].strip()
        if not s:
            continue
        k, _, v = s.partition(":")
        k, v = k.strip().lower(), v.strip()
        if k == "user-agent":
            ua_current.append(v.lower())
        elif k == "disallow" and v == "/" and any(u in ("*", "googlebot", "bingbot") for u in ua_current):
            disallow_all = True
        elif k not in ("disallow", "allow", "crawl-delay"):
            ua_current = []
    canonical = ""
    m = _CANONICAL_RE.search(html or "")
    if m:
        canonical = (m.group(1) or m.group(2) or "").strip()
    canonical_other_host = bool(canonical and _host(canonical) and _host(canonical) != _host(site_url))
    return {"noindex": noindex, "disallow_all": disallow_all, "canonical": canonical, "canonical_other_host": canonical_other_host}


def visible_words(html: str) -> int:
    h = re.sub(r"<(script|style|noscript|svg|template)\b.*?</\1>", " ", html or "", flags=re.I | re.DOTALL)
    h = re.sub(r"<!--.*?-->", " ", h, flags=re.DOTALL)
    h = re.sub(r"<[^>]+>", " ", h)
    text = unescape(h)
    return len([w for w in re.split(r"\s+", text) if len(w) > 1])


def analyze_ssr(html: str) -> Dict[str, Any]:
    words = visible_words(html)
    low = (html or "").lower()
    spa_shell = bool(re.search(r'<div[^>]+id=["\'](root|app|__next|__nuxt)["\'][^>]*>\s*</div>', low)) and words < SSR_WORDS_WARN
    return {"words": words, "spa_shell": spa_shell}


def analyze_internal_links(html: str, site_url: str) -> Dict[str, Any]:
    host = _host(site_url)
    internal, external = set(), set()
    for m in _HREF_RE.finditer(html or ""):
        href = (m.group(1) or "").strip()
        if not href or href.lower().startswith(("mailto:", "tel:", "javascript:")):
            continue
        absu = urljoin(site_url, href)
        h = _host(absu)
        if not h:
            continue
        path = urlparse(absu).path or "/"
        if h == host:
            internal.add(path.rstrip("/") or "/")
        else:
            external.add(h)
    return {"internal_unique": len(internal), "external_domains": len(external), "has_nav": "<nav" in (html or "").lower()}


def analyze_structured_data(html: str) -> Dict[str, Any]:
    from app.dashboard.geo_recommendations import _collect_types, _parse_ld_json_blocks

    blocks = _parse_ld_json_blocks(html or "")
    types: List[str] = []
    for b in blocks:
        _collect_types(b, types)
    microdata = bool(re.search(r"\bitemtype=", html or "", re.I))
    uniq = sorted({t for t in types if t})
    return {"ld_blocks": len(blocks), "types": uniq[:8], "microdata": microdata}


def sitemap_child_sitemaps(sitemap_xml: str, *, site_url: str, limit: int = 2) -> List[str]:
    """Si es un <sitemapindex>, las URLs de los sub-sitemaps (mismo host)."""
    low = (sitemap_xml or "")[:2000].lower()
    if "<sitemapindex" not in low:
        return []
    host = _host(site_url)
    out = [unescape(u.strip()) for u in _LOC_RE.findall(sitemap_xml or "")]
    return [u for u in out if _host(u) == host][:limit]


def _fetch_text(url: str) -> Tuple[int, str]:
    from app.dashboard.geo_recommendations import _fetch_url_text

    return _fetch_url_text(url)


def sitemap_sample_urls(sitemap_xml: str, *, site_url: str, limit: int = HTTP_SAMPLE_SIZE) -> List[str]:
    """URLs de página del sitemap (no sub-sitemaps), mismo host, repartidas a lo largo del archivo."""
    host = _host(site_url)
    locs = [unescape(u.strip()) for u in _LOC_RE.findall(sitemap_xml or "")]
    pages = [u for u in locs if _host(u) == host and not u.lower().endswith((".xml", ".xml.gz"))]
    if not pages:
        return []
    if len(pages) <= limit:
        return pages
    step = len(pages) / float(limit)
    return [pages[int(i * step)] for i in range(limit)]


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def build_snippet_check(html: str, x_robots_tag: str, *, home_ok: bool) -> Dict[str, Any]:
    if not home_ok:
        return _mk("snippet_directives", "Citas permitidas (nosnippet)", 84, "unknown", "No pudimos descargar la home; no se pudo verificar.")
    a = analyze_snippets(html, x_robots_tag)
    if a["nosnippet"] or a["max_snippet_zero"]:
        st = "fail"
        summary = "La home lleva nosnippet / max-snippet:0: Google y las IAs que usan su índice no pueden mostrar ni citar fragmentos."
    elif a["data_nosnippet_count"] >= 3:
        st = "warn"
        summary = f"{a['data_nosnippet_count']} bloques con data-nosnippet: esas partes no pueden citarse. Úsalo solo en textos que de verdad quieras ocultar."
    else:
        st = "pass"
        summary = "Sin nosnippet ni max-snippet:0: los fragmentos de tu contenido se pueden citar."
    return _mk("snippet_directives", "Citas permitidas (nosnippet)", 84, st, summary, "Meta robots/googlebot y header X-Robots-Tag de la home.", ["http"])


def build_indexability_check(html: str, robots_txt: str, x_robots_tag: str, *, site_url: str, home_ok: bool) -> Dict[str, Any]:
    if not home_ok:
        return _mk("indexability", "Indexable en Google y Bing", 88, "unknown", "No pudimos descargar la home; no se pudo verificar.")
    a = analyze_indexability(html, robots_txt, x_robots_tag, site_url)
    problems = []
    if a["noindex"]:
        problems.append("la home tiene noindex")
    if a["disallow_all"]:
        problems.append("robots.txt bloquea todo el sitio (Disallow: /)")
    if a["canonical_other_host"]:
        problems.append(f"el canonical apunta a otro dominio ({_host(a['canonical'])})")
    if problems:
        st = "fail"
        summary = "No indexable: " + "; ".join(problems) + ". Sin índice en Google/Bing, ChatGPT, Perplexity y AI Overviews no te encuentran."
    else:
        st = "pass"
        summary = "Indexable: sin noindex, sin Disallow: / y canonical correcto."
    return _mk("indexability", "Indexable en Google y Bing", 88, st, summary, "Meta robots, X-Robots-Tag, robots.txt y canonical de la home.", ["http"])


def build_http_errors_check(sample: List[Tuple[str, int]], *, home_status: int) -> Dict[str, Any]:
    errors = [(u, s) for u, s in sample if s >= 400 or s == 0]
    total = len(sample)
    if home_status >= 400 or home_status == 0:
        st = "fail"
        summary = f"La home responde HTTP {home_status or 'sin respuesta'}: los bots de IA no pueden entrar."
    elif total == 0:
        st = "pass" if home_status == 200 else "unknown"
        summary = "Home OK (200). Sin sitemap con URLs no pudimos muestrear más páginas."
    elif not errors:
        st = "pass"
        summary = f"Home y {total} páginas del sitemap responden bien (sin 4xx/5xx)."
    else:
        st = "fail" if len(errors) >= 2 else "warn"
        sample_txt = ", ".join(f"{urlparse(u).path or '/'} ({s or 'sin respuesta'})" for u, s in errors[:3])
        summary = f"{len(errors)} de {total} páginas del sitemap responden con error: {sample_txt}. Arréglalas o quítalas del sitemap."
    return _mk("http_errors", "Páginas sin errores 4xx/5xx", 86, st, summary, "Muestra de URLs del sitemap con HEAD/GET.", [u for u, _ in errors[:5]] or ["http"])


def build_ssr_check(html: str, *, home_ok: bool) -> Dict[str, Any]:
    if not home_ok:
        return _mk("ssr_content", "Contenido visible en el HTML", 83, "unknown", "No pudimos descargar la home; no se pudo verificar.")
    a = analyze_ssr(html)
    w = a["words"]
    if a["spa_shell"] or w < SSR_WORDS_WARN:
        st = "fail"
        summary = f"El HTML crudo de la home tiene solo ~{w} palabras: el contenido se pinta con JavaScript y la mayoría de los bots de IA no lo ven."
    elif w < SSR_WORDS_PASS:
        st = "warn"
        summary = f"~{w} palabras en el HTML crudo: poco texto sin JavaScript. Asegúrate de que el contenido clave venga renderizado desde el servidor."
    else:
        st = "pass"
        summary = f"~{w} palabras en el HTML crudo: el contenido clave se lee sin ejecutar JavaScript."
    return _mk("ssr_content", "Contenido visible en el HTML", 83, st, summary, "Texto visible en el HTML de la home sin ejecutar scripts.", ["http"])


def build_structured_data_check(html: str, *, home_ok: bool) -> Dict[str, Any]:
    if not home_ok:
        return _mk("structured_data", "Datos estructurados (schema)", 80, "unknown", "No pudimos descargar la home; no se pudo verificar.")
    a = analyze_structured_data(html)
    if a["ld_blocks"]:
        st = "pass"
        types = ", ".join(a["types"][:4]) if a["types"] else "sin @type"
        summary = f"JSON-LD presente ({types}): tu contenido es legible para máquinas."
    elif a["microdata"]:
        st = "warn"
        summary = "Solo microdatos (itemtype), sin JSON-LD. Añade JSON-LD de Organization/WebSite y del contenido principal."
    else:
        st = "fail"
        summary = "Sin datos estructurados: añade JSON-LD (Organization, WebSite, Product/Service, FAQPage, Article) para que las IAs entiendan qué es cada cosa."
    return _mk("structured_data", "Datos estructurados (schema)", 80, st, summary, "JSON-LD / microdatos en la home.", ["http"])


def build_internal_linking_check(html: str, *, site_url: str, home_ok: bool) -> Dict[str, Any]:
    if not home_ok:
        return _mk("internal_linking", "Enlaces internos", 78, "unknown", "No pudimos descargar la home; no se pudo verificar.")
    a = analyze_internal_links(html, site_url)
    n = a["internal_unique"]
    if n >= INTERNAL_LINKS_PASS:
        st = "pass"
        summary = f"{n} enlaces internos únicos en la home: los bots pueden recorrer tus temas."
    elif n >= INTERNAL_LINKS_WARN:
        st = "warn"
        summary = f"Solo {n} enlaces internos únicos en la home. Enlaza desde la home a cada tema/servicio principal y entre artículos relacionados."
    else:
        st = "fail"
        summary = f"Solo {n} enlaces internos en la home: los bots no descubren el resto del sitio. Añade navegación y enlaces entre páginas del mismo tema."
    return _mk("internal_linking", "Enlaces internos", 78, st, summary, "Enlaces <a href> a tu propio dominio en la home.", ["http"])


def build_extended_technical_checks(
    *,
    site_url: str,
    home_status: int,
    home_html: str,
    home_ok: bool,
    robots_txt: str,
    sitemap_xml: str,
    fetch_status_fn=fetch_status,
    fetch_text_fn=_fetch_text,
) -> List[Dict[str, Any]]:
    """
    Ejecuta los checks extra. Red: HEAD a la home (headers) + hasta HTTP_SAMPLE_SIZE URLs del sitemap
    (si el sitemap es un índice, se bajan hasta 2 sub-sitemaps para muestrear páginas).
    """
    x_robots = ""
    sample: List[Tuple[str, int]] = []
    urls: List[str] = []
    if home_ok:
        urls = sitemap_sample_urls(sitemap_xml, site_url=site_url)
        if not urls:
            per_child = max(1, HTTP_SAMPLE_SIZE // 2)
            for child in sitemap_child_sitemaps(sitemap_xml, site_url=site_url):
                st, body = fetch_text_fn(child)
                if st == 200:
                    urls.extend(sitemap_sample_urls(body, site_url=site_url, limit=per_child))
            urls = list(dict.fromkeys(urls))[:HTTP_SAMPLE_SIZE]
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fetch_status_fn, site_url): "__home__"}
        for u in urls:
            futs[ex.submit(fetch_status_fn, u)] = u
        for fut in as_completed(futs):
            key = futs[fut]
            try:
                status, headers = fut.result()
            except Exception as e:  # pragma: no cover - red
                logger.debug("extended technical %s: %s", key, e)
                status, headers = 0, {}
            if key == "__home__":
                x_robots = headers.get("x-robots-tag", "") if home_ok else ""
            else:
                sample.append((key, status))
    sample.sort(key=lambda t: urls.index(t[0]) if t[0] in urls else 99)
    return [
        build_snippet_check(home_html, x_robots, home_ok=home_ok),
        build_indexability_check(home_html, robots_txt, x_robots, site_url=site_url, home_ok=home_ok),
        build_http_errors_check(sample, home_status=home_status),
        build_ssr_check(home_html, home_ok=home_ok),
        build_structured_data_check(home_html, home_ok=home_ok),
        build_internal_linking_check(home_html, site_url=site_url, home_ok=home_ok),
    ]
