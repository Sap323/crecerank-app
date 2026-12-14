"""
Recomendaciones GEO para la marca: DataForSEO + señales on-page (HTML, robots, llms.txt).
Orden: relevancia (desc) y dentro del mismo valor, estado (pendiente → revisar → sin datos → ok).
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard import dataforseo_client as dfs
from app.dashboard.geo_audit_summary import build_audit_summary_from_checks
from app.dashboard.geo_jev_checks import (
    build_jev_geo_checks,
    find_pricing_page_url,
    first_readable_pricing,
    pricing_candidates,
)
from app.dashboard.robots_ai_crawlers import build_ai_crawler_access

logger = logging.getLogger(__name__)

# ISO país → location_code DataForSEO (SERP). Default US.
_COUNTRY_LOCATION: Dict[str, int] = {
    "ar": 2032,
    "bo": 2008,
    "br": 2076,
    "cl": 2716,
    "ca": 2124,
    "co": 2176,
    "cr": 2120,
    "ec": 2180,
    "es": 2724,
    "gt": 2252,
    "hn": 2240,
    "ie": 2372,
    "mx": 2484,
    "ni": 2664,
    "pa": 2756,
    "pe": 2704,
    "pr": 2630,
    "py": 2718,
    "sv": 2128,
    "uy": 2780,
    "us": 2840,
    "gb": 2826,
    "uk": 2826,
    "fr": 2258,
    "de": 2276,
    "it": 2372,
    "pt": 2764,
}

_LATAM_ES = {
    "ar", "bo", "cl", "co", "cr", "cu", "do", "ec", "es", "gt", "hn", "mx", "ni", "pa", "py", "pe", "pr", "sv", "uy", "ve",
}


def _normalize_url(url: str) -> str:
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    return u


def _origin(url: str) -> str:
    p = urlparse(_normalize_url(url))
    host = p.netloc or p.path.split("/")[0]
    return f"{p.scheme}://{host}"


def _location_language(country_iso: str) -> Tuple[int, str]:
    cc = (country_iso or "us").lower().strip()[:2]
    loc = _COUNTRY_LOCATION.get(cc, 2840)
    if cc in _LATAM_ES:
        lang = "es"
    elif cc == "br" or cc == "pt":
        lang = "pt"
    else:
        lang = "en"
    return loc, lang


def _primary_brand_name(brand) -> str:
    off = getattr(brand, "official_name", None)
    if isinstance(off, str) and off.strip():
        return off.strip()[:200]
    vars_list = list(getattr(brand, "variations", []) or [])
    if vars_list:
        return (vars_list[0].variation or "").strip()
    kws = list(getattr(brand, "keywords", []) or [])
    if kws:
        return (kws[0].keyword or "").strip()
    dom = domain_from_brand_url(getattr(brand, "url", "") or "")
    return (dom.split(".")[0] if dom else "marca").replace("-", " ").title()


# Sufijos finales típicos en dominios de marca compuestos (loopstudio → loop studio).
_SERP_BRAND_SUFFIXES: Tuple[str, ...] = (
    "marketing",
    "software",
    "solutions",
    "consulting",
    "ventures",
    "creative",
    "digital",
    "agency",
    "studio",
    "labs",
    "media",
    "group",
    "systems",
    "global",
    "world",
    "online",
    "design",
    "works",
    "brand",
    "tech",
    "app",
    "hq",
    "inc",
    "capital",
)


def _domain_host_without_www(url: str) -> str:
    h = domain_from_brand_url(url or "").strip().lower()
    if h.startswith("www."):
        return h[4:]
    return h


def _domain_label_from_host(host: str) -> str:
    """Primer segmento del host: loopstudio en loopstudio.dev."""
    h = (host or "").strip().lower()
    if not h:
        return ""
    return h.split(".")[0]


def _expand_label_compound_for_serp(label: str) -> str:
    """
    Inserta espacio antes de sufijos conocidos para consultas site: (rankerstudio → ranker studio).
    Si no aplica, devuelve el label con guiones como espacios.
    """
    raw = (label or "").strip().lower().replace("-", "")
    if not raw:
        return ""
    for suf in sorted(_SERP_BRAND_SUFFIXES, key=len, reverse=True):
        if len(raw) > len(suf) + 2 and raw.endswith(suf):
            root = raw[: -len(suf)]
            if root.isalpha():
                return f"{root} {suf}"
    return (label or "").strip().lower().replace("-", " ").strip()


def _titlecase_words(s: str) -> str:
    return " ".join(w.capitalize() for w in s.split() if w) or s


def _primary_brand_name_for_serp(brand) -> str:
    """
    Término(s) para acotar búsquedas GEO en Google (site:reddit, wikipedia, g2, etc.).
    Evita usar solo un token corto cuando es prefijo del subdominio principal (p. ej. "loop"
    con dominio loopstudio.dev → "Loop Studio").
    """
    off = getattr(brand, "official_name", None)
    if isinstance(off, str) and off.strip():
        return off.strip()[:200]
    url = getattr(brand, "url", "") or ""
    host = _domain_host_without_www(url)
    label = _domain_label_from_host(host)
    label_compact = label.replace("-", "")
    expanded_raw = _expand_label_compound_for_serp(label)
    expanded_phrase = _titlecase_words(expanded_raw) if expanded_raw else ""

    def is_short_prefix_of_domain(candidate: str) -> bool:
        c = candidate.strip().lower().replace(" ", "").replace("-", "")
        if not c or not label_compact:
            return False
        return label_compact.startswith(c) and len(label_compact) >= len(c) + 3

    vars_list = list(getattr(brand, "variations", []) or [])
    first_var = (vars_list[0].variation or "").strip() if vars_list else ""
    if first_var:
        if " " in first_var or len(first_var) >= 16:
            return first_var
        if is_short_prefix_of_domain(first_var):
            return expanded_phrase or first_var
        return first_var

    kws = list(getattr(brand, "keywords", []) or [])
    if kws:
        kw = (kws[0].keyword or "").strip()
        if kw:
            if " " in kw or len(kw) >= 16:
                return kw
            if is_short_prefix_of_domain(kw):
                return expanded_phrase or kw
            return kw

    if expanded_phrase:
        return expanded_phrase
    if label:
        return label.replace("-", " ").strip().title()
    return "Marca"


def _serp_brand_match_clause(brand) -> str:
    """
    Fragmento para operadores site: en SERP: ("frase marca" OR "host.com")
    para reducir ruido (p. ej. menciones de otras marcas que comparten un token corto).
    """
    phrase = _primary_brand_name_for_serp(brand).replace('"', "").replace(chr(34), "").strip()
    host = _domain_host_without_www(getattr(brand, "url", "") or "")
    parts: List[str] = []
    if phrase:
        parts.append(f'"{phrase}"')
    if host:
        parts.append(f'"{host}"')
    seen: set = set()
    uniq: List[str] = []
    for p in parts:
        if p in seen:
            continue
        seen.add(p)
        uniq.append(p)
    if not uniq:
        return '"marca"'
    if len(uniq) == 1:
        return uniq[0]
    return "(" + " OR ".join(uniq) + ")"


def _geo_max_html_chars() -> int:
    """Recorte de HTML descargado (home / robots). 800k era pesado con varios fetches en paralelo en RAM 512MB."""
    try:
        raw = (os.getenv("GEO_FETCH_MAX_HTML_CHARS") or "400000").strip()
        return max(80_000, min(800_000, int(raw)))
    except ValueError:
        return 400_000


def _geo_fetch_pool_workers() -> int:
    try:
        raw = (os.getenv("GEO_MAX_CONCURRENT_FETCHES") or "5").strip()
        return max(2, min(10, int(raw)))
    except ValueError:
        return 5


# SERP y referring domains de la auditoría. Lighthouse no entra en el pool de 5.
_GEO_EXT_LOCK = threading.Lock()
_GEO_EXT_CACHE: Dict[str, Tuple[float, Any]] = {}
_ALWAYS_SERP: Tuple[Tuple[str, str, int], ...] = (
    ("serp_reddit", "site:reddit.com {clause}", 10),
    ("serp_youtube", "site:youtube.com {clause}", 15),
    ("serp_wikipedia", "site:wikipedia.org {clause}", 10),
    ("serp_linkedin", "site:linkedin.com {clause}", 10),
)
_VENDOR_SERP: Tuple[Tuple[str, str, int], ...] = (
    ("serp_clutch", "site:clutch.co {clause}", 10),
    ("serp_g2", "site:g2.com {clause}", 10),
    ("serp_designrush", "site:designrush.com {clause}", 10),
)


def _geo_ext_ttl_seconds() -> float:
    """Días de cache por dominio para SERP, referring domains y Lighthouse."""
    raw = (os.getenv("GEO_EXTERNAL_CACHE_SECONDS") or str(3 * 24 * 3600)).strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return float(3 * 24 * 3600)


def _geo_ext_get(key: str) -> Tuple[bool, Any]:
    ttl = _geo_ext_ttl_seconds()
    if ttl <= 0:
        return False, None
    now = time.time()
    with _GEO_EXT_LOCK:
        hit = _GEO_EXT_CACHE.get(key)
        if not hit:
            return False, None
        exp, val = hit
        if exp < now:
            _GEO_EXT_CACHE.pop(key, None)
            return False, None
        return True, val


def _geo_ext_set(key: str, val: Any) -> None:
    ttl = _geo_ext_ttl_seconds()
    if ttl <= 0:
        return
    with _GEO_EXT_LOCK:
        _GEO_EXT_CACHE[key] = (time.time() + ttl, val)


def geo_serp_queries(brand_serp_clause: str, *, include_vendor_directories: bool) -> List[Tuple[str, str, int]]:
    """Cuatro SERP fijas. Clutch, G2 y DesignRush solo para agencia o software."""
    clause = brand_serp_clause or ""
    out = [(key, tmpl.format(clause=clause), depth) for key, tmpl, depth in _ALWAYS_SERP]
    if include_vendor_directories:
        out.extend((key, tmpl.format(clause=clause), depth) for key, tmpl, depth in _VENDOR_SERP)
    return out


def _serp_brand_kind(brand) -> str:
    from app.dashboard.geo_digest_directories import infer_brand_kind

    kws: List[str] = []
    for row in list(getattr(brand, "keywords", []) or []):
        text = getattr(row, "keyword", None)
        if isinstance(text, str) and text.strip():
            kws.append(text.strip())
    return infer_brand_kind(kws, _primary_brand_name(brand))


def _lighthouse_cached(site_url: str) -> Optional[float]:
    key = "lh:" + _normalize_url(site_url)
    hit, val = _geo_ext_get(key)
    if hit:
        return val if isinstance(val, (int, float)) else None
    score = dfs.fetch_lighthouse_performance(site_url, False)
    if score is not None:
        _geo_ext_set(key, score)
    return score


def _referring_domains_cached(domain: str, limit: int = 400) -> List[Dict[str, Any]]:
    key = f"ref:{domain}:{int(limit)}"
    hit, val = _geo_ext_get(key)
    if hit and isinstance(val, list):
        return val
    items = dfs.fetch_referring_domains(domain, limit)
    if items:
        _geo_ext_set(key, items)
    return items


def _serp_cached(keyword: str, location_code: int, language_code: str, depth: int) -> Optional[Dict[str, Any]]:
    key = f"serp:{keyword}|{int(location_code)}|{language_code}|{int(depth)}"
    hit, val = _geo_ext_get(key)
    if hit:
        return val if isinstance(val, dict) else None
    val = dfs.serp_google_organic(keyword, location_code, language_code, depth)
    if isinstance(val, dict):
        _geo_ext_set(key, val)
    return val


_BOT_UA = "CreceRankBot/1.0 (GEO audit)"
_BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
_BROWSER_HEADERS = {
    "User-Agent": _BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
}
# Interstitials reales (CF / SG). No usar "captcha": Wix y formularios lo meten en JS de una home 200.
_CHALLENGE_MARKERS = (
    "cf-browser-verification",
    "checking your browser",
    "just a moment",
    "attention required",
    "enable javascript and cookies",
    "verify you are human",
    "access denied",
    "sgcaptcha",
    "/.well-known/sgcaptcha",
)
_CHALLENGE_MAX_BYTES = 25_000


def _fetch_url_text(url: str, timeout: float = 15.0, *, headers: Optional[Dict[str, str]] = None) -> Tuple[int, str]:
    cap = _geo_max_html_chars()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            r = client.get(url, headers=headers or {"User-Agent": _BOT_UA})
            return r.status_code, (r.text or "")[:cap]
    except Exception as e:
        logger.debug("fetch %s: %s", url, e)
        return 0, ""


def html_looks_blocked(html: str) -> bool:
    """Página de challenge (Cloudflare, WAF) en lugar de la home real: no sirve para detectar tags.

    Homes CMS (Wix, etc.) pueden mencionar captcha en el JS y no tienen ``<h1`` en los
    primeros 200 bytes: no son challenge. Los interstitials son HTML chico.
    """
    raw = html or ""
    if len(raw) > _CHALLENGE_MAX_BYTES:
        return False
    low = raw[:20000].lower()
    if not low:
        return False
    return any(m in low for m in _CHALLENGE_MARKERS)


def _load_pricing_html(home_html: str, origin: str) -> Tuple[str, str]:
    """Como máximo dos páginas: la de precios enlazada, o /precios y /pricing."""
    found = find_pricing_page_url(home_html, origin)
    home_key = origin.rstrip("/")

    def _fetch(url: str) -> Tuple[int, str]:
        if (url or "").rstrip("/") == home_key:
            return 0, ""
        status, html = fetch_home_html(url)
        if html_looks_blocked(html):
            return 0, ""
        return status, html

    return first_readable_pricing(pricing_candidates(found, origin), _fetch)


def fetch_home_html(url: str, timeout: float = 15.0) -> Tuple[int, str]:
    """
    Home con UA bot; si el sitio bloquea (403/429/5xx, vacío o challenge), reintenta con UA de navegador.
    Evita falsos “no hay GA4 / no hay H1” cuando lo que descargamos era una página de bloqueo.
    """
    status, html = _fetch_url_text(url, timeout)
    weak = status != 200 or len((html or "").strip()) < 500 or html_looks_blocked(html)
    if not weak:
        return status, html
    status2, html2 = _fetch_url_text(url, timeout, headers=_BROWSER_HEADERS)
    if status2 == 200 and len((html2 or "").strip()) >= 500 and not html_looks_blocked(html2):
        return status2, html2
    if status2 == 200 and status != 200:
        return status2, html2
    return status, html


def _parse_ld_json_blocks(html: str) -> List[dict]:
    out: List[dict] = []
    for m in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.I | re.DOTALL,
    ):
        raw = (m.group(1) or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                out.extend(x for x in data if isinstance(x, dict))
            elif isinstance(data, dict):
                out.append(data)
        except json.JSONDecodeError:
            continue
    return out


def _collect_types(obj: Any, types: List[str]) -> None:
    if isinstance(obj, dict):
        t = obj.get("@type")
        if isinstance(t, str):
            types.append(t)
        elif isinstance(t, list):
            types.extend(str(x) for x in t if x)
        g = obj.get("@graph")
        if isinstance(g, list):
            for x in g:
                _collect_types(x, types)
        for k, v in obj.items():
            if k not in ("@context",):
                _collect_types(v, types)
    elif isinstance(obj, list):
        for x in obj:
            _collect_types(x, types)


def _xml_looks_like_sitemap(text: str) -> bool:
    low = (text or "")[:500000].lower()
    return "<urlset" in low or "<sitemapindex" in low


def _sitemap_accessible(
    robots_txt: str,
    origin: str,
    primary_status: int,
    primary_body: str,
) -> Tuple[bool, str]:
    """True si hay sitemap.xml válido, alternativas comunes, o URL declarada en robots."""
    if primary_status == 200 and _xml_looks_like_sitemap(primary_body):
        return True, f"{origin}/sitemap.xml"
    for path in ("/sitemap_index.xml", "/wp-sitemap.xml"):
        st, body = _fetch_url_text(origin + path)
        if st == 200 and _xml_looks_like_sitemap(body):
            return True, f"{origin}{path}"
    for m in re.finditer(r"(?im)^\s*Sitemap:\s*(\S+)", robots_txt or ""):
        u = (m.group(1) or "").strip()
        if not u.startswith(("http://", "https://")):
            continue
        st, body = _fetch_url_text(u)
        if st == 200 and _xml_looks_like_sitemap(body):
            return True, u
    return False, ""


_GENERIC_H1 = frozenset(
    {
        "home",
        "homepage",
        "inicio",
        "página principal",
        "pagina principal",
        "welcome",
        "bienvenido",
        "bienvenidos",
        "bienvenida",
        "untitled",
        "sin título",
        "hello world",
        "lorem ipsum",
    }
)
_TAG_RE = re.compile(r"<[^>]+>")


def _clean_heading_text(raw: str) -> str:
    import html as _html

    txt = _TAG_RE.sub(" ", raw or "")
    txt = _html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def analyze_h1(html: str) -> Dict[str, Any]:
    """Cuenta y texto de los <h1> de la home. Ignora h1 vacíos o solo con imagen."""
    h = html or ""
    texts: List[str] = []
    for m in re.finditer(r"<h1\b[^>]*>(.*?)</h1\s*>", h, re.I | re.DOTALL):
        txt = _clean_heading_text(m.group(1) or "")
        if txt:
            texts.append(txt[:160])
    generic = bool(texts) and all(t.lower().strip(" .!¡") in _GENERIC_H1 or len(t) < 3 for t in texts)
    return {"h1_count": len(texts), "h1_texts": texts[:3], "h1_generic": generic}


def analyze_analytics_tags(html: str) -> Dict[str, Any]:
    """GA4 directo, GA4 vía Tag Manager (GTM) y sus IDs. GTM casi siempre carga GA4 desde el contenedor."""
    h = html or ""
    low = h.lower()
    ga4_id = ""
    m = re.search(r"\bG-[A-Z0-9]{6,12}\b", h)
    if m:
        ga4_id = m.group(0)
    ga4_direct = bool(
        ga4_id
        or re.search(r"googletagmanager\.com/gtag/js\?[^\"']*id=g-", low)
        or re.search(r"gtag\(\s*['\"]config['\"]\s*,\s*['\"]g-", low)
        or re.search(r"google-analytics\.com/g/collect", low)
        or re.search(r"googletagmanager\.com/gtag/destination\?[^\"']*id=g-", low)
    )
    gtm_id = ""
    m2 = re.search(r"\bGTM-[A-Z0-9]{4,10}\b", h)
    if m2:
        gtm_id = m2.group(0)
    gtm = bool(
        gtm_id
        or "googletagmanager.com/gtm.js" in low
        or "googletagmanager.com/ns.html" in low
    )
    return {"ga4_direct": ga4_direct, "ga4_id": ga4_id, "gtm": gtm, "gtm_id": gtm_id, "ga4": ga4_direct or gtm}


def _analyze_homepage_html(html: str) -> Dict[str, Any]:
    h = html or ""
    low = h.lower()

    tags = analyze_analytics_tags(h)
    ga4 = tags["ga4"]
    gsc = bool(
        re.search(
            r'<meta[^>]+name=["\']google-site-verification["\'][^>]*content=["\']([^"\']+)["\']',
            low,
        )
        or re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*name=["\']google-site-verification["\']',
            low,
        )
    )
    bing = bool(re.search(r"msvalidate\.01", low))

    yt_patterns = (
        r"https?://(?:www\.)?youtube\.com/(?:channel/|c/|@)[a-zA-Z0-9_\-/@]+",
        r"https?://(?:www\.)?youtu\.be/[a-zA-Z0-9_\-]+",
    )
    yt_urls = []
    for pat in yt_patterns:
        yt_urls.extend(re.findall(pat, h, re.I))
    youtube_channel = bool(yt_urls)
    youtube_sample = yt_urls[0] if yt_urls else ""

    has_schema = bool(re.search(r'application/ld\+json', low))
    ld_blocks = _parse_ld_json_blocks(h) if has_schema else []
    types: List[str] = []
    for block in ld_blocks:
        _collect_types(block, types)
    types_l = [t.lower() for t in types]
    faq_schema = "faqpage" in types_l

    placeholder_stats = bool(
        re.search(r"\$0\s*M\s*\+", h)
        or re.search(r"\+\s*0\s*%", h)
        or re.search(r"revenue[^\n]{0,80}\$0", low)
        or re.search(r"traffic[^\n]{0,80}\+\s*0\s*%", low)
    )

    return {
        "ga4": ga4,
        "ga4_direct": tags["ga4_direct"],
        "ga4_id": tags["ga4_id"],
        "gtm": tags["gtm"],
        "gtm_id": tags["gtm_id"],
        **analyze_h1(h),
        "gsc_meta": gsc,
        "bing_meta": bing,
        "youtube_channel": youtube_channel,
        "youtube_url": youtube_sample,
        "schema_ld": bool(ld_blocks),
        "faq_schema": faq_schema,
        "faq_rich": faq_schema,  # FAQ bien configurado ≈ FAQPage en JSON-LD
        "placeholder_stats": placeholder_stats,
    }


def _mk(
    id_: str,
    title: str,
    relevance: int,
    status: str,
    summary: str,
    detail: str = "",
    sources: Optional[List[str]] = None,
    category: str = "technical",
) -> Dict[str, Any]:
    cat = category if category in ("technical", "content", "off_page") else "technical"
    return {
        "id": id_,
        "title": title,
        "relevance": relevance,
        "status": status,
        "summary": summary,
        "detail": detail or "",
        "sources": sources or [],
        "category": cat,
    }


_HOME_UNREACHABLE = "No pudimos descargar la home (HTTP {status}); no se pudo verificar."

# Crawlers cuyo bloqueo en robots.txt sí afecta visibilidad en respuestas de IA.
AI_CRAWLERS_THAT_MATTER = ("GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot", "Google-Extended", "Bingbot", "CCBot")


def bing_site_auth_present(status: int, body: str) -> bool:
    """/BingSiteAuth.xml válido: <users><user>HASH</user></users>."""
    if status != 200 or not body:
        return False
    low = body[:5000].lower()
    return "<users" in low and "<user>" in low


def build_onpage_basic_checks(onpage: Dict[str, Any], *, home_ok: bool, home_status: int = 0) -> List[Dict[str, Any]]:
    """
    GA4 (directo o vía GTM), GSC, Bing y H1 a partir de _analyze_homepage_html.
    Si la home no se pudo descargar, los checks quedan en `unknown` (antes salían como fail y daban falsos negativos).
    """
    from app.dashboard.piloto_mails.plain_copy import plain_detail, plain_summary, plain_title

    out: List[Dict[str, Any]] = []
    unreachable = _HOME_UNREACHABLE.format(status=home_status or "sin respuesta")
    if not home_ok:
        ga4_st, ga4_sum = "unknown", unreachable
    elif onpage.get("ga4_direct") or onpage.get("gtm"):
        ga4_st = "pass"
        ga4_sum = plain_summary("ga4", ok=True)
        ga4_id = str(onpage.get("ga4_id") or "").strip()
        if ga4_id:
            ga4_sum = f"{ga4_sum} ({ga4_id})." if not ga4_sum.endswith(".") else f"{ga4_sum[:-1]} ({ga4_id})."
    else:
        ga4_st = "fail"
        ga4_sum = plain_summary("ga4", ok=False)
    out.append(
        _mk(
            "ga4",
            plain_title("ga4"),
            62,
            ga4_st,
            ga4_sum,
            plain_detail("ga4"),
            ["html"],
            category="technical",
        )
    )

    # Registro en buscadores: a veces no deja rastro visible; si no hay señal → “sin confirmar”.
    if not home_ok:
        gsc_st, gsc_sum = "unknown", unreachable
    elif onpage.get("gsc_meta"):
        gsc_st, gsc_sum = "pass", plain_summary("gsc", ok=True)
    else:
        gsc_st, gsc_sum = "warn", plain_summary("gsc", ok=False)
    out.append(
        _mk(
            "gsc",
            plain_title("gsc"),
            60,
            gsc_st,
            gsc_sum,
            plain_detail("gsc"),
            ["html"],
            category="technical",
        )
    )

    if not home_ok:
        bing_st, bing_sum = "unknown", unreachable
    elif onpage.get("bing_meta") or onpage.get("bing_site_auth"):
        bing_st, bing_sum = "pass", plain_summary("bing_webmaster", ok=True)
    else:
        bing_st, bing_sum = "warn", plain_summary("bing_webmaster", ok=False)
    out.append(
        _mk(
            "bing_webmaster",
            plain_title("bing_webmaster"),
            58,
            bing_st,
            bing_sum,
            plain_detail("bing_webmaster"),
            ["html"],
            category="technical",
        )
    )

    h1_count = int(onpage.get("h1_count") or 0)
    h1_texts = [str(x) for x in (onpage.get("h1_texts") or []) if str(x).strip()]
    h1_sample = f" Título actual: “{h1_texts[0]}”." if h1_texts else ""
    if not home_ok:
        h1_st, h1_sum = "unknown", unreachable
    elif h1_count == 0:
        h1_st, h1_sum = "fail", plain_summary("h1_tag", ok=False) + " Parece que el título solo aparece después de cargar la página."
    elif onpage.get("h1_generic"):
        h1_st, h1_sum = "warn", f"El título principal es genérico y no describe qué hace la marca.{h1_sample}"
    elif h1_count > 1:
        h1_st, h1_sum = "warn", f"Hay {h1_count} títulos principales; deja uno solo y claro.{h1_sample}"
    else:
        h1_st, h1_sum = "pass", plain_summary("h1_tag", ok=True) + h1_sample
    out.append(
        _mk(
            "h1_tag",
            plain_title("h1_tag"),
            66,
            h1_st,
            h1_sum,
            plain_detail("h1_tag"),
            ["html"],
            category="technical",
        )
    )
    return out


def build_robots_sitemap_checks(robots_txt: str, origin: str, sitemap_ok: bool, sitemap_where: str) -> List[Dict[str, Any]]:
    robots_ok = bool(robots_txt and "user-agent" in robots_txt.lower())
    return [
        _mk(
            "robots_txt",
            "Archivo robots.txt",
            82,
            "pass" if robots_ok else "fail",
            "robots.txt accesible y con reglas User-agent."
            if robots_ok
            else "Falta robots.txt o no responde 200 con contenido típico.",
            origin + "/robots.txt",
            ["http"],
            category="technical",
        ),
        _mk(
            "sitemap_xml",
            "Mapa del sitio (sitemap XML)",
            81,
            "pass" if sitemap_ok else "fail",
            f"Sitemap XML accesible ({sitemap_where})."
            if sitemap_ok
            else "No encontramos sitemap.xml válido, rutas alternativas habituales ni URL en línea Sitemap de robots.txt.",
            sitemap_where or f"{origin}/sitemap.xml",
            ["http"],
            category="technical",
        ),
    ]


# Orden fijo para el bloque “técnico básico” del digest / mail.
TECHNICAL_BASICS_ORDER: Tuple[str, ...] = (
    "sitemap_xml",
    "robots_txt",
    "ai_crawlers_access",
    "snippet_directives",
    "indexability",
    "http_errors",
    "ssr_content",
    "structured_data",
    "internal_linking",
    "h1_tag",
    "ga4",
    "ga4_connected",  # no sale del sitio: lo agrega el digest según la integración GA4 de la marca en CreceRank
    "gsc",
    "bing_webmaster",
    # Credibilidad (mail aparte): sitio + artículos del blog. Los calcula el digest (geo_digest_credibility).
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


def technical_basics_for_url(brand_url: str, *, dfs_fallback: bool = False) -> Dict[str, Any]:
    """
    Re-verificación liviana (sin DataForSEO): home, robots.txt y sitemap → los 7 checks básicos.
    Se usa en el digest para no depender del snapshot del último análisis.
    """
    site_url = _normalize_url(brand_url)
    origin = _origin(brand_url)
    results: Dict[str, Tuple[int, str]] = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {
            ex.submit(fetch_home_html, site_url): "home",
            ex.submit(_fetch_url_text, origin + "/robots.txt"): "robots",
            ex.submit(_fetch_url_text, origin + "/sitemap.xml"): "sitemap",
            ex.submit(_fetch_url_text, origin + "/BingSiteAuth.xml"): "bing_auth",
        }
        for fut in as_completed(futs):
            key = futs[fut]
            try:
                results[key] = fut.result()
            except Exception as e:  # pragma: no cover - red
                logger.debug("technical basics %s: %s", key, e)
                results[key] = (0, "")
    home_status, home_html = results.get("home", (0, ""))
    robots_status, robots_body = results.get("robots", (0, ""))
    sitemap_status, sitemap_body = results.get("sitemap", (0, ""))
    robots_txt = robots_body if robots_status == 200 else ""
    sitemap_ok, sitemap_where = _sitemap_accessible(robots_txt, origin, sitemap_status, sitemap_body)
    home_ok = home_status == 200 and bool((home_html or "").strip()) and not html_looks_blocked(home_html)
    home_direct_status = home_status
    home_source = "direct"
    dfs_fallback_error: Optional[str] = None
    dfs_cost_usd = 0.0
    if not home_ok and dfs_fallback:
        fb = dfs.fetch_home_html_via_dataforseo(site_url)
        try:
            dfs_cost_usd = float(fb.get("cost_usd") or 0)
        except (TypeError, ValueError):
            dfs_cost_usd = 0.0
        fb_html = (fb.get("html") or "").strip()
        if fb_html and not html_looks_blocked(fb_html):
            home_html = fb_html
            try:
                home_status = int(fb.get("status_code") or 200) or 200
            except (TypeError, ValueError):
                home_status = 200
            home_ok = True
            home_source = "dataforseo"
        else:
            dfs_fallback_error = str(fb.get("error") or "empty_html")
            home_source = "failed"
    onpage = _analyze_homepage_html(home_html) if home_ok else {}
    onpage["bing_site_auth"] = bing_site_auth_present(*results.get("bing_auth", (0, "")))
    checks = build_robots_sitemap_checks(robots_txt, origin, sitemap_ok, sitemap_where)
    checks.append(build_ai_crawlers_check(robots_txt))
    checks.extend(build_onpage_basic_checks(onpage, home_ok=home_ok, home_status=home_status))
    # Checks extra del digest: nosnippet, indexabilidad, 4xx/5xx, SSR, schema, enlaces internos.
    from app.dashboard.geo_digest_technical import build_extended_technical_checks

    sitemap_xml = sitemap_body if sitemap_status == 200 else ""
    if sitemap_where and sitemap_where.rstrip("/") != (origin + "/sitemap.xml") and not sitemap_xml:
        st_alt, body_alt = _fetch_url_text(sitemap_where)
        sitemap_xml = body_alt if st_alt == 200 else ""
    checks.extend(
        build_extended_technical_checks(
            site_url=site_url,
            home_status=home_status,
            home_html=home_html,
            home_ok=home_ok,
            robots_txt=robots_txt,
            sitemap_xml=sitemap_xml,
        )
    )
    by_id = {c["id"]: c for c in checks}
    ordered = [by_id[cid] for cid in TECHNICAL_BASICS_ORDER if cid in by_id]
    return {
        "checks": ordered,
        "robots_txt": robots_txt,
        "home_status": home_status,
        "home_ok": home_ok,
        "sitemap_url": sitemap_where,
        "ai_crawler_access": build_ai_crawler_access(robots_txt),
        "onpage": {k: onpage.get(k) for k in ("ga4_id", "gtm_id", "h1_texts", "h1_count") if k in onpage},
        # Para checks posteriores del digest (credibilidad) sin volver a descargar.
        "home_html": home_html if home_ok else "",
        "sitemap_xml": sitemap_xml,
        "home_source": home_source,
        "home_direct_status": home_direct_status,
        "dfs_fallback_error": dfs_fallback_error,
        "dfs_cost_usd": dfs_cost_usd,
    }


def build_ai_crawlers_check(robots_txt: str) -> Dict[str, Any]:
    """Bots de IA bloqueados con Disallow: / en robots.txt. Sin robots.txt = nada bloqueado."""
    access = build_ai_crawler_access(robots_txt)
    blocked = [a["crawler"] for a in access if a.get("status") == "blocked" and a["crawler"] in AI_CRAWLERS_THAT_MATTER]
    if not (robots_txt or "").strip():
        st, summary = "pass", "No hay robots.txt, así que ningún bot de IA está bloqueado."
    elif blocked:
        st, summary = "fail", f"robots.txt bloquea a {', '.join(blocked)}: esas IAs no pueden leer ni citar tu sitio."
    else:
        st, summary = "pass", "Ningún bot de IA relevante está bloqueado en robots.txt."
    return _mk(
        "ai_crawlers_access",
        "Bots de IA permitidos (robots.txt)",
        85,
        st,
        summary,
        "Revisá GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended, Bingbot y CCBot.",
        ["http"],
        category="technical",
    )


def _sort_key(item: Dict[str, Any]):
    """Primero relevancia (mayor primero), luego estado más urgente primero."""
    rel = -int(item.get("relevance") or 0)
    pr = {"fail": 0, "warn": 1, "unknown": 2, "pass": 3}.get(item.get("status"), 4)
    return (rel, pr)


# Relevancia canónica por id de check — debe coincidir con build_geo_recommendations.
# Al leer cache de scans viejos se aplica para que el dashboard no muestre números obsoletos.
GEO_CHECK_RELEVANCE_BY_ID: Dict[str, int] = {
    "llms_txt": 54,
    "ga4": 62,
    "gsc": 60,
    "bing_webmaster": 58,
    "h1_tag": 66,
    "ai_crawlers_access": 85,
    "blog_on_home": 88,
    "social_facebook_serp": 72,
    "social_instagram_serp": 72,
    "social_tiktok_serp": 72,
    "social_x_serp": 72,
}


def geo_source_url_dedup_key(url: str) -> str:
    """Host + path normalizados (sin www, sin query/fragment) para no duplicar la misma página."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.lower().startswith(("http://", "https://")):
        raw = "https://" + raw.lstrip("/")
    try:
        p = urlparse(raw)
        host = (p.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = (p.path or "").rstrip("/") or "/"
        return f"{host}{path}".lower()
    except Exception:
        return raw.lower().split("?", 1)[0].split("#", 1)[0].rstrip("/")


def _src_geo_resolved_url(ch: Dict[str, Any]) -> str:
    u = (ch.get("primary_url") or "").strip()
    if u:
        return u
    det = (ch.get("detail") or "").strip()
    for line in reversed([x.strip() for x in det.splitlines() if x.strip()]):
        low = line.lower()
        if low.startswith("http://") or low.startswith("https://"):
            return line
    return ""


def _backfill_src_geo_primary_url(ch: Dict[str, Any]) -> None:
    """Caches sin primary_url: última línea http(s) del detail (formato label + URL)."""
    if not str(ch.get("id") or "").startswith("src_geo_"):
        return
    if ch.get("primary_url"):
        return
    r = _src_geo_resolved_url(ch)
    if r:
        ch["primary_url"] = r


def dedupe_checks_src_geo_by_url(checks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Un solo accionable src_geo por URL normalizada (misma página citada con distinta stable_key)."""
    fixed: List[Dict[str, Any]] = []
    srcs: List[Dict[str, Any]] = []
    for c in checks:
        if not isinstance(c, dict):
            continue
        if str(c.get("id") or "").startswith("src_geo_"):
            srcs.append(c)
        else:
            fixed.append(c)
    seen: set = set()
    kept: List[Dict[str, Any]] = []
    for c in srcs:
        raw = _src_geo_resolved_url(c)
        k = geo_source_url_dedup_key(raw) if raw else ""
        if not k:
            k = f"__id__{c.get('id', '')}"
        if k in seen:
            continue
        seen.add(k)
        kept.append(c)
    return fixed + kept


def _normalize_cached_geo_checks(checks_raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(checks_raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for c in checks_raw:
        if not isinstance(c, dict):
            continue
        nc = dict(c)
        cid = str(nc.get("id") or "")
        if cid in GEO_CHECK_RELEVANCE_BY_ID:
            nc["relevance"] = GEO_CHECK_RELEVANCE_BY_ID[cid]
        _backfill_src_geo_primary_url(nc)
        out.append(nc)
    out = dedupe_checks_src_geo_by_url(out)
    out.sort(key=_sort_key)
    return out


def enrich_stored_geo_cache(cached: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Caches viejos: audit_summary / ai_crawler_access / relevancias al día / primary_url en src_geo."""
    if not isinstance(cached, dict):
        return cached
    out = dict(cached)
    ch = out.get("checks")
    ch_list = ch if isinstance(ch, list) else []
    norm = _normalize_cached_geo_checks(ch_list)
    out["checks"] = norm
    # Recalcular siempre desde los checks: así cambios de fórmula del resumen aplican sin re-ejecutar el scan.
    out["audit_summary"] = build_audit_summary_from_checks(norm)
    if "ai_crawler_access" not in out or out.get("ai_crawler_access") is None:
        robots = out.get("robots_txt") or ""
        out["ai_crawler_access"] = build_ai_crawler_access(robots)
    # Reflejar credenciales actuales del servidor (evita banner “no configurado” con cache viejo o pending).
    out["dataforseo_configured"] = dfs.configured()
    return out


def build_geo_recommendations(brand) -> Dict[str, Any]:
    """
    brand: modelo SQLAlchemy Brand con url, country_iso, variations, keywords.
    """
    site_url = _normalize_url(brand.url)
    domain = domain_from_brand_url(brand.url)
    brand_name_for_serp = _primary_brand_name_for_serp(brand)
    brand_serp_clause = _serp_brand_match_clause(brand)
    origin = _origin(brand.url)
    loc, lang = _location_language(brand.country_iso or "us")

    perf_score: Optional[float] = None
    ref_items: List[Dict[str, Any]] = []
    serp_hits: Dict[str, Optional[Dict[str, Any]]] = {}
    home_status, home_html = 0, ""
    sitemap_status, sitemap_body = 0, ""
    bing_auth_status, bing_auth_body = 0, ""
    wants_vendor_dirs = _serp_brand_kind(brand) in ("agency", "software")

    lighthouse_thread: Optional[threading.Thread] = None
    if dfs.configured():
        def _run_lighthouse() -> None:
            nonlocal perf_score
            try:
                perf_score = _lighthouse_cached(site_url)
            except Exception:
                logger.debug("lighthouse geo", exc_info=True)

        lighthouse_thread = threading.Thread(target=_run_lighthouse, name="geo-lighthouse", daemon=True)
        lighthouse_thread.start()

    futures_map = {}

    with ThreadPoolExecutor(max_workers=_geo_fetch_pool_workers()) as ex:
        futures_map[ex.submit(fetch_home_html, site_url)] = "home"
        futures_map[ex.submit(_fetch_url_text, origin + "/robots.txt")] = "robots"
        futures_map[ex.submit(_fetch_url_text, origin + "/sitemap.xml")] = "sitemap"
        futures_map[ex.submit(_fetch_url_text, origin + "/BingSiteAuth.xml")] = "bing_auth"
        futures_map[ex.submit(_fetch_url_text, origin + "/llms.txt")] = "llms"
        futures_map[ex.submit(_fetch_url_text, origin + "/llm.txt")] = "llm_alt"

        if dfs.configured():
            futures_map[ex.submit(_referring_domains_cached, domain, 400)] = "refdom"
            for serp_key, serp_kw, serp_depth in geo_serp_queries(
                brand_serp_clause, include_vendor_directories=wants_vendor_dirs
            ):
                futures_map[ex.submit(_serp_cached, serp_kw, loc, lang, serp_depth)] = serp_key

        robots_txt = ""
        llms_body = ""
        llm_alt_body = ""

        for fut in as_completed(futures_map):
            key = futures_map[fut]
            try:
                val = fut.result()
            except Exception as e:
                logger.debug("geo future %s: %s", key, e)
                val = None
            if key == "home" and isinstance(val, tuple):
                home_status, home_html = val
            elif key == "robots" and isinstance(val, tuple):
                if val[0] == 200:
                    robots_txt = val[1]
            elif key == "sitemap" and isinstance(val, tuple):
                sitemap_status, sitemap_body = val
            elif key == "bing_auth" and isinstance(val, tuple):
                bing_auth_status, bing_auth_body = val
            elif key == "llms" and isinstance(val, tuple):
                if val[0] == 200:
                    llms_body = val[1]
            elif key == "llm_alt" and isinstance(val, tuple):
                if val[0] == 200:
                    llm_alt_body = val[1]
            elif key == "refdom" and isinstance(val, list):
                ref_items = val
            elif key.startswith("serp_"):
                serp_hits[key] = val if isinstance(val, dict) else None

    if lighthouse_thread is not None:
        lh_timeout = float(os.getenv("DATAFORSEO_LIGHTHOUSE_TIMEOUT", "120")) + 5
        lighthouse_thread.join(timeout=lh_timeout)

    onpage = _analyze_homepage_html(home_html) if home_html else {}
    onpage["bing_site_auth"] = bing_site_auth_present(bing_auth_status, bing_auth_body)

    def _serp_count(key: str) -> int:
        payload = serp_hits.get(key)
        return dfs.count_serp_organic_items(payload) if payload else 0

    wiki_map = dfs.referring_domains_match_domains(ref_items, ["wikipedia.org", "reddit.com"])
    has_wiki = wiki_map.get("wikipedia.org", False)
    has_reddit_backlink = wiki_map.get("reddit.com", False)
    reddit_mentions = _serp_count("serp_reddit")
    youtube_brand_hits = _serp_count("serp_youtube")
    wikipedia_hits = _serp_count("serp_wikipedia")
    linkedin_hits = _serp_count("serp_linkedin")
    clutch_hits = _serp_count("serp_clutch")
    g2_hits = _serp_count("serp_g2")
    designrush_hits = _serp_count("serp_designrush")
    vendor_dir_total = clutch_hits + g2_hits + designrush_hits

    sitemap_ok, sitemap_where = _sitemap_accessible(robots_txt, origin, sitemap_status, sitemap_body)

    pricing_url, pricing_html = "", ""
    if home_status == 200 and (home_html or "").strip() and not html_looks_blocked(home_html):
        pricing_url, pricing_html = _load_pricing_html(home_html, origin)

    checks: List[Dict[str, Any]] = []

    # --- Velocidad (Lighthouse / DataForSEO)
    if not dfs.configured():
        checks.append(
            _mk(
                "site_speed",
                "Velocidad del sitio (Core Web Vitals / Lighthouse)",
                96,
                "unknown",
                "Sin credenciales DataForSEO: no pudimos medir Lighthouse.",
                "Configurá DATAFORSEO_LOGIN y DATAFORSEO_PASSWORD.",
                ["dataforseo"],
                category="technical",
            )
        )
    elif perf_score is None:
        checks.append(
            _mk(
                "site_speed",
                "Velocidad del sitio (Core Web Vitals / Lighthouse)",
                96,
                "unknown",
                "No se obtuvo puntuación de rendimiento (timeout o error en Lighthouse).",
                "",
                ["dataforseo"],
                category="technical",
            )
        )
    else:
        st = "pass" if perf_score >= 70 else ("warn" if perf_score >= 50 else "fail")
        checks.append(
            _mk(
                "site_speed",
                "Velocidad del sitio (Lighthouse performance)",
                96,
                st,
                f"Puntuación performance ~{int(round(perf_score))}/100.",
                "Objetivo recomendado GEO: ≥70. Mejorá LCP, CLS y TBT.",
                ["dataforseo"],
                category="technical",
            )
        )

    # --- Backlinks autoridad
    if not dfs.configured():
        checks.append(
            _mk(
                "backlink_wikipedia",
                "Backlink desde Wikipedia",
                90,
                "unknown",
                "Requiere DataForSEO Backlinks API.",
                "",
                ["dataforseo"],
                category="off_page",
            )
        )
        checks.append(
            _mk(
                "backlink_reddit",
                "Backlink desde Reddit",
                88,
                "unknown",
                "Requiere DataForSEO Backlinks API.",
                "",
                ["dataforseo"],
                category="off_page",
            )
        )
    else:
        checks.append(
            _mk(
                "backlink_wikipedia",
                "Backlink desde Wikipedia",
                90,
                "pass" if has_wiki else "fail",
                "Detectamos al menos un dominio referente de Wikipedia."
                if has_wiki
                else "No aparece Wikipedia entre los principales dominios referentes.",
                f"Analizados hasta {len(ref_items)} dominios referentes.",
                ["dataforseo"],
                category="off_page",
            )
        )
        checks.append(
            _mk(
                "backlink_reddit",
                "Backlink desde Reddit",
                88,
                "pass" if has_reddit_backlink else "fail",
                "Hay enlaces desde reddit.com hacia tu sitio."
                if has_reddit_backlink
                else "No aparece reddit.com entre dominios referentes destacados.",
                "",
                ["dataforseo"],
                category="off_page",
            )
        )

    # --- Directorios B2B: solo agencia o software
    if wants_vendor_dirs and not dfs.configured():
        checks.append(
            _mk(
                "vendor_directory_listings",
                "Listados en directorios (Clutch, G2, DesignRush)",
                88,
                "unknown",
                "Requiere DataForSEO SERP para buscar la marca en sitios de referencia.",
                "Consultas manuales: site:clutch.co, site:g2.com, site:designrush.com",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )
    elif wants_vendor_dirs:
        parts = [
            f"Clutch: {clutch_hits}",
            f"G2: {g2_hits}",
            f"DesignRush: {designrush_hits}",
        ]
        vd_sum = (
            f"Resultados orgánicos con la marca: {vendor_dir_total} en total ({'; '.join(parts)})."
            if vendor_dir_total
            else "No aparecen resultados orgánicos claros para la marca en Clutch, G2 ni DesignRush (búsquedas site: acotadas)."
        )
        checks.append(
            _mk(
                "vendor_directory_listings",
                "Listados en directorios (Clutch, G2, DesignRush)",
                88,
                "pass" if vendor_dir_total > 0 else "fail",
                vd_sum,
                "Estas páginas suelen citarse en respuestas B2B y comparadores; sumá perfil verificado y casos de uso.",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )

    # --- Menciones marca en Reddit (SERP)
    if not dfs.configured():
        checks.append(
            _mk(
                "reddit_brand_serp",
                "Menciones de la marca en Reddit (Google SERP)",
                92,
                "unknown",
                "Requiere DataForSEO SERP.",
                f"Consulta manual: site:reddit.com {brand_serp_clause}",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )
    else:
        checks.append(
            _mk(
                "reddit_brand_serp",
                "Menciones de la marca en Reddit (Google SERP)",
                92,
                "pass" if reddit_mentions > 0 else "fail",
                f"Encontramos {reddit_mentions} resultado(s) orgánicos para la búsqueda acotada a Reddit."
                if reddit_mentions
                else "No hay resultados orgánicos visibles para tu marca en Reddit (búsqueda site:reddit.com).",
                f"Búsqueda: site:reddit.com {brand_serp_clause}",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )

    # --- Wikipedia / LinkedIn: visibilidad de marca en SERP (DataForSEO google/organic/live/advanced)
    if not dfs.configured():
        checks.append(
            _mk(
                "wikipedia_brand_serp",
                "Marca en Wikipedia (Google SERP)",
                91,
                "unknown",
                "Requiere DataForSEO SERP.",
                f"Consulta manual: site:wikipedia.org {brand_serp_clause}",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )
        checks.append(
            _mk(
                "linkedin_brand_serp",
                "Marca en LinkedIn (Google SERP)",
                89,
                "unknown",
                "Requiere DataForSEO SERP.",
                f"Consulta manual: site:linkedin.com {brand_serp_clause}",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )
    else:
        checks.append(
            _mk(
                "wikipedia_brand_serp",
                "Marca en Wikipedia (Google SERP)",
                91,
                "pass" if wikipedia_hits > 0 else "fail",
                f"Encontramos {wikipedia_hits} resultado(s) orgánico(s) en Wikipedia indexados para la marca."
                if wikipedia_hits
                else "No aparecen páginas de Wikipedia en los resultados para esta búsqueda (puede no haber artículo o no estar indexado así).",
                f"Búsqueda: site:wikipedia.org {brand_serp_clause}",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )
        checks.append(
            _mk(
                "linkedin_brand_serp",
                "Marca en LinkedIn (Google SERP)",
                89,
                "pass" if linkedin_hits > 0 else "fail",
                f"Encontramos {linkedin_hits} resultado(s) orgánico(s) en linkedin.com para la marca."
                if linkedin_hits
                else "Pocos o ningún resultado en LinkedIn para esta marca en Google (perfil empresa/personas).",
                f"Búsqueda: site:linkedin.com {brand_serp_clause}",
                ["dataforseo", "google_serp"],
                category="off_page",
            )
        )

    # --- On-page / meta
    home_ok = home_status == 200 and bool((home_html or "").strip()) and not html_looks_blocked(home_html)
    checks.extend(build_onpage_basic_checks(onpage, home_ok=home_ok, home_status=home_status))
    checks.append(build_ai_crawlers_check(robots_txt))

    yt_ch_html = bool(onpage.get("youtube_channel"))
    yt_ch_serp = dfs.configured() and youtube_brand_hits > 0
    checks.append(
        _mk(
            "youtube_channel",
            "Canal de YouTube enlazado o visible en Google",
            74,
            "pass" if (yt_ch_html or yt_ch_serp) else "fail",
            "Hay enlaces a YouTube en la web o resultados en Google acotados a youtube.com."
            if (yt_ch_html or yt_ch_serp)
            else "No encontramos enlace en la home ni resultados site:youtube.com para la marca.",
            " · ".join(
                [x for x in [onpage.get("youtube_url") or "", f"SERP: site:youtube.com {brand_serp_clause}" if dfs.configured() else ""] if x]
            ),
            ["html", "google_serp"] + (["dataforseo"] if dfs.configured() else []),
            category="off_page",
        )
    )

    checks.extend(build_robots_sitemap_checks(robots_txt, origin, sitemap_ok, sitemap_where))

    llms_ok = (bool(llms_body.strip()) and len(llms_body.strip()) > 10) or (
        bool(llm_alt_body.strip()) and len(llm_alt_body.strip()) > 10
    )
    llms_fail_detail = (
        f"Publica /llms.txt (o /llm.txt) con políticas y rutas útiles. "
        f"Lectura recomendada: https://crecerank.com/pagina-de-instrucciones-para-ia/"
    )
    checks.append(
        _mk(
            "llms_txt",
            "Archivo llms.txt (o llm.txt)",
            54,
            "pass" if llms_ok else "fail",
            "Encontramos /llms.txt o /llm.txt con contenido."
            if llms_ok
            else "Recomendado para IA: publicar /llms.txt con políticas y rutas útiles.",
            f"{origin}/llms.txt · {origin}/llm.txt" if llms_ok else llms_fail_detail,
            ["http"],
            category="technical",
        )
    )

    checks.append(
        _mk(
            "schema_markup",
            "Schema markup (JSON-LD)",
            84,
            "pass" if onpage.get("schema_ld") else "fail",
            "Hay bloques application/ld+json."
            if onpage.get("schema_ld")
            else "No detectamos JSON-LD en la home.",
            "Añadí Organization, WebSite, BreadcrumbList según tu caso.",
            ["html"],
            category="technical",
        )
    )

    if not home_html:
        ph_st, ph_sum, ph_det = (
            "unknown",
            "No pudimos descargar la home para buscar cifras tipo plantilla.",
            "",
        )
    elif onpage.get("placeholder_stats"):
        ph_st, ph_sum, ph_det = (
            "fail",
            "En la home aparecen patrones tipo $0M+ o +0% (plantilla sin rellenar).",
            "Sustituí por métricas reales o quitá el bloque: las IAs penalizan señales de bajo control editorial.",
        )
    else:
        ph_st, ph_sum, ph_det = (
            "pass",
            "No detectamos en la home los patrones típicos de estadísticas vacías ($0M+, +0%).",
            "Revisión heurística del HTML descargado.",
        )
    # Blog enlazado desde la home (menú/pie): señal fuerte para citabilidad en IA.
    if not home_ok:
        blog_st, blog_sum, blog_det, blog_src = (
            "unknown",
            _HOME_UNREACHABLE.format(status=home_status or "sin respuesta"),
            "",
            ["html"],
        )
    else:
        from app.dashboard.geo_digest_credibility import find_linked_page

        _blog_link = re.compile(
            r"(blog|blogs|noticias|art[ií]culos|articles|recursos|resources|insights|gu[ií]as|guides|academy)",
            re.I,
        )
        blog_url, blog_how = find_linked_page(
            home_html or "",
            site_url=site_url,
            link_re=_blog_link,
            fallback_paths=(),
        )
        if blog_url and blog_how == "link":
            blog_st, blog_sum, blog_det, blog_src = (
                "pass",
                f"Encontramos un enlace al blog desde la home: {blog_url}",
                "",
                ["html", blog_url],
            )
        else:
            blog_st, blog_sum, blog_det, blog_src = (
                "fail",
                "No encontramos un blog enlazado desde la home (menú o pie).",
                "Publica un blog con guías o casos y enlázalo desde el menú o el pie. "
                "Las IA citan mejor marcas con contenido propio fácil de descubrir.",
                ["html"],
            )
    checks.append(
        _mk(
            "blog_on_home",
            "Blog enlazado desde la home",
            88,
            blog_st,
            blog_sum,
            blog_det,
            blog_src,
            category="content",
        )
    )

    checks.append(
        _mk(
            "content_placeholder_stats",
            "E-E-A-T: cifras creíbles en la home (sin plantillas vacías)",
            94,
            ph_st,
            ph_sum,
            ph_det,
            ["html"],
            category="content",
        )
    )

    checks.append(
        _mk(
            "faq_schema",
            "FAQs estructuradas (FAQPage)",
            83,
            "pass" if onpage.get("faq_schema") else "warn",
            "Detectamos tipo FAQPage en JSON-LD."
            if onpage.get("faq_schema")
            else "No hay FAQPage en JSON-LD; las FAQs ayudan en resultados y a modelos.",
            "",
            ["html"],
            category="content",
        )
    )

    if home_ok:
        checks.extend(
            build_jev_geo_checks(
                home_url=site_url,
                home_html=home_html,
                pricing_url=pricing_url,
                pricing_html=pricing_html,
            )
        )

    checks.sort(key=_sort_key)

    audit_summary = build_audit_summary_from_checks(checks)
    ai_crawler_access = build_ai_crawler_access(robots_txt)

    return {
        "url": site_url,
        "domain": domain,
        "brand_name_used": brand_name_for_serp,
        "dataforseo_configured": dfs.configured(),
        "checks": checks,
        "audit_summary": audit_summary,
        "ai_crawler_access": ai_crawler_access,
    }
