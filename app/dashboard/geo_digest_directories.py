"""
Digest GEO · directorios donde la marca debería aparecer, inferidos de las fuentes que citan las IAs.

Flujo: fuentes citadas (últimos análisis) → hosts que son directorios / comparadores / listados →
agrupar por host y ordenar por citas → verificar con `site:host "marca"` si la marca ya está → recomendar los que faltan.
"""
from __future__ import annotations

import logging
import os
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import urlparse

from app.dashboard import dataforseo_client as dfs
from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.scan_api_costs import pricing_config

logger = logging.getLogger(__name__)

MAX_DIRECTORIES_TO_CHECK = 8
MAX_DIRECTORY_ITEMS = 3

# host → (nombre, tipo, URL para darse de alta o reclamar perfil)
KNOWN_DIRECTORIES: Dict[str, Dict[str, str]] = {
    "g2.com": {"name": "G2", "kind": "software", "signup_url": "https://sell.g2.com/claim-your-profile"},
    "capterra.com": {"name": "Capterra", "kind": "software", "signup_url": "https://www.capterra.com/vendors/sign-up"},
    "getapp.com": {"name": "GetApp", "kind": "software", "signup_url": "https://www.gartner.com/en/digital-markets/get-listed"},
    "softwareadvice.com": {"name": "Software Advice", "kind": "software", "signup_url": "https://www.gartner.com/en/digital-markets/get-listed"},
    "trustradius.com": {"name": "TrustRadius", "kind": "software", "signup_url": "https://www.trustradius.com/vendors"},
    "producthunt.com": {"name": "Product Hunt", "kind": "software", "signup_url": "https://www.producthunt.com/posts/new"},
    "alternativeto.net": {"name": "AlternativeTo", "kind": "software", "signup_url": "https://alternativeto.net/manage/new-item/"},
    "saashub.com": {"name": "SaaSHub", "kind": "software", "signup_url": "https://www.saashub.com/submit"},
    "crunchbase.com": {"name": "Crunchbase", "kind": "company", "signup_url": "https://www.crunchbase.com/add-new"},
    "clutch.co": {"name": "Clutch", "kind": "agency", "signup_url": "https://clutch.co/get-listed"},
    "designrush.com": {"name": "DesignRush", "kind": "agency", "signup_url": "https://www.designrush.com/agency/get-listed"},
    "agencyspotter.com": {"name": "Agency Spotter", "kind": "agency", "signup_url": "https://www.agencyspotter.com/agencies/new"},
    "goodfirms.co": {"name": "GoodFirms", "kind": "agency", "signup_url": "https://www.goodfirms.co/get-listed"},
    "sortlist.com": {"name": "Sortlist", "kind": "agency", "signup_url": "https://www.sortlist.com/agency"},
    "sortlist.es": {"name": "Sortlist", "kind": "agency", "signup_url": "https://www.sortlist.es/agencia"},
    "upcity.com": {"name": "UpCity", "kind": "agency", "signup_url": "https://upcity.com/get-listed"},
    "trustpilot.com": {"name": "Trustpilot", "kind": "reviews", "signup_url": "https://business.trustpilot.com/signup"},
    "yelp.com": {"name": "Yelp", "kind": "local", "signup_url": "https://biz.yelp.com/"},
    "tripadvisor.com": {"name": "Tripadvisor", "kind": "local", "signup_url": "https://www.tripadvisor.com/Owners"},
    "tripadvisor.es": {"name": "Tripadvisor", "kind": "local", "signup_url": "https://www.tripadvisor.es/Owners"},
    "foursquare.com": {"name": "Foursquare", "kind": "local", "signup_url": "https://business.foursquare.com/"},
    "google.com": {"name": "Google Business Profile", "kind": "local", "signup_url": "https://business.google.com/"},
    "maps.google.com": {"name": "Google Business Profile", "kind": "local", "signup_url": "https://business.google.com/"},
    "bing.com": {"name": "Bing Places", "kind": "local", "signup_url": "https://www.bingplaces.com/"},
    "paginasamarillas.es": {"name": "Páginas Amarillas", "kind": "local", "signup_url": "https://www.paginasamarillas.es/"},
    "paginasamarillas.com": {"name": "Páginas Amarillas", "kind": "local", "signup_url": "https://www.paginasamarillas.com/"},
    "cylex.es": {"name": "Cylex", "kind": "local", "signup_url": "https://www.cylex.es/"},
    "europages.com": {"name": "Europages", "kind": "b2b", "signup_url": "https://www.europages.com/"},
    "kompass.com": {"name": "Kompass", "kind": "b2b", "signup_url": "https://www.kompass.com/"},
    "thomasnet.com": {"name": "Thomasnet", "kind": "b2b", "signup_url": "https://business.thomasnet.com/"},
    "houzz.com": {"name": "Houzz", "kind": "local", "signup_url": "https://www.houzz.com/pro"},
    "houzz.es": {"name": "Houzz", "kind": "local", "signup_url": "https://www.houzz.es/pro"},
    "doctoralia.com": {"name": "Doctoralia", "kind": "health", "signup_url": "https://pro.doctoralia.com/"},
    "doctoralia.es": {"name": "Doctoralia", "kind": "health", "signup_url": "https://pro.doctoralia.es/"},
    "zocdoc.com": {"name": "Zocdoc", "kind": "health", "signup_url": "https://www.zocdoc.com/join"},
    "glassdoor.com": {"name": "Glassdoor", "kind": "company", "signup_url": "https://www.glassdoor.com/employers/"},
    "gartner.com": {"name": "Gartner Peer Insights", "kind": "software", "signup_url": "https://www.gartner.com/reviews/vendor-portal"},
    "appsumo.com": {"name": "AppSumo", "kind": "software", "signup_url": "https://sell.appsumo.com/"},
    "wellfound.com": {"name": "Wellfound", "kind": "company", "signup_url": "https://wellfound.com/recruit"},
    "f6s.com": {"name": "F6S", "kind": "company", "signup_url": "https://www.f6s.com/"},
    "b2bstack.com.br": {"name": "B2B Stack", "kind": "software", "signup_url": "https://www.b2bstack.com.br/"},
    "comparasoftware.com": {"name": "ComparaSoftware", "kind": "software", "signup_url": "https://www.comparasoftware.com/"},
    "softwaresuggest.com": {"name": "SoftwareSuggest", "kind": "software", "signup_url": "https://www.softwaresuggest.com/vendors"},
    "guiadeempresas.com": {"name": "Guía de Empresas", "kind": "local", "signup_url": ""},
}

# Hosts que nunca son “directorio para darse de alta” aunque listen marcas.
_EXCLUDED_HOSTS = (
    "wikipedia.org",
    "wikidata.org",
    "reddit.com",
    "youtube.com",
    "youtu.be",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "twitter.com",
    "x.com",
    "quora.com",
    "medium.com",
    "amazon.",
    "mercadolibre.",
    "ebay.",
    "github.com",
    "apple.com",
    "play.google.com",
)

# Host que “es” un directorio/comparador (aeo-rankings.com, site-reviews.io, comparador-x.es).
# Límites de palabra: “preview” o “hubspot” no cuentan.
_HOST_HINTS = re.compile(
    r"(?<![a-z])(?:director(?:y|io|ios)?|listados?|listings?|reviews?|opiniones?|comparador|compara|rankings?|marketplace|catalog(?:o|ue)?)(?![a-z])",
    re.I,
)
# Solo rutas de alta/listado. /company/, /profile/ o /reviews/ en un sitio de marca no son un directorio.
_PATH_HINTS = re.compile(
    r"/(?:directory|directorio|directorios|listings?|listados?|vendors?|vendor|marketplace|catalog(?:o|ue)?|catalogue)/[^/?#]+",
    re.I,
)
# Medios y sitios de empresa: no son un lugar para darse de alta, aunque la URL tenga /companies/ o /directory/.
_CORPORATE_OR_MEDIA_HOSTS = (
    "forbes.com",
    "techradar.com",
    "cnet.com",
    "techcrunch.com",
    "theverge.com",
    "wired.com",
    "bbc.com",
    "bbc.co.uk",
    "cnn.com",
    "nytimes.com",
    "reuters.com",
    "bloomberg.com",
    "infobae.com",
    "lanacion.com.ar",
    "clarin.com",
    "elpais.com",
    "businessinsider.com",
    "zdnet.com",
    "pcmag.com",
    "tomsguide.com",
    "digitaltrends.com",
    "hubspot.com",
    "hubspot.es",
    "semrush.com",
    "ahrefs.com",
    "moz.com",
    "searchenginejournal.com",
    "searchengineland.com",
    "wordstream.com",
    "neilpatel.com",
    "backlinko.com",
)
# “Ya estás listado”: nombres tipo toolify / aitop10 / directorio, sin agarrar marcas (hubspot, preview).
_BACKLINK_DIR_HINTS = re.compile(
    r"(?:^|[-_])(?:tools?|top\d+|directori|listings?|listados?|catalog|rankings?|reviews?|compar|alternativ)",
    re.I,
)
# Artículos / blogs: aunque sean “mejores X”, no son un lugar donde darse de alta.
_ARTICLE_PATH = re.compile(r"/(blog|blogs|articulos|artículos|articles|post|posts|news|noticias|guia|guias|guide|guides|recursos|resources|academy|lessons|es/blog|en/blog)(/|$)", re.I)


def _host(url: str) -> str:
    try:
        h = (urlparse(url if url.startswith("http") else f"https://{url}").netloc or "").lower().split(":")[0]
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def _root_host(host: str) -> str:
    parts = [p for p in (host or "").split(".") if p]
    if len(parts) <= 2:
        return host
    # dominios con ccTLD compuesto (.com.br, .co.uk, .com.ar)
    if parts[-2] in ("com", "co", "org", "net", "gov", "edu") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _is_corporate_or_media_host(host: str) -> bool:
    root = _root_host(host)
    for blocked in _CORPORATE_OR_MEDIA_HOSTS:
        if root == blocked or root.endswith("." + blocked) or host == blocked or host.endswith("." + blocked):
            return True
    return False


def known_directory(host: str) -> Optional[Dict[str, str]]:
    h = (host or "").lower()
    if h in KNOWN_DIRECTORIES:
        return KNOWN_DIRECTORIES[h]
    root = _root_host(h)
    if root in KNOWN_DIRECTORIES:
        return KNOWN_DIRECTORIES[root]
    return None


def classify_directory_url(url: str, *, brand_domain: str = "") -> Optional[Dict[str, Any]]:
    """
    None si la URL no parece directorio/comparador. Si sí:
    {host, name, kind, signup_url, known: bool}.
    """
    host = _host(url)
    if not host:
        return None
    if brand_domain and (host == brand_domain or host.endswith("." + brand_domain)):
        return None
    if any(host == ex or host.endswith(ex) or (ex.endswith(".") and ex in host) for ex in _EXCLUDED_HOSTS):
        return None
    known = known_directory(host)
    if known:
        # Google: solo cuenta como GBP si la URL es de Maps / business.
        if _root_host(host) == "google.com" and "maps" not in url.lower() and "business" not in url.lower():
            return None
        return {"host": _root_host(host), "name": known["name"], "kind": known["kind"], "signup_url": known.get("signup_url", ""), "known": True}
    if _is_corporate_or_media_host(host):
        return None
    path = ""
    try:
        path = urlparse(url).path or ""
    except Exception:
        pass
    if _ARTICLE_PATH.search(path):
        return None
    root = _root_host(host)
    label = root.split(".")[0]
    if _HOST_HINTS.search(label):
        return {"host": root, "name": label[:1].upper() + label[1:], "kind": "listing", "signup_url": f"https://{root}/", "known": False, "confidence": "medium"}
    if _PATH_HINTS.search(path):
        return {"host": root, "name": label[:1].upper() + label[1:], "kind": "listing", "signup_url": f"https://{root}/", "known": False, "confidence": "low"}
    return None


def aggregate_directory_candidates(
    sources: Sequence[Dict[str, Any]],
    *,
    brand_domain: str,
) -> List[Dict[str, Any]]:
    """Agrupa fuentes citadas por host de directorio. Ordena por citas (desc) y conocidos primero."""
    by_host: Dict[str, Dict[str, Any]] = {}
    providers: Dict[str, set] = defaultdict(set)
    for src in sources or []:
        url = str(src.get("url") or "").strip()
        if not url:
            continue
        cls = classify_directory_url(url, brand_domain=brand_domain)
        if not cls:
            continue
        row = by_host.get(cls["host"])
        try:
            cites = int(src.get("citation_count") or 1)
        except (TypeError, ValueError):
            cites = 1
        if row is None:
            row = {**cls, "citation_count": 0, "sample_urls": [], "sample_titles": []}
            by_host[cls["host"]] = row
        row["citation_count"] += max(1, cites)
        if len(row["sample_urls"]) < 2 and url not in row["sample_urls"]:
            row["sample_urls"].append(url)
            title = str(src.get("title") or src.get("label") or "").strip()
            if title:
                row["sample_titles"].append(title[:120])
        raw_p = src.get("providers")
        if isinstance(raw_p, list):
            providers[cls["host"]].update(str(p) for p in raw_p if p)
        elif isinstance(raw_p, str) and raw_p.strip():
            providers[cls["host"]].add(raw_p.strip())
    out = list(by_host.values())
    for row in out:
        row["providers"] = sorted(providers.get(row["host"], set()))[:8]
    out.sort(key=lambda r: (0 if r.get("known") else 1, -int(r.get("citation_count") or 0), r["host"]))
    return out


def _fold(text: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", t.lower())


def brand_tokens_from(brand_name: str, brand_domain: str) -> List[str]:
    """Tokens compactos para reconocer la marca en URL/título: “Loop Studio” → loopstudio, loopstudio.dev → loopstudio."""
    out: List[str] = []
    for raw in (brand_name, (brand_domain or "").split(".")[0]):
        f = _fold(raw)
        if len(f) >= 4 and f not in out:
            out.append(f)
    return out


def brand_listed_on_host(
    host: str,
    *,
    brand_clause: str,
    country_iso: str,
    brand_tokens: Sequence[str] = (),
    serp_fn: Callable[..., Optional[Dict[str, Any]]] = dfs.serp_google_organic,
) -> Dict[str, Any]:
    """
    `site:host "marca"` en Google. {checked, listed, evidence_url, results}.
    Google a veces ignora las comillas: si hay brand_tokens, la URL o el título del resultado deben contener la marca.
    """
    if not dfs.configured():
        return {"checked": False, "listed": None, "evidence_url": "", "results": 0}
    loc, lang = dfs.ads_location_language(country_iso)
    serp = serp_fn(f"site:{host} {brand_clause}", loc, lang, 10, timeout_s=float(os.getenv("GEO_DIGEST_SERP_TIMEOUT", "60")))
    if serp is None:
        return {"checked": False, "listed": None, "evidence_url": "", "results": 0}
    top = dfs.extract_organic_top10(serp)
    evidence = ""
    toks = [t for t in brand_tokens if t]
    for row in top:
        u = str(row.get("url") or "")
        if not (host in _host(u) or _root_host(_host(u)) == host):
            continue
        if toks:
            hay = _fold(u) + _fold(row.get("title") or "")
            if not any(t in hay for t in toks):
                continue
        evidence = u
        break
    return {"checked": True, "listed": bool(evidence), "evidence_url": evidence, "results": len(top)}


# ---------------------------------------------------------------------------
# Contacto / alta en el directorio
# ---------------------------------------------------------------------------

_SUBMIT_HINT = re.compile(
    r"(submit|add[-_ ]?(your|a|new)?[-_ ]?(site|tool|listing|company|business|product)?|get[-_ ]?listed|list[-_ ]?your|"
    r"claim|vendor|for[-_ ]?business|partner|advertis|suggest|sugerir|agregar|a[ñn]adir|alta|registr|inscri|proponer|"
    r"publicar|anunciar|empresas?$|negocios?$)",
    re.I,
)
_CONTACT_HINT = re.compile(r"(contact|contacto|contatto|kontakt|contato|about|sobre|acerca|nosotros|quienes|team|equipo)", re.I)
_ANCHOR_RE = re.compile(r"<a\b[^>]*href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EMAIL_SKIP = re.compile(r"(example|sentry|wixpress|\.png$|\.jpg$|\.svg$|noreply|no-reply|@[0-9])", re.I)
_TAG_RE = re.compile(r"<[^>]+>")


def _abs(base: str, href: str) -> str:
    href = (href or "").strip()
    if not href or href.lower().startswith(("javascript:", "tel:", "data:")):
        return ""
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return base.rstrip("/") + href
    return base.rstrip("/") + "/" + href


def _pick_email(html: str, host: str) -> str:
    seen: List[str] = []
    for m in _EMAIL_RE.finditer(html or ""):
        e = m.group(0).strip(".").lower()
        if _EMAIL_SKIP.search(e) or e in seen:
            continue
        seen.append(e)
    if not seen:
        return ""
    root = _root_host(host)
    same = [e for e in seen if e.split("@", 1)[1].endswith(root)]
    pool = same or seen
    for pref in ("hello@", "hola@", "info@", "contact@", "contacto@", "support@", "team@", "editor@", "press@"):
        for e in pool:
            if e.startswith(pref):
                return e
    return pool[0]


def find_directory_contact(host: str, *, fetch: Optional[Callable[..., Any]] = None) -> Dict[str, str]:
    """
    Busca cómo pedir el alta en un directorio: link de “submit / get listed / agregar empresa”,
    si no página de contacto, y un correo si aparece. {contact_url, contact_kind, contact_email}.
    Máximo 3 requests (home + /contact + /contacto).
    """
    out = {"contact_url": "", "contact_kind": "", "contact_email": ""}
    if not host:
        return out
    if fetch is None:
        from app.dashboard.geo_recommendations import _BROWSER_HEADERS, _fetch_url_text

        def fetch(url: str) -> Any:  # type: ignore[misc]
            return _fetch_url_text(url, 8.0, headers=_BROWSER_HEADERS)

    base = f"https://{host}"
    try:
        status, html = fetch(base)
    except Exception:
        status, html = 0, ""
    if (status != 200 or not html) and not host.startswith("www."):
        try:
            status, html = fetch(f"https://www.{host}")
            if status == 200 and html:
                base = f"https://www.{host}"
        except Exception:
            status, html = 0, ""
    if status != 200 or not html:
        return out

    submit_url = contact_url = ""
    for m in _ANCHOR_RE.finditer(html):
        href, inner = m.group(1), _TAG_RE.sub(" ", m.group(2) or "")
        text = re.sub(r"\s+", " ", inner).strip()[:80]
        if href.lower().startswith("mailto:"):
            if not out["contact_email"]:
                e = href[7:].split("?")[0].strip().lower()
                if e and not _EMAIL_SKIP.search(e):
                    out["contact_email"] = e
            continue
        url = _abs(base, href)
        if not url or _host(url) and _root_host(_host(url)) != _root_host(host):
            continue
        path = urlparse(url).path or "/"
        if path in ("", "/") or _ARTICLE_PATH.search(path):
            continue
        segs = [s for s in path.split("/") if s]
        if len(segs) > 3 or len(path) > 60:
            continue  # artículos y URLs largas no son formularios de alta
        blob = f"{' '.join(segs[-2:])} {text}"
        if not submit_url and _SUBMIT_HINT.search(blob):
            submit_url = url
        elif not contact_url and _CONTACT_HINT.search(blob):
            contact_url = url
        if submit_url and contact_url:
            break

    if not out["contact_email"]:
        out["contact_email"] = _pick_email(html, host)

    if submit_url:
        out["contact_url"], out["contact_kind"] = submit_url, "submit"
    elif contact_url:
        out["contact_url"], out["contact_kind"] = contact_url, "contact"
    else:
        for path in ("/contact", "/contacto"):
            try:
                st, body = fetch(base + path)
            except Exception:
                continue
            if st == 200 and body and len(body) > 500:
                out["contact_url"], out["contact_kind"] = base + path, "contact"
                if not out["contact_email"]:
                    out["contact_email"] = _pick_email(body, host)
                break
    # Si la página de contacto existe y aún no hay correo, probamos leerlo ahí (1 request extra).
    if out["contact_url"] and not out["contact_email"] and out["contact_kind"] == "contact":
        try:
            st, body = fetch(out["contact_url"])
            if st == 200 and body:
                out["contact_email"] = _pick_email(body, host)
        except Exception:
            pass
    return out


# ---------------------------------------------------------------------------
# Backlinks: ¿el directorio ya enlaza a la marca? (Ahrefs → DataForSEO)
# ---------------------------------------------------------------------------


def fetch_brand_referring_domains(brand_domain: str) -> Dict[str, Any]:
    """
    Dominios que enlazan a la marca. Ahrefs primero; si no hay créditos/config, DataForSEO backlinks.
    {domains: {root_host: {backlinks, first_seen}}, provider, cost: {ahrefs_units, dfseo_usd}, warnings, available}
    Google Search Console no expone el informe de enlaces por API, por eso no se usa acá.
    """
    from app.dashboard.ahrefs_client import ahrefs_api_configured, fetch_referring_domains as ahrefs_refdomains

    out: Dict[str, Any] = {"domains": {}, "provider": None, "cost": {"ahrefs_units": 0.0, "dfseo_usd": 0.0}, "warnings": [], "available": False}
    dom = (brand_domain or "").strip().lower()
    if not dom:
        return out
    if ahrefs_api_configured():
        ah = ahrefs_refdomains(dom)
        out["cost"]["ahrefs_units"] = float(ah.get("units") or 0)
        if ah.get("items"):
            for it in ah["items"]:
                root = _root_host(str(it.get("domain") or ""))
                if root:
                    row = out["domains"].setdefault(root, {"backlinks": 0, "first_seen": None})
                    row["backlinks"] += int(it.get("links_to_target") or 1)
                    row["first_seen"] = row["first_seen"] or it.get("first_seen")
            out["provider"], out["available"] = "ahrefs", True
            return out
        err = str(ah.get("error") or "")
        if err:
            out["warnings"].append(
                "Ahrefs sin créditos (403): backlinks tomados de DataForSEO." if "403" in err else f"Ahrefs backlinks falló ({err}); se usa DataForSEO."
            )
    if dfs.configured():
        items = dfs.fetch_referring_domains(dom, limit=1000)
        out["cost"]["dfseo_usd"] = float(pricing_config().get("dataforseo_other_usd_per_request") or 0.02)
        for it in items:
            root = _root_host(str(it.get("domain") or ""))
            if root:
                row = out["domains"].setdefault(root, {"backlinks": 0, "first_seen": None})
                row["backlinks"] += int(it.get("backlinks") or 1)
                row["first_seen"] = row["first_seen"] or it.get("first_seen")
        out["provider"], out["available"] = "dataforseo", True
        if not items:
            out["warnings"].append("Sin dominios de referencia en DataForSEO para la marca (o sin backlinks aún).")
    else:
        out["warnings"].append("Sin Ahrefs ni DataForSEO: no pudimos verificar backlinks; se usa búsqueda site: como aproximación.")
    return out


def backlink_from_host(host: str, refdomains: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    root = _root_host(host)
    if root in refdomains:
        return refdomains[root]
    for dom, row in refdomains.items():
        if dom.endswith("." + root) or root.endswith("." + dom):
            return row
    return None


def listed_directories_from_backlinks(refdomains: Dict[str, Dict[str, Any]], *, brand_domain: str, limit: int = 12) -> List[Dict[str, Any]]:
    """Directorios/listados que ya enlazan a la marca (según heurística de host), para mostrarlos como “ya estás”."""
    out: List[Dict[str, Any]] = []
    for host, row in sorted(refdomains.items(), key=lambda kv: -int(kv[1].get("backlinks") or 0)):
        cls = classify_directory_url(f"https://{host}/", brand_domain=brand_domain)
        if not cls:
            # “Ya estás” solo si el host parece directorio/listado (o un .tools). No marcas ni medios.
            if any(host == ex or host.endswith(ex) for ex in _EXCLUDED_HOSTS if not ex.endswith(".")):
                continue
            if _is_corporate_or_media_host(host):
                continue
            label = _root_host(host).split(".")[0]
            if not (_HOST_HINTS.search(label) or _BACKLINK_DIR_HINTS.search(label) or host.endswith(".tools") or "directori" in label):
                continue
            cls = {"host": _root_host(host), "name": label[:1].upper() + label[1:], "kind": "listing", "signup_url": f"https://{_root_host(host)}/", "known": False, "confidence": "low"}
        out.append({**cls, "citation_count": 0, "sample_urls": [], "sample_titles": [], "providers": [], "source": "backlink", "backlinks": row.get("backlinks"), "first_seen": row.get("first_seen")})
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Fallback: directorios de referencia por tipo de negocio (cuando las citas/SERP no alcanzan)
# ---------------------------------------------------------------------------

_KIND_MARKERS = {
    "software": ("software", "herramienta", "herramientas", "tool", "tools", "saas", "app", "plataforma", "platform", "crm", "erp", "ia", "ai"),
    "agency": ("agencia", "agencias", "agency", "consultora", "consultoría", "consultoria", "estudio", "marketing", "seo", "diseño", "design"),
    "local": ("restaurante", "clínica", "clinica", "dentista", "hotel", "tienda", "peluquería", "gimnasio", "taller", "cerca", "near me", "delivery", "abogado", "abogados"),
}
_FALLBACK_BY_KIND = {
    "software": ("g2.com", "capterra.com", "producthunt.com", "getapp.com", "alternativeto.net", "saashub.com"),
    "agency": ("clutch.co", "sortlist.com", "designrush.com", "goodfirms.co", "upcity.com"),
    "local": ("google.com", "yelp.com", "tripadvisor.com", "foursquare.com"),
    "company": ("crunchbase.com", "trustpilot.com", "glassdoor.com"),
}


def directory_payload_allowed(payload: Dict[str, Any]) -> bool:
    """False si la recomendación guardada es un sitio de empresa o un medio, no un directorio/listado."""
    host = str((payload or {}).get("host") or "").strip().lower()
    if not host:
        return False
    if known_directory(host):
        return True
    if _is_corporate_or_media_host(host):
        return False
    urls = [str(u) for u in (payload.get("sample_urls") or []) if u]
    if urls and any(classify_directory_url(url) for url in urls):
        return True
    if not urls and classify_directory_url(f"https://{host}/"):
        return True
    # “Ya estás” en un listado tipo toolify: no es un sitio corporate, aunque la home no tenga /directory/.
    if payload.get("source") == "backlink":
        label = _root_host(host).split(".")[0]
        return bool(_BACKLINK_DIR_HINTS.search(label) or _HOST_HINTS.search(label) or host.endswith(".tools") or "directori" in label)
    return False


def infer_brand_kind(keywords: Sequence[str], brand_name: str = "") -> str:
    """software | agency | local | company según las keywords del setup."""
    blob = _fold(" ".join([str(k) for k in keywords] + [brand_name or ""]))
    scores = {k: sum(1 for m in marks if m in blob) for k, marks in _KIND_MARKERS.items()}
    best = max(scores, key=lambda k: scores[k]) if scores else "company"
    return best if scores.get(best, 0) > 0 else "company"


def fallback_directory_candidates(kind: str, *, exclude_hosts: Sequence[str], need: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    excl = {h for h in exclude_hosts}
    for host in _FALLBACK_BY_KIND.get(kind, ()) + _FALLBACK_BY_KIND["company"]:
        if len(out) >= need:
            break
        if host in excl:
            continue
        known = KNOWN_DIRECTORIES.get(host)
        if not known:
            continue
        excl.add(host)
        out.append(
            {
                "host": host,
                "name": known["name"],
                "kind": known["kind"],
                "signup_url": known.get("signup_url", ""),
                "known": True,
                "source": "fallback",
                "citation_count": 0,
                "sample_urls": [],
                "sample_titles": [],
                "providers": [],
            }
        )
    return out


def build_directory_recommendations(
    sources: Sequence[Dict[str, Any]],
    *,
    brand_domain: str,
    brand_clause: str,
    country_iso: str,
    english: bool,
    brand_name: str = "",
    brand_kind: Optional[str] = None,
    max_check: int = MAX_DIRECTORIES_TO_CHECK,
    max_items: int = MAX_DIRECTORY_ITEMS,
    serp_fn: Callable[..., Optional[Dict[str, Any]]] = dfs.serp_google_organic,
    progress: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    contact_fn: Optional[Callable[[str], Dict[str, str]]] = None,
    refdomains_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    {items: [...], meta, cost, warnings}.
    Verificación de “ya estás listado” = el directorio enlaza a la marca (backlinks Ahrefs → DataForSEO).
    Solo si no hay datos de backlinks se usa `site:host "marca"` como aproximación (listed_method="serp").
    Se verifican hasta `max_check` candidatos (citas de IA + SERP). Quedan `max_items` recomendaciones (no listados)
    + los ya listados (incluidos los directorios que ya enlazan según backlinks). Si no alcanzan, se completa con
    directorios de referencia según `brand_kind` (source="fallback"), también verificados.
    """
    candidates = aggregate_directory_candidates(sources, brand_domain=brand_domain)[: max(1, int(max_check))]
    tokens = brand_tokens_from(brand_name, brand_domain)
    warnings: List[str] = []
    cost = {"dfseo_usd": 0.0, "ahrefs_units": 0.0}
    serp_price = float(pricing_config().get("dataforseo_serp_usd_per_request") or 0.002)

    bl = (refdomains_fn or fetch_brand_referring_domains)(brand_domain)
    refdomains: Dict[str, Dict[str, Any]] = dict(bl.get("domains") or {})
    backlinks_available = bool(bl.get("available"))
    cost["dfseo_usd"] += float((bl.get("cost") or {}).get("dfseo_usd") or 0)
    cost["ahrefs_units"] += float((bl.get("cost") or {}).get("ahrefs_units") or 0)
    warnings.extend(bl.get("warnings") or [])
    if not candidates:
        warnings.append(
            "Las IAs no citaron directorios ni comparadores en los últimos análisis de esta marca; se recomiendan directorios de referencia."
            if not english
            else "AI assistants did not cite any directory or comparison site in the latest analyses; showing reference directories."
        )
    if not dfs.configured():
        warnings.append("DataForSEO no configurado: no pudimos verificar si la marca ya está listada.")

    def _check(cand: Dict[str, Any]) -> Dict[str, Any]:
        if backlinks_available:
            hit = backlink_from_host(cand["host"], refdomains)
            chk = {
                "checked": True,
                "listed": hit is not None,
                "evidence_url": "",
                "listed_method": "backlink",
                "backlinks": int(hit.get("backlinks") or 0) if hit else 0,
                "first_seen": hit.get("first_seen") if hit else None,
            }
        else:
            chk = brand_listed_on_host(
                cand["host"], brand_clause=brand_clause, country_iso=country_iso, brand_tokens=tokens, serp_fn=serp_fn
            )
            chk["listed_method"] = "serp" if chk.get("checked") else None
            if chk.get("checked"):
                cost["dfseo_usd"] += serp_price
        contact = {"contact_url": "", "contact_kind": "", "contact_email": ""}
        if chk.get("listed") is not True:
            try:
                contact = (contact_fn or find_directory_contact)(cand["host"]) or contact
            except Exception:
                logger.exception("geo-digest directory contact lookup failed for %s", cand.get("host"))
        return {
            **cand,
            "listed": chk.get("listed"),
            "listed_checked": bool(chk.get("checked")),
            "listed_method": chk.get("listed_method"),
            "backlinks": chk.get("backlinks"),
            "first_seen": chk.get("first_seen"),
            "evidence_url": chk.get("evidence_url") or "",
            **contact,
            "why": _why(cand, english=english),
        }

    items: List[Dict[str, Any]] = []
    for i, cand in enumerate(candidates):
        if progress:
            try:
                progress("directories", {"total": len(candidates), "done": i})
            except Exception:
                pass
        items.append(_check(cand))

    def _order(r: Dict[str, Any]):
        listed = r.get("listed")
        rank = 0 if listed is False else (1 if listed is None else 2)
        return (rank, 0 if r.get("known") else 1, -int(r.get("citation_count") or 0))

    items.sort(key=_order)
    meta = {
        "candidates": len(candidates),
        "checked": sum(1 for r in items if r.get("listed_checked")),
        "missing": sum(1 for r in items if r.get("listed") is False),
        "listed": sum(1 for r in items if r.get("listed") is True),
        "fallback": 0,
    }
    recommended = [r for r in items if r.get("listed") is not True][: max(0, int(max_items))]
    already = [r for r in items if r.get("listed") is True]

    # Completar con directorios de referencia del rubro hasta llegar a max_items recomendaciones.
    if len(recommended) < int(max_items):
        kind = brand_kind or "company"
        used = [r["host"] for r in items]
        for cand in fallback_directory_candidates(kind, exclude_hosts=used, need=int(max_items) * 2):
            if len(recommended) >= int(max_items):
                break
            row = _check(cand)
            if row.get("listed") is True:
                already.append(row)
                meta["listed"] += 1
            else:
                recommended.append(row)
                meta["fallback"] += 1
            if row.get("listed_checked"):
                meta["checked"] += 1
        meta["brand_kind"] = kind

    # Directorios que ya enlazan a la marca (backlinks) y no estaban entre los candidatos: “ya estás en…”.
    if backlinks_available:
        seen_hosts = {r["host"] for r in recommended + already}
        for cand in listed_directories_from_backlinks(refdomains, brand_domain=brand_domain):
            if cand["host"] in seen_hosts:
                continue
            seen_hosts.add(cand["host"])
            already.append(
                {
                    **cand,
                    "listed": True,
                    "listed_checked": True,
                    "listed_method": "backlink",
                    "evidence_url": "",
                    "contact_url": "",
                    "contact_kind": "",
                    "contact_email": "",
                    "why": _why(cand, english=english),
                }
            )
            meta["listed"] += 1
    meta["backlinks_provider"] = bl.get("provider")
    meta["referring_domains"] = len(refdomains)

    items = recommended + already
    meta["recommended"] = len(recommended)
    return {
        "items": items,
        "meta": meta,
        "cost": cost,
        "warnings": warnings,
    }


def _why(cand: Dict[str, Any], *, english: bool) -> str:
    n = int(cand.get("citation_count") or 0)
    name = cand.get("name") or cand.get("host")
    provs = cand.get("providers") or []
    prov_txt = ", ".join(provs[:3])
    if cand.get("source") == "backlink":
        n_bl = int(cand.get("backlinks") or 0)
        sure = bool(cand.get("known")) or cand.get("confidence") == "medium"
        if english:
            tail = "you are listed there." if sure else "you are most likely listed there."
            return f"{name} already links to your site ({n_bl} backlink(s)): {tail}"
        tail = "ya estás listado ahí." if sure else "muy probablemente ya estás listado ahí."
        return f"{name} ya enlaza a tu sitio ({n_bl} backlink(s)): {tail}"
    if cand.get("source") == "fallback":
        kind = cand.get("kind") or "company"
        if english:
            return f"{name} is a reference directory for {kind} that AI assistants often cite; your brand is not there."
        kind_es = {"software": "software", "agency": "agencias", "local": "negocios locales", "reviews": "reseñas", "company": "empresas"}.get(kind, kind)
        return f"{name} es un directorio de referencia de {kind_es} que las IAs suelen citar; tu marca no aparece."
    if "google" in provs and len(provs) == 1:
        return (
            f"{name} ranks in Google's top 10 for your keywords and your brand is not listed there."
            if english
            else f"{name} está en el Top 10 de Google para tus keywords y tu marca no figura ahí."
        )
    if english:
        base = f"AI assistants cited {name} {n} time(s) when answering your prompts"
        return base + (f" ({prov_txt})." if prov_txt else ".")
    base = f"Las IAs citaron {name} {n} vez/veces al responder tus prompts"
    return base + (f" ({prov_txt})." if prov_txt else ".")


__all__ = [
    "KNOWN_DIRECTORIES",
    "aggregate_directory_candidates",
    "brand_listed_on_host",
    "build_directory_recommendations",
    "classify_directory_url",
    "domain_from_brand_url",
    "fetch_brand_referring_domains",
    "find_directory_contact",
    "infer_brand_kind",
]
