"""
Checks de credibilidad (E-E-A-T) para el Digest GEO: sitio + artículos del blog.

Sitio:
- about_page: página “Sobre nosotros” enlazada desde la home (o en rutas habituales).
- privacy_page: política de privacidad.

Blog (muestra de hasta BLOG_SAMPLE artículos recientes: sitemap, sub-sitemaps de posts, o RSS de la home):
- blog_authors: autor visible (byline, rel=author, schema Article.author).
- blog_toc: índice / tabla de contenidos con anclas.
- blog_tldr: resumen al inicio (TL;DR, En resumen, Puntos clave…).
- blog_faq: bloque de preguntas frecuentes (FAQPage o heading).
- blog_headings: un solo H1, ≥2 H2, sin saltos de nivel (H1→H3), sin headings vacíos.
- blog_urls: URL limpia (minúsculas, guiones, sin query ni caracteres raros).
- blog_speed: tiempo de respuesta del HTML (desde el servidor; aproximación, no Lighthouse).

Si no hay artículos (ni sitemap ni RSS), los checks de blog se generan igual como fail: no tener blog es algo a arreglar.
"""
from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx

logger = logging.getLogger(__name__)

CREDIBILITY_ORDER: Tuple[str, ...] = (
    "about_page",
    "privacy_page",
    "blog_presence",
    "blog_authors",
    "blog_toc",
    "blog_tldr",
    "blog_faq",
    "blog_headings",
    "blog_urls",
    "blog_speed",
)
CREDIBILITY_CHECKS = frozenset(CREDIBILITY_ORDER)
BLOG_SAMPLE = 3
SPEED_PASS_S = 1.5
SPEED_WARN_S = 3.0

_UA = "CreceRankBot/1.0 (GEO audit)"
_ABOUT_PATHS = ("/sobre-nosotros", "/nosotros", "/quienes-somos", "/about", "/about-us", "/empresa", "/equipo", "/team", "/es/sobre-nosotros", "/es/nosotros")
_PRIVACY_PATHS = ("/privacidad", "/politica-de-privacidad", "/privacy", "/privacy-policy", "/legal/privacidad", "/es/privacidad", "/politica-privacidad")
_ABOUT_LINK = re.compile(r"(sobre[-_ ]nosotros|quienes[-_ ]somos|qui[eé]nes[-_ ]somos|about|nosotros|empresa|equipo|team|our[-_ ]story)", re.I)
_PRIVACY_LINK = re.compile(r"(privacidad|privacy)", re.I)
_BLOG_PATH = re.compile(r"/(blog|blogs|articulos|artículos|articles|post|posts|noticias|news|recursos|resources|guias|guías|guide|guides|academy|insights)(/|$)", re.I)
_HREF_RE = re.compile(r'<a\b([^>]*)\bhref=["\']([^"\'#]+)["\']([^>]*)>(.*?)</a>', re.I | re.DOTALL)
_HEADING_RE = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1>", re.I | re.DOTALL)
_URL_ENTRY_RE = re.compile(r"<url>(.*?)</url>", re.I | re.DOTALL)
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
_LASTMOD_RE = re.compile(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", re.I)
_TOC_LABEL = re.compile(r"(índice|indice|tabla de contenidos?|table of contents|contenido del art[ií]culo|in this article|en este art[ií]culo|qu[eé] vas a leer|what you.ll learn)", re.I)
_TLDR_LABEL = re.compile(r"\b(tl;?\s?dr|en resumen|resumen r[aá]pido|resumen ejecutivo|resumen|puntos clave|lo esencial|key takeaways|summary|in short)\b", re.I)
_FAQ_LABEL = re.compile(r"(preguntas frecuentes|faqs?\b|preguntas y respuestas|dudas frecuentes)", re.I)
_AUTHOR_MARK = re.compile(r'(rel=["\']author["\']|itemprop=["\']author["\']|class=["\'][^"\']*\b(author|autor|byline|post-author|entry-author)\b[^"\']*["\']|"author"\s*:\s*\{)', re.I)
_AUTHOR_TEXT = re.compile(r"\b(por|by|escrito por|autor[a]?|written by)\b\s*:?\s*[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)?", re.M)
_CLEAN_SLUG = re.compile(r"^[a-z0-9\-/\.]+$")


def _mk(id_: str, title: str, relevance: int, status: str, summary: str, detail: str = "", sources: Optional[List[str]] = None) -> Dict[str, Any]:
    from app.dashboard.geo_recommendations import _mk as mk

    return mk(id_, title, relevance, status, summary, detail, sources, category="content")


def _host(url: str) -> str:
    try:
        h = (urlparse(url).netloc or "").lower().split(":")[0]
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def _strip(html: str) -> str:
    h = re.sub(r"<(script|style|noscript|svg|template)\b.*?</\1>", " ", html or "", flags=re.I | re.DOTALL)
    h = re.sub(r"<[^>]+>", " ", h)
    return re.sub(r"\s+", " ", unescape(h)).strip()


def fetch_timed(url: str, timeout: float = 15.0) -> Dict[str, Any]:
    """{status, html, elapsed_s, bytes}. GET con UA bot y redirects."""
    t0 = time.monotonic()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": _UA}) as client:
            r = client.get(url)
            return {"status": r.status_code, "html": (r.text or "")[:800_000], "elapsed_s": time.monotonic() - t0, "bytes": len(r.content or b"")}
    except Exception as e:
        logger.debug("fetch_timed %s: %s", url, e)
        return {"status": 0, "html": "", "elapsed_s": time.monotonic() - t0, "bytes": 0}


# ---------------------------------------------------------------------------
# Descubrimiento
# ---------------------------------------------------------------------------


def find_linked_page(home_html: str, *, site_url: str, link_re: re.Pattern, fallback_paths: Tuple[str, ...]) -> Tuple[str, str]:
    """(url, how) — how = 'link' si está enlazada desde la home, 'probe' si hay que probar rutas, '' si nada."""
    host = _host(site_url)
    for m in _HREF_RE.finditer(home_html or ""):
        href = (m.group(2) or "").strip()
        anchor = _strip(m.group(4) or "")
        absu = urljoin(site_url, href)
        if _host(absu) != host:
            continue
        path = urlparse(absu).path or "/"
        if path == "/":
            continue
        if link_re.search(anchor) or link_re.search(path):
            return absu, "link"
    return "", "probe"


_POSTISH_SITEMAP = re.compile(r"(post|blog|article|articulo|news|noticia)", re.I)
_FEED_TYPE = re.compile(r"""type=["']application/(?:rss|atom)\+xml""", re.I)
_HREF_ATTR = re.compile(r"""href=["']([^"']+)["']""", re.I)
_RSS_ITEM = re.compile(r"<item\b[^>]*>(.*?)</item>", re.I | re.DOTALL)
_ATOM_ENTRY = re.compile(r"<entry\b[^>]*>(.*?)</entry>", re.I | re.DOTALL)
_RSS_LINK = re.compile(r"""<link\b[^>]*>([^<]+)</link>|<link\b[^>]*href=["']([^"']+)["']""", re.I)
_FEED_FALLBACK_PATHS = ("/feed/", "/en/feed/", "/es/feed/")
_BLOG_ARTICLE_CHECK_META: Tuple[Tuple[str, str, int], ...] = (
    ("blog_authors", "Autor visible en los artículos", 84),
    ("blog_toc", "Índice del artículo", 70),
    ("blog_tldr", "Resumen al inicio (TL;DR)", 74),
    ("blog_faq", "Preguntas frecuentes (FAQ)", 76),
    ("blog_headings", "Jerarquía H1/H2/H3", 80),
    ("blog_urls", "URLs limpias", 66),
    ("blog_speed", "Velocidad de carga", 72),
)
_BLOG_CHECK_META: Tuple[Tuple[str, str, int], ...] = (
    ("blog_presence", "Blog con artículos", 86),
    *_BLOG_ARTICLE_CHECK_META,
)
_BLOG_LINK = re.compile(
    r"(blog|blogs|noticias|art[ií]culos|articles|recursos|resources|insights|gu[ií]as|guides|academy)",
    re.I,
)
_ARTICLE_HREF = re.compile(
    r'href=["\']([^"\'#]+/(?:blog|blogs|noticias|articulos|artículos|articles|recursos|insights|guias|guías|post|posts)/[^"\'#]+)["\']',
    re.I,
)


def blog_article_urls(sitemap_xml: str, *, site_url: str, limit: int = BLOG_SAMPLE, any_path: bool = False) -> List[str]:
    """
    Artículos del sitemap, los más recientes primero si hay <lastmod>.
    any_path=True: el sitemap es de posts (post-sitemap.xml de WordPress), así que cualquier URL con slug cuenta
    aunque no lleve /blog/ (muchos WP publican los posts en la raíz).
    """
    host = _host(site_url)
    entries: List[Tuple[str, str]] = []
    for block in _URL_ENTRY_RE.findall(sitemap_xml or ""):
        loc = _LOC_RE.search(block)
        if not loc:
            continue
        u = unescape(loc.group(1).strip())
        lm = _LASTMOD_RE.search(block)
        entries.append((u, lm.group(1) if lm else ""))
    if not entries:
        entries = [(unescape(u.strip()), "") for u in _LOC_RE.findall(sitemap_xml or "")]
    arts = [
        (u, lm)
        for u, lm in entries
        if _host(u) == host and not u.lower().endswith(".xml") and (any_path or _BLOG_PATH.search(urlparse(u).path or ""))
    ]
    # Excluir la portada del blog (/blog/ sin slug) y la home
    min_segs = 1 if any_path else 2
    arts = [(u, lm) for u, lm in arts if len([p for p in (urlparse(u).path or "").split("/") if p]) >= min_segs]
    arts.sort(key=lambda t: t[1], reverse=True)
    seen: List[str] = []
    for u, _ in arts:
        if u not in seen:
            seen.append(u)
        if len(seen) >= limit:
            break
    return seen


def blog_sitemaps_from_index(sitemap_xml: str, *, site_url: str) -> List[str]:
    """En un <sitemapindex>, los sub-sitemaps que parecen de posts/blog primero, luego el resto (máx. 3)."""
    low = (sitemap_xml or "")[:2000].lower()
    if "<sitemapindex" not in low:
        return []
    host = _host(site_url)
    locs = [unescape(u.strip()) for u in _LOC_RE.findall(sitemap_xml or "") if _host(unescape(u.strip())) == host]
    blogish = [u for u in locs if re.search(r"(post|blog|article|articulo|news|noticia)", u, re.I)]
    rest = [u for u in locs if u not in blogish]
    return (blogish + rest)[:3]


def feed_urls_from_home(home_html: str, *, site_url: str) -> List[str]:
    """Feeds RSS/Atom enlazados en la home (<link rel=alternate type=application/rss+xml>). Omite comments."""
    host = _host(site_url)
    out: List[str] = []
    for tag in re.findall(r"<link\b[^>]*>", home_html or "", flags=re.I):
        if not _FEED_TYPE.search(tag):
            continue
        href = _HREF_ATTR.search(tag)
        if not href:
            continue
        absu = urljoin(site_url, href.group(1).strip())
        if _host(absu) != host or re.search(r"comment", absu, re.I):
            continue
        out.append(absu)
    return list(dict.fromkeys(out))


def article_urls_from_rss(xml: str, *, site_url: str, limit: int = BLOG_SAMPLE) -> List[str]:
    """Links de <item>/<entry> del mismo host, con slug (no portada ni /feed/)."""
    host = _host(site_url)
    blocks = _RSS_ITEM.findall(xml or "") or _ATOM_ENTRY.findall(xml or "")
    seen: List[str] = []
    for block in blocks:
        m = _RSS_LINK.search(block)
        if not m:
            continue
        raw = (m.group(1) or m.group(2) or "").strip()
        if not raw:
            continue
        u = unescape(raw)
        if _host(u) != host:
            continue
        path = urlparse(u).path or "/"
        if re.search(r"/feed/?$|/comments?/", path, re.I):
            continue
        segs = [p for p in path.split("/") if p]
        if len(segs) < 2:
            continue
        if u not in seen:
            seen.append(u)
        if len(seen) >= limit:
            break
    return seen


def _missing_blog_checks() -> List[Dict[str, Any]]:
    summary = (
        "No encontramos artículos de blog en el sitemap ni en el RSS. "
        "Publica guías o casos que la IA pueda citar."
    )
    # Una sola falta clara: armar blog. Los checks de autor/FAQ no aplican sin artículos.
    return [
        _mk(
            "blog_presence",
            "Blog con artículos",
            86,
            "fail",
            summary,
            "Enlaza el blog desde la home y publica guías o casos propios.",
        )
    ]


def _nodata_blog_checks() -> List[Dict[str, Any]]:
    return [
        _mk("blog_presence", "Blog con artículos", 86, "unknown", "No data"),
        *[
            _mk(cid, title, rel, "unknown", "No data")
            for cid, title, rel in _BLOG_ARTICLE_CHECK_META
        ],
    ]


def article_urls_from_blog_index(html: str, *, site_url: str, limit: int = BLOG_SAMPLE) -> List[str]:
    """Enlaces a artículos desde una portada /blog/ enlazada en la home."""
    host = _host(site_url)
    out: List[str] = []
    for m in _ARTICLE_HREF.finditer(html or ""):
        raw = (m.group(1) or "").strip()
        if not raw:
            continue
        absu = urljoin(site_url, unescape(raw))
        if _host(absu) != host:
            continue
        path = urlparse(absu).path or "/"
        segs = [p for p in path.split("/") if p]
        # Portada /blog/ sin slug: no cuenta como artículo.
        if len(segs) < 2:
            continue
        if absu not in out:
            out.append(absu)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Analizadores de artículo (puros)
# ---------------------------------------------------------------------------


def article_body_html(html: str) -> str:
    """Zona del artículo: <article> (el más largo) o <main>; si no, todo hasta el <footer>. Evita contar headings de widgets/pie."""
    h = html or ""
    # <article> solo si es el cuerpo real (≥300 palabras); los temas tipo Elementor usan <article> para tarjetas de “relacionados”.
    arts = [b for b in re.findall(r"<article\b.*?</article>", h, flags=re.I | re.DOTALL) if len(_strip(b).split()) >= 300]
    if arts:
        return max(arts, key=len)
    m = re.search(r"<main\b.*?</main>", h, flags=re.I | re.DOTALL)
    if m:
        return m.group(0)
    cut = re.search(r"<footer\b", h, flags=re.I)
    return h[: cut.start()] if cut else h


def analyze_article(url: str, html: str) -> Dict[str, Any]:
    h = html or ""
    low = h.lower()
    body_html = article_body_html(h)
    # H1 se busca en toda la página (suele ir fuera de <article>); H2+ dentro del cuerpo del artículo.
    heads_all = [(int(lvl), _strip(txt)) for lvl, txt in _HEADING_RE.findall(h)]
    heads_body = [(int(lvl), _strip(txt)) for lvl, txt in _HEADING_RE.findall(body_html)]
    h1_all = [t for lvl, t in heads_all if lvl == 1]
    heads = ([(1, h1_all[0])] if h1_all and not any(l == 1 for l, _ in heads_body) else []) + [(l, t) for l, t in heads_body if l <= 4]
    h1 = [t for lvl, t in heads if lvl == 1]
    h2 = [t for lvl, t in heads if lvl == 2]
    empty = sum(1 for _, t in heads if not t)
    jumps = 0
    prev = 0
    for lvl, _ in heads:
        if prev and lvl > prev + 1:
            jumps += 1
        prev = lvl
    headings_ok = len(h1) == 1 and len(h2) >= 2 and jumps == 0 and empty == 0
    problems: List[str] = []
    if len(h1) != 1:
        problems.append(f"{len(h1)} H1")
    if len(h2) < 2:
        problems.append(f"{len(h2)} H2")
    if jumps:
        problems.append(f"{jumps} salto(s) de nivel")
    if empty:
        problems.append(f"{empty} heading(s) vacío(s)")

    body_text = _strip(h)
    top = body_text[:4000]
    anchors_in_page = len(set(re.findall(r'href=["\']#([^"\']+)["\']', h)))
    toc = bool(_TOC_LABEL.search(" ".join(t for _, t in heads)) or _TOC_LABEL.search(low[:60000])) or anchors_in_page >= 4
    tldr = bool(_TLDR_LABEL.search(" ".join(t for lvl, t in heads if lvl != 1)) or _TLDR_LABEL.search(top))
    faq = "faqpage" in low or bool(_FAQ_LABEL.search(" ".join(t for _, t in heads)))
    author = bool(_AUTHOR_MARK.search(h)) or bool(_AUTHOR_TEXT.search(top))

    path = urlparse(url).path or "/"
    query = bool(urlparse(url).query)
    slug = [p for p in path.split("/") if p][-1] if path.strip("/") else ""
    url_issues: List[str] = []
    if query:
        url_issues.append("parámetros (?)")
    if path != path.lower():
        url_issues.append("mayúsculas")
    if "_" in path:
        url_issues.append("guiones bajos")
    if "%" in path or not _CLEAN_SLUG.match(path.lower().replace("%", "x")):
        url_issues.append("caracteres codificados")
    if len(slug) > 90:
        url_issues.append(f"slug de {len(slug)} caracteres")
    if re.fullmatch(r"\d+", slug or ""):
        url_issues.append("solo un número como slug")
    return {
        "url": url,
        "h1_count": len(h1),
        "h2_count": len(h2),
        "heading_jumps": jumps,
        "empty_headings": empty,
        "headings_ok": headings_ok,
        "heading_problems": problems,
        "toc": toc,
        "tldr": tldr,
        "faq": faq,
        "author": author,
        "url_issues": url_issues,
        "url_ok": not url_issues,
        "words": len(body_text.split()),
    }


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def _short(url: str) -> str:
    p = urlparse(url).path or "/"
    return p if len(p) <= 48 else p[:45] + "…"


def _page_check(id_: str, title: str, relevance: int, url: str, status: int, how: str, *, what_es: str, unverified_if_missing: bool = False) -> Dict[str, Any]:
    if url and status == 200:
        return _mk(id_, title, relevance, "pass", f"Encontrada: {_short(url)}" + (" (enlazada desde la home)." if how == "link" else "."), "", [url])
    if unverified_if_missing and not (url and status and status != 200):
        return _mk(id_, title, relevance, "unknown", "No data", "", [])
    if url and status and status != 200:
        return _mk(id_, title, relevance, "fail", f"La página {_short(url)} responde HTTP {status}.", "", [url])
    return _mk(id_, title, relevance, "fail", f"No encontramos {what_es} enlazada desde la home ni en las rutas habituales.", "", [])


def _agg(id_: str, title: str, relevance: int, arts: List[Dict[str, Any]], key: str, *, ok_txt: str, fail_txt: str) -> Dict[str, Any]:
    n = len(arts)
    bad = [a for a in arts if not a.get(key)]
    if not bad:
        return _mk(id_, title, relevance, "pass", f"{n} de {n} artículos revisados: {ok_txt}", "", [a["url"] for a in arts])
    st = "warn" if len(bad) < n else "fail"
    ex = ", ".join(_short(a["url"]) for a in bad[:2])
    return _mk(id_, title, relevance, st, f"{len(bad)} de {n} artículos {fail_txt} ({ex}).", "", [a["url"] for a in bad])


def build_credibility_checks(
    *,
    site_url: str,
    home_html: str,
    home_ok: bool,
    sitemap_xml: str,
    fetch_fn: Callable[[str], Dict[str, Any]] = fetch_timed,
    fetch_text_fn: Optional[Callable[[str], Tuple[int, str]]] = None,
) -> Dict[str, Any]:
    """{checks: [...], articles: [...], meta}. Red: about + privacy (1–2 req) + hasta BLOG_SAMPLE artículos (+ sub-sitemaps)."""
    fetch_text = fetch_text_fn or (lambda u: (lambda r: (r["status"], r["html"]))(fetch_fn(u)))
    checks: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {"articles": 0}

    # --- Sobre nosotros / privacidad
    # Si la home no respondió igual se prueban las rutas habituales y el sitemap.
    # Lo que no se puede verificar queda en "No data"; lo que sí se encuentra se marca como bien hecho.
    about_url, about_how = find_linked_page(home_html, site_url=site_url, link_re=_ABOUT_LINK, fallback_paths=_ABOUT_PATHS)
    priv_url, priv_how = find_linked_page(home_html, site_url=site_url, link_re=_PRIVACY_LINK, fallback_paths=_PRIVACY_PATHS)

    def _resolve(url: str, how: str, paths: Tuple[str, ...]) -> Tuple[str, int, str]:
        if url:
            st, _ = fetch_text(url)
            return url, st, how
        for p in paths[:4]:
            cand = urljoin(site_url, p)
            st, body = fetch_text(cand)
            if st == 200 and len((body or "").strip()) > 500:
                return cand, st, "probe"
        return "", 0, ""

    # --- Artículos
    blog_home_url, blog_home_how = find_linked_page(
        home_html, site_url=site_url, link_re=_BLOG_LINK, fallback_paths=()
    )
    urls = blog_article_urls(sitemap_xml, site_url=site_url)
    if not urls:
        for child in blog_sitemaps_from_index(sitemap_xml, site_url=site_url):
            st, body = fetch_text(child)
            if st == 200:
                postish = bool(_POSTISH_SITEMAP.search(urlparse(child).path or ""))
                urls.extend(blog_article_urls(body, site_url=site_url, any_path=postish))
            if len(urls) >= BLOG_SAMPLE:
                break
        urls = list(dict.fromkeys(urls))[:BLOG_SAMPLE]
    if not urls:
        feeds = feed_urls_from_home(home_html, site_url=site_url)
        if not feeds:
            feeds = [urljoin(site_url, p) for p in _FEED_FALLBACK_PATHS]
        for feed in feeds[:3]:
            st, body = fetch_text(feed)
            low = (body or "")[:400].lower()
            if st == 200 and ("<rss" in low or "<feed" in low or "<item" in (body or "").lower()):
                urls.extend(article_urls_from_rss(body, site_url=site_url))
            if len(urls) >= BLOG_SAMPLE:
                break
        urls = list(dict.fromkeys(urls))[:BLOG_SAMPLE]
    # Portada /blog/ enlazada en la home (útil cuando sitemap/RSS fallan).
    if not urls and blog_home_url and blog_home_how == "link":
        st, body = fetch_text(blog_home_url)
        if st == 200 and body:
            urls = article_urls_from_blog_index(body, site_url=site_url)

    results: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fetch_fn, u): u for u in urls}
        fut_about = ex.submit(_resolve, about_url, about_how, _ABOUT_PATHS)
        fut_priv = ex.submit(_resolve, priv_url, priv_how, _PRIVACY_PATHS)
        for fut in as_completed(futs):
            try:
                results[futs[fut]] = fut.result()
            except Exception as e:  # pragma: no cover - red
                logger.debug("credibility fetch %s: %s", futs[fut], e)
                results[futs[fut]] = {"status": 0, "html": "", "elapsed_s": 0.0, "bytes": 0}
        about_url, about_st, about_how = fut_about.result()
        priv_url, priv_st, priv_how = fut_priv.result()

    checks.append(_page_check("about_page", "Página “Sobre nosotros”", 82, about_url, about_st, about_how, what_es="una página “Sobre nosotros” / “Quiénes somos”", unverified_if_missing=not home_ok))
    checks.append(_page_check("privacy_page", "Política de privacidad", 78, priv_url, priv_st, priv_how, what_es="una política de privacidad", unverified_if_missing=not home_ok))

    arts: List[Dict[str, Any]] = []
    for u in urls:
        r = results.get(u) or {}
        if r.get("status") == 200 and r.get("html"):
            a = analyze_article(u, r["html"])
            a["elapsed_s"] = round(float(r.get("elapsed_s") or 0), 2)
            a["bytes"] = int(r.get("bytes") or 0)
            arts.append(a)
    meta["articles"] = len(arts)
    meta["article_urls"] = [a["url"] for a in arts]
    if not arts:
        checks.extend(_nodata_blog_checks() if not home_ok else _missing_blog_checks())
        return {"checks": checks, "articles": [], "meta": meta}

    presence_src = [a["url"] for a in arts[:3]]
    if blog_home_url:
        presence_src = [blog_home_url] + [u for u in presence_src if u != blog_home_url]
    checks.append(
        _mk(
            "blog_presence",
            "Blog con artículos",
            86,
            "pass",
            f"Encontramos {len(arts)} artículo{'s' if len(arts) != 1 else ''} de blog para revisar.",
            "",
            presence_src,
        )
    )
    checks.append(_agg("blog_authors", "Autor visible en los artículos", 84, arts, "author", ok_txt="muestran quién los escribió.", fail_txt="no muestran autor"))
    checks.append(_agg("blog_toc", "Índice del artículo", 70, arts, "toc", ok_txt="tienen índice con anclas.", fail_txt="no tienen índice"))
    checks.append(_agg("blog_tldr", "Resumen al inicio (TL;DR)", 74, arts, "tldr", ok_txt="empiezan con un resumen.", fail_txt="no tienen resumen al inicio"))
    checks.append(_agg("blog_faq", "Preguntas frecuentes (FAQ)", 76, arts, "faq", ok_txt="cierran con preguntas frecuentes.", fail_txt="no tienen bloque de FAQ"))
    bad_h = [a for a in arts if not a["headings_ok"]]
    if not bad_h:
        checks.append(_mk("blog_headings", "Jerarquía H1/H2/H3", 80, "pass", f"{len(arts)} de {len(arts)} artículos con un H1, varios H2 y sin saltos de nivel.", "", [a["url"] for a in arts]))
    else:
        ex_txt = "; ".join(f"{_short(a['url'])}: {', '.join(a['heading_problems'])}" for a in bad_h[:2])
        checks.append(_mk("blog_headings", "Jerarquía H1/H2/H3", 80, "warn" if len(bad_h) < len(arts) else "fail", f"{len(bad_h)} de {len(arts)} artículos con headings a corregir ({ex_txt}).", "", [a["url"] for a in bad_h]))
    bad_u = [a for a in arts if not a["url_ok"]]
    if not bad_u:
        checks.append(_mk("blog_urls", "URLs limpias", 66, "pass", f"{len(arts)} de {len(arts)} URLs en minúsculas, con guiones y sin parámetros.", "", [a["url"] for a in arts]))
    else:
        ex_txt = "; ".join(f"{_short(a['url'])}: {', '.join(a['url_issues'])}" for a in bad_u[:2])
        checks.append(_mk("blog_urls", "URLs limpias", 66, "warn" if len(bad_u) < len(arts) else "fail", f"{len(bad_u)} de {len(arts)} URLs con problemas ({ex_txt}).", "", [a["url"] for a in bad_u]))
    avg = sum(a["elapsed_s"] for a in arts) / len(arts)
    worst = max(arts, key=lambda a: a["elapsed_s"])
    if avg <= SPEED_PASS_S:
        checks.append(_mk("blog_speed", "Velocidad de carga", 72, "pass", f"El HTML de los artículos responde en {avg:.1f} s de media.", "Tiempo de respuesta del servidor (no Lighthouse).", [a["url"] for a in arts]))
    elif avg <= SPEED_WARN_S:
        checks.append(_mk("blog_speed", "Velocidad de carga", 72, "warn", f"El HTML de los artículos tarda {avg:.1f} s de media (el más lento, {_short(worst['url'])}, {worst['elapsed_s']:.1f} s). Activa caché y compresión.", "Tiempo de respuesta del servidor (no Lighthouse).", [worst["url"]]))
    else:
        checks.append(_mk("blog_speed", "Velocidad de carga", 72, "fail", f"El HTML de los artículos tarda {avg:.1f} s de media ({_short(worst['url'])}: {worst['elapsed_s']:.1f} s). Los bots abandonan páginas lentas.", "Tiempo de respuesta del servidor (no Lighthouse).", [worst["url"]]))
    return {"checks": checks, "articles": arts, "meta": meta}
