"""Reglas puras del análisis de competidores en Testing.

No llama APIs. El servicio arma los datos y esta capa decide qué se repite,
qué es cola larga y qué listado sirve para escribir.
"""
from __future__ import annotations

import os
import re
import unicodedata
from html import unescape
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

MIN_DR = 30.0
MIN_OVERLAP = 2
TOP_COMPETITORS = 5
SITEMAP_URL_CAP = 1_000_000
SITEMAP_CHILD_CAP = 2_000
YES_AT = 0.72
NO_AT = 0.28

_SOCIAL_HOSTS = frozenset(
    {
        "facebook.com",
        "instagram.com",
        "twitter.com",
        "x.com",
        "linkedin.com",
        "youtube.com",
        "youtu.be",
        "pinterest.com",
        "tiktok.com",
        "t.co",
        "reddit.com",
        "redd.it",
        "quora.com",
        "discord.com",
        "discord.gg",
        "threads.net",
        "snapchat.com",
        "whatsapp.com",
        "t.me",
        "telegram.org",
        "telegram.me",
    }
)

_STOP = frozenset(
    {
        "de", "la", "el", "los", "las", "un", "una", "y", "o", "en", "para", "por", "con", "del", "al",
        "que", "su", "sus", "the", "and", "for", "with", "from", "your", "you", "of", "to", "in", "on",
        "da", "do", "das", "dos", "em", "com", "uma", "para", "que", "seu", "sua",
    }
)

_SKIP_SLUGS = frozenset({"index", "index.html", "home", "default", "page"})

_TYPE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("comparison", ("/vs", "-vs-", "vs-", "/compar", "alternativa", "alternative", "/versus", "compare", "competitor")),
    ("blog", ("/blog", "/articulo", "/articulos", "/article", "/noticia", "/news", "/post", "/guia", "/guias", "/guide", "/resources", "/recursos", "/learn", "/academy", "/insights", "/glossary", "/stories", "/magazine")),
    ("case", ("/caso", "/casos", "/case-study", "/case-studies", "/customers", "/clientes")),
    ("docs", ("/docs", "/ayuda", "/help", "/faq", "/soporte", "/support", "/kb")),
    ("product", ("/producto", "/product", "/pricing", "/precios", "/planes", "/plans", "/features", "/funciones", "/platform", "/solution", "/solucion", "/integrat", "/use-case", "/usecase")),
    ("category", ("/categoria", "/category", "/categorias", "/collections", "/coleccion")),
    ("local", ("/ciudad", "/ciudades", "/locations", "/sucursal", "/tiendas")),
)

_LISTICLE_WORD = re.compile(
    r"\b(mejores|melhores|best|migliori|meilleurs|beste|ranking|comparativa)\b",
    re.I,
)
_LISTICLE_TOP = re.compile(r"\btop\s*\d+\b", re.I)
_LISTICLE_PATH = re.compile(r"/(?:\d+-)?(?:best|mejores|melhores|top)-", re.I)
_CORPORATE_FIRST = frozenset(
    {
        "about", "about-us", "company", "empresa", "nosotros", "quienes-somos",
        "producto", "product", "products", "platform", "pricing", "precios",
        "planes", "plans", "solutions", "soluciones", "solution", "solucion",
        "features", "funciones", "feature", "contact", "contacto", "careers",
        "jobs", "legal", "privacy", "privacidad", "terms", "login", "signup",
        "sign-up", "app", "demo", "home", "customers", "clientes", "partners",
    }
)
_LOCALE_PREFIX = frozenset(
    {"es", "en", "pt", "fr", "de", "it", "es-es", "es-mx", "pt-br", "en-us", "en-gb"}
)
_NAV_ITEMS = frozenset(
    {
        "inicio", "home", "blog", "pricing", "precios", "login", "sign up", "signup",
        "contacto", "contact", "about", "producto", "product", "menu", "search",
    }
)


def host_of(value: str) -> str:
    raw = (value or "").strip().lower()
    if "://" in raw:
        raw = urlparse(raw).netloc or raw
    raw = raw.split("/")[0].split(":")[0]
    if raw.startswith("www."):
        raw = raw[4:]
    return raw


def fold(text: str) -> str:
    raw = unicodedata.normalize("NFKD", text or "")
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    raw = raw.lower()
    raw = re.sub(r"[^a-z0-9]+", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def select_top_competitors(
    rows: Sequence[Dict[str, Any]],
    brand_domain: str,
    *,
    limit: int = TOP_COMPETITORS,
) -> List[Dict[str, Any]]:
    brand = host_of(brand_domain)
    ordered = [r for r in (rows or []) if isinstance(r, dict)]

    def _vis(row: Dict[str, Any]) -> float:
        try:
            return float(row.get("visibility_pct") or 0)
        except (TypeError, ValueError):
            return 0.0

    def _pos(row: Dict[str, Any]) -> float:
        try:
            return float(row.get("avg_position") or 99)
        except (TypeError, ValueError):
            return 99.0

    ordered.sort(key=lambda r: (-_vis(r), _pos(r)))
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for row in ordered:
        dom = host_of(str(row.get("domain") or ""))
        if not dom or dom == brand or dom in seen:
            continue
        seen.add(dom)
        out.append(
            {
                "name": str(row.get("name") or dom)[:120],
                "domain": dom,
                "visibility_pct": _vis(row),
                "avg_position": row.get("avg_position"),
            }
        )
        if len(out) >= max(1, int(limit)):
            break
    return out


def _is_social(domain: str) -> bool:
    return any(domain == host or domain.endswith("." + host) for host in _SOCIAL_HOSTS)


def _http_url(value: Any) -> str:
    raw = str(value or "").strip()
    if raw.startswith(("http://", "https://")):
        return raw[:500]
    return ""


def example_backlink_url(item: Dict[str, Any]) -> str:
    direct = _http_url(item.get("url_from") or item.get("url"))
    if direct:
        return direct
    for key in ("referring_links", "backlinks_list"):
        nested = item.get(key)
        if not isinstance(nested, list):
            continue
        for child in nested:
            if isinstance(child, str):
                found = _http_url(child)
            elif isinstance(child, dict):
                found = _http_url(child.get("url_from") or child.get("url") or child.get("page"))
            else:
                found = ""
            if found:
                return found
    return ""


def parse_referring_domain(item: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    dom = host_of(str(item.get("domain") or item.get("domain_from") or item.get("target") or ""))
    if not dom or "." not in dom:
        return None
    pages = item.get("referring_pages")
    if pages is None:
        pages = item.get("backlinks") or 0
    try:
        pages_i = int(pages)
    except (TypeError, ValueError):
        pages_i = 0
    title = str(item.get("page_from_title") or item.get("title") or "").strip()
    return {
        "domain": dom,
        "pages": max(0, pages_i),
        "example_url": example_backlink_url(item),
        "example_title": title[:180],
    }


def shared_referring_domains(
    per_competitor: Dict[str, Sequence[Any]],
    competitors: Sequence[Dict[str, Any]],
    brand_domain: str,
    *,
    min_overlap: int = MIN_OVERLAP,
) -> List[Dict[str, Any]]:
    """Dominios que enlazan al menos a `min_overlap` competidores."""
    names = {c["domain"]: c.get("name") or c["domain"] for c in competitors if c.get("domain")}
    blocked = set(names) | {host_of(brand_domain)}
    bucket: Dict[str, Dict[str, Any]] = {}
    for comp_dom, items in (per_competitor or {}).items():
        comp = host_of(comp_dom)
        seen_local: set[str] = set()
        for item in items or []:
            parsed = parse_referring_domain(item)
            if not parsed:
                continue
            dom = parsed["domain"]
            if dom in seen_local or dom in blocked or _is_social(dom):
                continue
            seen_local.add(dom)
            slot = bucket.setdefault(
                dom,
                {"domain": dom, "competitors": [], "pages": 0, "example_url": "", "example_title": ""},
            )
            slot["competitors"].append({"domain": comp, "name": names.get(comp) or comp})
            slot["pages"] += parsed["pages"]
            if parsed["example_url"] and not slot["example_url"]:
                slot["example_url"] = parsed["example_url"]
                slot["example_title"] = parsed["example_title"]
    out = [row for row in bucket.values() if len(row["competitors"]) >= min_overlap]
    for row in out:
        row["overlap"] = len(row["competitors"])
    out.sort(key=lambda r: (-r["overlap"], -r["pages"], r["domain"]))
    return out


def apply_authority(
    rows: Sequence[Dict[str, Any]],
    ranks: Dict[str, Optional[float]],
    dr_by_domain: Dict[str, Optional[float]],
    *,
    min_dr: float = MIN_DR,
) -> List[Dict[str, Any]]:
    """Ahrefs DR si existe; si no, rank 0–100 de DataForSEO. Quedan los mayores a min_dr."""
    kept: List[Dict[str, Any]] = []
    for row in rows:
        dom = str(row.get("domain") or "")
        dr = dr_by_domain.get(dom)
        source = "ahrefs" if isinstance(dr, (int, float)) else None
        if source is None:
            dr = (ranks or {}).get(dom)
            source = "dataforseo" if isinstance(dr, (int, float)) else None
        if not isinstance(dr, (int, float)) or float(dr) <= min_dr:
            continue
        kept.append({**row, "dr": round(float(dr), 1), "dr_source": source})
    kept.sort(key=lambda r: (-int(r.get("overlap") or 0), -float(r["dr"]), r["domain"]))
    return kept


def content_type(url: str) -> str:
    path = (urlparse(url or "").path or "/").lower()
    if path in ("", "/"):
        return "home"
    for type_id, needles in _TYPE_RULES:
        if any(n in path for n in needles):
            return type_id
    return "other"


def phrase_from_url(url: str) -> str:
    path = urlparse(url or "").path or ""
    parts = [p for p in path.split("/") if p]
    if not parts:
        return ""
    slug = re.sub(r"\.(html?|php|aspx)$", "", parts[-1], flags=re.I)
    if slug.lower() in _SKIP_SLUGS:
        if len(parts) < 2:
            return ""
        slug = parts[-2]
    if re.fullmatch(r"\d+", slug):
        return ""
    phrase = fold(slug.replace("-", " ").replace("_", " "))
    words = [w for w in phrase.split() if w not in _STOP]
    if len(phrase) < 6 or len(words) < 2:
        return ""
    return phrase


def count_content_types(urls: Iterable[str]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for url in urls or []:
        kind = content_type(url)
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def common_content_types(per_site: Dict[str, Dict[str, int]]) -> List[Dict[str, Any]]:
    totals: Dict[str, Dict[str, int]] = {}
    for counts in per_site.values():
        for kind, n in (counts or {}).items():
            if kind == "home" or n <= 0:
                continue
            slot = totals.setdefault(kind, {"sites": 0, "urls": 0})
            slot["sites"] += 1
            slot["urls"] += int(n)
    out = [{"type": kind, **vals} for kind, vals in totals.items() if vals["sites"] >= 2]
    out.sort(key=lambda r: (-r["sites"], -r["urls"], r["type"]))
    return out


_SITEMAP_LINE = re.compile(r"(?im)^\s*Sitemap:\s*(\S+)")


def _dedupe_urls(urls: Iterable[str]) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for url in urls or []:
        if not url or url in seen:
            continue
        seen.add(url)
        out.append(url)
    return out


def load_competitor_sitemap(origin: str, fetch: Callable[[str], Tuple[int, str]]) -> Dict[str, Any]:
    """Todas las URLs del sitemap. Si /sitemap.xml no existe, usa las líneas Sitemap de robots.txt."""
    from app.dashboard.geo_digest_content import fetch_sitemap_urls

    primary = fetch_sitemap_urls(
        origin,
        max_urls=SITEMAP_URL_CAP,
        max_child_sitemaps=SITEMAP_CHILD_CAP,
        fetch=fetch,
    )
    if primary.get("urls"):
        urls = _dedupe_urls(primary.get("urls") or [])
        return {
            "urls": urls,
            "sitemap_url": primary.get("sitemap_url") or "",
            "truncated": bool(primary.get("truncated")),
        }

    status, robots = fetch(origin.rstrip("/") + "/robots.txt")
    declared: List[str] = []
    if status == 200:
        for match in _SITEMAP_LINE.finditer(robots or ""):
            url = (match.group(1) or "").strip()
            if url.startswith(("http://", "https://")) and url not in declared:
                declared.append(url)
    urls: List[str] = []
    found = ""
    truncated = False
    seen: set[str] = set()
    for sitemap_url in declared:
        if len(urls) >= SITEMAP_URL_CAP:
            truncated = True
            break
        part = fetch_sitemap_urls(
            origin,
            robots_txt=f"Sitemap: {sitemap_url}",
            max_urls=SITEMAP_URL_CAP - len(urls),
            max_child_sitemaps=SITEMAP_CHILD_CAP,
            fetch=fetch,
        )
        if not found:
            found = str(part.get("sitemap_url") or "")
        if part.get("truncated"):
            truncated = True
        for url in part.get("urls") or []:
            if url in seen:
                continue
            seen.add(url)
            urls.append(url)
            if len(urls) >= SITEMAP_URL_CAP:
                truncated = True
                break
    return {"urls": urls, "sitemap_url": found, "truncated": truncated}


def coverage_blob(urls: Iterable[str]) -> str:
    parts: List[str] = []
    for url in urls or []:
        path = urlparse(url or "").path or ""
        folded = fold(path.replace("-", " ").replace("_", " ").replace("/", " "))
        if folded:
            parts.append(folded)
    return " | ".join(parts)


def repeated_phrases(per_site_phrases: Dict[str, Sequence[str]]) -> List[Dict[str, Any]]:
    owners: Dict[str, set[str]] = {}
    for dom, phrases in (per_site_phrases or {}).items():
        for phrase in {p for p in phrases if p}:
            owners.setdefault(phrase, set()).add(dom)
    items = [
        {"keyword": phrase, "competitors": sorted(doms)}
        for phrase, doms in owners.items()
        if len(doms) >= 2
    ]
    items.sort(key=lambda r: (-len(r["competitors"]), r["keyword"]))
    return items


def _tokens(phrase: str) -> set[str]:
    return {w for w in fold(phrase).split() if w not in _STOP and len(w) > 2}


def cluster_keywords(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    clusters: List[Dict[str, Any]] = []
    for item in items or []:
        keyword = str(item.get("keyword") or "").strip()
        if not keyword:
            continue
        toks = _tokens(keyword) or set(fold(keyword).split())
        placed = None
        for cl in clusters:
            inter = toks & cl["tokens"]
            union = toks | cl["tokens"]
            jacc = (len(inter) / len(union)) if union else 0
            strong = [t for t in inter if len(t) > 3]
            if jacc >= 0.5 or len(strong) >= 2:
                placed = cl
                break
        if placed is None:
            clusters.append({"tokens": set(toks), "items": [dict(item)]})
        else:
            placed["items"].append(dict(item))
    out: List[Dict[str, Any]] = []
    for cl in clusters:
        ranked = sorted(
            cl["items"],
            key=lambda it: (-len(it.get("competitors") or []), len(str(it.get("keyword") or ""))),
        )
        out.append({"label": ranked[0]["keyword"], "keywords": ranked})
    out.sort(key=lambda c: (-len(c["keywords"]), c["label"]))
    return out


def is_covered(keyword: str, blobs: Sequence[str]) -> bool:
    norm = fold(keyword)
    if len(norm) < 8:
        return True
    return any(norm in (blob or "") for blob in blobs)


def long_tail_gaps(
    suggestions: Sequence[Dict[str, Any]],
    blobs: Sequence[str],
    *,
    min_words: int = 3,
    limit: int = 24,
) -> List[Dict[str, Any]]:
    seen: set[str] = set()
    out: List[Dict[str, Any]] = []
    for item in suggestions or []:
        if not isinstance(item, dict):
            continue
        kw = fold(str(item.get("keyword") or ""))
        if not kw or kw in seen or len(kw.split()) < min_words:
            continue
        if is_covered(kw, blobs):
            continue
        seen.add(kw)
        vol = item.get("search_volume")
        out.append({"keyword": kw, "search_volume": int(vol) if isinstance(vol, (int, float)) else None})
    out.sort(key=lambda r: (-(r["search_volume"] or 0), r["keyword"]))
    return out[: max(0, int(limit))]


def suggestion_seeds(category: str, clusters: Sequence[Dict[str, Any]], *, limit: int = 3) -> List[str]:
    seeds: List[str] = []
    cat = (category or "").strip()
    folded_cat = fold(cat)
    if cat:
        seeds.append(cat[:80])
    for cl in clusters or []:
        label = str(cl.get("label") or "").strip()
        if not label or fold(label) == folded_cat:
            continue
        if len(fold(label).split()) < 2:
            continue
        seeds.append(label[:80])
        if len(seeds) >= limit:
            break
    return seeds[:limit]


def listicle_queries(category: str, lang: str, year: int) -> List[str]:
    cat = re.sub(r"\s+", " ", (category or "").strip())
    if not cat:
        return []
    code = (lang or "es").split("-")[0].lower()
    if code == "pt":
        return [f"melhores {cat}", f"melhores {cat} {year}"]
    if code == "en":
        return [f"best {cat}", f"best {cat} {year}"]
    if code == "fr":
        return [f"meilleurs {cat}", f"meilleurs {cat} {year}"]
    if code == "de":
        return [f"beste {cat}", f"beste {cat} {year}"]
    if code == "it":
        return [f"migliori {cat}", f"migliori {cat} {year}"]
    return [f"mejores {cat}", f"mejores {cat} {year}"]


def is_listicle(title: str, url: str) -> bool:
    text = f"{title or ''} {urlparse(url or '').path}"
    if _LISTICLE_WORD.search(text) or _LISTICLE_TOP.search(text):
        return True
    return bool(_LISTICLE_PATH.search(url or ""))


def _path_parts(url: str) -> List[str]:
    parts = [p for p in (urlparse(url or "").path or "/").split("/") if p]
    while parts and parts[0].lower() in _LOCALE_PREFIX:
        parts = parts[1:]
    return parts


def is_corporate_page(url: str) -> bool:
    """Home, producto o una URL de un solo tramo que no es un listado editorial."""
    parts = _path_parts(url)
    if not parts:
        return True
    if parts[0].lower() in _CORPORATE_FIRST:
        return True
    if len(parts) == 1 and not is_listicle("", url):
        return True
    return False


def site_label(domain: str) -> str:
    host = host_of(domain)
    label = host.split(".")[0] if host else ""
    if not label:
        return host or (domain or "").strip()
    return label[:1].upper() + label[1:]


def listing_snippet(text: str, title: str) -> str:
    body = re.sub(r"\s+", " ", text or "").strip()
    head = (title or "").strip()
    if head and body.lower().startswith(head.lower()[:40]):
        body = body[len(head):].lstrip(" .:-–—|")
    body = body[:420].strip()
    if len(body) < 60:
        return ""
    cut = max(body.rfind(". "), body.rfind("? "), body.rfind("! "))
    if cut >= 80:
        body = body[: cut + 1].strip()
    return body


def _named_items(html: str) -> List[str]:
    frag = article_fragment(html or "")
    items: List[str] = []
    for raw in re.findall(r"<li\b[^>]*>(.*?)</li>", frag, flags=re.I | re.S):
        bit = re.sub(r"\s+", " ", _plain_bit(raw)).strip(" .:-")
        if not bit or bit.endswith("?"):
            continue
        if fold(bit) in _NAV_ITEMS:
            continue
        words = bit.split()
        if len(bit) < 4 or len(bit) > 80 or len(words) > 6:
            continue
        items.append(bit)
        if len(items) >= 4:
            break
    return items


def listing_angle(html: str, title: str) -> Dict[str, str]:
    names = _named_items(html)
    excerpt = listing_snippet(readable_text(html) if html else "", title)
    return {"names": ", ".join(names), "excerpt": excerpt}


def listing_targets(
    rows: Sequence[Dict[str, Any]],
    *,
    competitor_domains: Iterable[str],
    brand_domain: str,
    shared_domains: Iterable[str],
) -> List[Dict[str, Any]]:
    blocked = {host_of(d) for d in competitor_domains if d}
    blocked.add(host_of(brand_domain))
    blocked.discard("")
    shared = {host_of(d) for d in shared_domains if d}
    seen: set[str] = set()
    out: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        title = str(row.get("title") or "").strip()
        dom = host_of(str(row.get("domain") or url))
        if not url or not dom or dom in blocked or _is_social(dom) or is_corporate_page(url):
            continue
        if any(dom == b or dom.endswith("." + b) for b in blocked):
            continue
        if not is_listicle(title, url):
            continue
        key = url.split("?")[0].rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "title": title[:240],
                "url": url,
                "domain": dom,
                "position": row.get("position"),
                "links_competitors": dom in shared,
            }
        )
    return out


def _casual_title(title: str, fallback: str) -> str:
    text = re.sub(r"\s+", " ", (title or "").strip())
    return text.strip("\"'«»“”") or fallback


def outreach_email(
    *,
    brand_name: str,
    category: str,
    title: str,
    url: str,
    lang: str,
    site_name: str = "",
    names: str = "",
    excerpt: str = "",
) -> Dict[str, str]:
    """Correo corto. El título entra de pasada. La URL, el sitio y el extracto quedan fuera."""
    del url, site_name, names, excerpt
    brand = (brand_name or "nuestra marca").strip()
    cat = (category or "la categoría").strip()
    code = (lang or "es").split("-")[0].lower()
    if code == "en":
        page = _casual_title(title, "that list")
        return {
            "subject": f"Your piece {page}",
            "body": (
                f"Hi,\n\n"
                f"I read your piece {page}. A list like that takes time, and I don't want to add to it.\n\n"
                f"At {brand} we work on {cat}, and we're not in it. "
                "If you update it later, I can send a couple of lines and you can see if we fit. "
                "If this isn't a good time, that's fine.\n\n"
                "Thanks for reading.\n"
            ),
        }
    if code == "pt":
        page = _casual_title(title, "essa lista")
        return {
            "subject": f"Vi sua nota {page}",
            "body": (
                f"Olá,\n\n"
                f"Vi sua nota {page}. Montar uma lista assim dá trabalho, e não quero te dar mais trabalho.\n\n"
                f"Na {brand} trabalhamos com {cat} e não aparecemos nela. "
                "Se forem atualizar depois, mando duas linhas e vocês veem se faz sentido. "
                "Se agora não for a hora, tudo bem.\n\n"
                "Obrigado por ler.\n"
            ),
        }
    page = _casual_title(title, "esa nota")
    return {
        "subject": f"Vi tu nota {page}",
        "body": (
            f"Hola,\n\n"
            f"Vi tu nota {page}. Armar una lista así lleva tiempo, y no quiero sumarte trabajo.\n\n"
            f"En {brand} trabajamos en {cat} y no aparecemos. "
            "Si más adelante la actualizan, les cuento en un par de líneas y ustedes ven si encaja. "
            "Si ahora no es el momento, está bien.\n\n"
            "Gracias por leer.\n"
        ),
    }


def jev_questions() -> Dict[str, Dict[str, Any]]:
    def noul(instructions: str, yes: str, no: str) -> Dict[str, Any]:
        return {
            "type": "noul",
            "instructions": instructions,
            "criteria": {"true": yes, "false": no},
        }

    return {
        "direct_answer": noul(
            "¿La mayoría de las páginas responde la consulta en los primeros párrafos?",
            "El inicio dice la respuesta a la keyword.",
            "Hay que leer mucho antes de encontrar la respuesta.",
        ),
        "original_data": noul(
            "¿La mayoría incluye cifras, estudios o datos propios?",
            "Hay números, una fuente o un dato que no es una opinión genérica.",
            "No hay cifras ni datos propios.",
        ),
        "comparison": noul(
            "¿La mayoría compara varias opciones?",
            "Hay una comparación entre alternativas.",
            "Habla de una sola cosa, sin comparar.",
        ),
        "concrete_examples": noul(
            "¿El texto da ejemplos concretos, casos o una lista de herramientas o pasos, aunque esté más abajo del inicio?",
            "Hay un ejemplo, un caso, un paso o una lista de opciones concretas.",
            "No hay ejemplos, casos ni una lista de opciones en ninguna parte del texto.",
        ),
        "named_expert": noul(
            "¿El texto identifica un autor o un experto con nombre, aunque sea en la firma (Por Nombre)?",
            "Hay un nombre de persona o de equipo responsable.",
            "En ninguna parte del texto se sabe quién escribió la página.",
        ),
        "faq": noul(
            "¿El texto tiene preguntas frecuentes, aunque el bloque esté al final del extracto?",
            "Hay un bloque de preguntas y respuestas.",
            "No aparece un FAQ ni en el inicio ni más abajo.",
        ),
        "local_angle": noul(
            "¿La mayoría menciona un país, una ciudad o un mercado local?",
            "El texto nombra un lugar o un mercado concreto.",
            "Podría publicarse en cualquier país sin cambiar una palabra.",
        ),
        "thin": noul(
            "¿La mayoría es genérica y una marca chica podría superarla con un ángulo más concreto?",
            "El texto no tiene un dato, un caso o un ángulo difícil de copiar.",
            "El texto tiene sustancia propia.",
        ),
    }


def _noul(answers: Dict[str, Any], key: str) -> Optional[float]:
    cell = answers.get(key) if isinstance(answers, dict) else None
    if not isinstance(cell, dict):
        return None
    val = cell.get("noul")
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    return float(val)


def interpret_jev(answers: Dict[str, Any]) -> Dict[str, List[str]]:
    yes_at = float(os.getenv("JEV_NOUL_YES", str(YES_AT)))
    no_at = float(os.getenv("JEV_NOUL_NO", str(NO_AT)))
    why: List[str] = []
    missing: List[str] = []
    for key in ("direct_answer", "original_data", "comparison", "concrete_examples", "named_expert", "faq", "local_angle"):
        score = _noul(answers, key)
        if score is None:
            continue
        if score >= yes_at:
            why.append(key)
        elif score <= no_at:
            missing.append(key)
    thin = _noul(answers, "thin")
    if thin is not None and thin >= yes_at:
        missing.append("thin")
    return {"why": why, "missing": missing}


_AUTHOR_LINE = re.compile(
    r"\b(?:Por|Written by|Autor(?:a)?)\s+"
    r"([A-ZÁÉÍÓÚÜÑ][a-záéíóúüñ.'’-]{1,24}(?:\s+[A-ZÁÉÍÓÚÜÑ][a-záéíóúüñ.'’-]{1,24}){0,3})"
)
_META_AUTHOR = re.compile(
    r"<meta\b[^>]*\b(?:name|property)=[\"'](?:author|article:author)[\"'][^>]*\bcontent=[\"']([^\"']+)[\"']"
    r"|<meta\b[^>]*\bcontent=[\"']([^\"']+)[\"'][^>]*\b(?:name|property)=[\"'](?:author|article:author)[\"']",
    re.I,
)
_JSON_AUTHOR = re.compile(
    r'"author"\s*:\s*\{[^{}]{0,400}"name"\s*:\s*"([^"]{2,80})"',
    re.I,
)
_FAQ_RE = re.compile(r"preguntas frecuentes|frequently asked|preguntas y respuestas|\bfaq\b", re.I)
_EXAMPLE_RE = re.compile(r"por ejemplo|case study|caso de éxito|caso real|\be\.g\.", re.I)
_LI_RE = re.compile(r"<li\b[^>]*>(.*?)</li>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")


def _plain_bit(html_bit: str) -> str:
    text = _TAG_RE.sub(" ", html_bit or "")
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


_ARTICLE_RE = re.compile(r"<article\b[^>]*>(.*)</article>", re.I | re.S)
_MAIN_RE = re.compile(r"<main\b[^>]*>(.*)</main>", re.I | re.S)
_NOISE_RE = re.compile(
    r"<(script|style|noscript|svg|nav)\b[^>]*>.*?</\1>",
    re.I | re.S,
)


def article_fragment(html: str) -> str:
    """El cuerpo del post, sin el menú que se come los primeros miles de caracteres."""
    raw = html or ""
    match = _ARTICLE_RE.search(raw)
    if match and len(_plain_bit(match.group(1))) > 400:
        return match.group(1)
    match = _MAIN_RE.search(raw)
    if match and len(_plain_bit(match.group(1))) > 400:
        return match.group(1)
    return raw


def readable_text(html: str, *, limit: int = 20000) -> str:
    fragment = _NOISE_RE.sub(" ", article_fragment(html))
    fragment = _NOISE_RE.sub(" ", fragment)
    text = _plain_bit(fragment)
    return text[: max(0, int(limit))]


def page_signals(html: str, text: str) -> Dict[str, bool]:
    """Hechos del artículo, no del menú ni del primer pantallazo."""
    body = text or ""
    raw = html or ""
    fragment = article_fragment(raw)
    author = bool(_AUTHOR_LINE.search(body) or _META_AUTHOR.search(raw) or _JSON_AUTHOR.search(raw))
    faq = bool(_FAQ_RE.search(body) or _FAQ_RE.search(fragment) or "FAQPage" in fragment or "FAQPage" in raw)
    long_items = sum(1 for bit in _LI_RE.findall(fragment) if len(_plain_bit(bit)) >= 40)
    numbered = len(re.findall(r"(?:^|[.\n]\s|\s)\d{1,2}[.)]\s+\S", body))
    examples = bool(_EXAMPLE_RE.search(body) or long_items >= 3 or numbered >= 3)
    return {"author": author, "faq": faq, "examples": examples}


def _at_least_half(signals: Sequence[Dict[str, Any]], key: str) -> bool:
    rows = [s for s in signals if isinstance(s, dict)]
    if not rows:
        return False
    return sum(1 for s in rows if s.get(key)) * 2 >= len(rows)


def reconcile_gap(jev_read: Dict[str, List[str]], signals: Sequence[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Si la página muestra autor, FAQ o ejemplos, eso no puede figurar como falta."""
    observed = {
        "named_expert": _at_least_half(signals, "author"),
        "faq": _at_least_half(signals, "faq"),
        "concrete_examples": _at_least_half(signals, "examples"),
    }
    why = list(jev_read.get("why") or [])
    missing: List[str] = []
    substantial = observed["concrete_examples"] or observed["faq"] or observed["named_expert"]
    for key in jev_read.get("missing") or []:
        if key == "thin" and substantial:
            continue
        if observed.get(key):
            continue
        missing.append(key)
    for key, present in observed.items():
        if present and key not in why:
            why.append(key)
    return {"why": why, "missing": missing}


def article_excerpt(text: str) -> str:
    """Inicio, y también el bloque de FAQ o de ejemplos si está más abajo."""
    body = re.sub(r"\s+", " ", text or "").strip()
    if not body:
        return ""
    parts = [body[:900]]
    faq = _FAQ_RE.search(body)
    if faq and faq.start() > 700:
        parts.append(body[max(0, faq.start() - 40) : faq.start() + 700])
    example = _EXAMPLE_RE.search(body)
    if example and example.start() > 700:
        parts.append(body[example.start() : example.start() + 500])
    if len(body) > 2200:
        parts.append(body[1500:2300])
    out: List[str] = []
    for part in parts:
        if part and part not in out:
            out.append(part)
    return "\n...\n".join(out)[:2200]


def jev_state(keyword: str, pages: Sequence[Dict[str, str]]) -> str:
    chunks = [f"KEYWORD: {keyword}"]
    for i, page in enumerate(pages, start=1):
        chunks.append(
            f"\nPAGE {i} URL: {page.get('url') or ''}\n"
            f"TITLE: {page.get('title') or ''}\n"
            f"TEXT:\n{article_excerpt(page.get('text') or '')}"
        )
    return "\n".join(chunks)[:8000]


def category_for_brand(keywords: Sequence[str], official_name: str, url: str, override: str) -> str:
    text = re.sub(r"\s+", " ", (override or "").strip())
    if text:
        return text[:120]
    for kw in keywords or []:
        cleaned = re.sub(r"\s+", " ", str(kw or "").strip())
        if cleaned:
            return cleaned[:120]
    name = re.sub(r"\s+", " ", (official_name or "").strip())
    if name:
        return name[:120]
    return host_of(url)[:120]
