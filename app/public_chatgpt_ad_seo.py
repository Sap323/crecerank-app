"""URL, título y keywords propios para cada país de la biblioteca pública.

La galería embebida en WordPress sigue en /public/chatgpt-ads (noindex).
Cada país vive en /public/chatgpt-ads/pais/{slug} para que Google y los
buscadores de IA puedan citar esa página y no un filtro de JavaScript.
"""
from __future__ import annotations

import html
import json
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from app.setup.ai_logic import COUNTRY_NAMES

COUNTRY_PATH_PREFIX = "/public/chatgpt-ads/pais"
COUNTRIES_PATH = "/public/chatgpt-ads/paises"
SITEMAP_PATH = "/public/chatgpt-ads/sitemap.xml"
LIBRARY_HUB = "https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/"
OFFICIAL_PAIS = "https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais"


def ads_library_origin() -> str:
    """Host que sirve el HTML. app.crecerank.com reescribe rutas desconocidas a la SPA."""
    for key in ("PUBLIC_ADS_BASE_URL", "RENDER_EXTERNAL_URL", "BACKEND_URL"):
        value = (os.getenv(key) or "").strip().rstrip("/")
        if value:
            return value
    return "https://crecerank.onrender.com"


def country_slug(iso: str) -> str:
    name = COUNTRY_NAMES.get((iso or "").strip().upper(), "")
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    return slug


def _slug_index() -> Dict[str, str]:
    index: Dict[str, str] = {}
    for iso in COUNTRY_NAMES:
        slug = country_slug(iso)
        if slug:
            index[slug] = iso
    return index


SLUG_TO_ISO = _slug_index()


def country_iso_from_slug(slug: str) -> Optional[str]:
    return SLUG_TO_ISO.get((slug or "").strip().lower())


def country_path(iso: str) -> str:
    return f"{COUNTRY_PATH_PREFIX}/{country_slug(iso)}"


def country_url(iso: str, origin: Optional[str] = None) -> str:
    base = (origin or ads_library_origin()).rstrip("/")
    return f"{base}{country_path(iso)}"


def official_index_url() -> str:
    return f"{OFFICIAL_PAIS}/"


def official_country_url(iso: str) -> str:
    return f"{OFFICIAL_PAIS}/{country_slug(iso)}/"


def usable_advertiser_names(names: Sequence[str], limit: int = 5) -> List[str]:
    """Descarta marcas rotas o de una sola sílaba suelta, como un «Com» cortado."""
    clean: List[str] = []
    seen = set()
    for raw in names:
        name = str(raw or "").strip()
        key = name.casefold()
        if len(name) < 4 or key in seen:
            continue
        seen.add(key)
        clean.append(name)
        if len(clean) >= limit:
            break
    return clean


def _join_names(names: Sequence[str], conjunction: str = "y") -> str:
    clean = [name.strip() for name in names if name and name.strip()]
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]} {conjunction} {clean[1]}"
    return f"{', '.join(clean[:-1])} {conjunction} {clean[-1]}"


def observed_sentence(
    place: str,
    ads_count: int,
    advertiser_count: int,
    advertiser_names: Sequence[str] = (),
) -> str:
    """Frase que cambia cuando entran o salen anuncios del país."""
    ads_n = max(0, int(ads_count or 0))
    brands_n = max(0, int(advertiser_count or 0))
    names = _join_names(usable_advertiser_names(advertiser_names))
    if not ads_n:
        return (
            f"Todavía no hay creativos observados en {place}. "
            "Cuando aparezca uno, esta página muestra la marca, el texto y la fecha."
        )
    ads_word = "anuncio" if ads_n == 1 else "anuncios"
    brand_word = "marca" if brands_n == 1 else "marcas"
    sentence = f"En {place}, CreceRank registró {ads_n} {ads_word} de {brands_n} {brand_word}."
    if names:
        sentence += f" Entre ellas están {names}."
    return sentence


def _keywords(place: str) -> List[str]:
    """Frases exactas que se quieren posicionar, en minúsculas."""
    low = place.lower()
    return [
        f"anuncios en chatgpt {low}",
        "biblioteca de anuncios de chatgpt",
        f"chatgpt ads en {low}",
        f"publicidad chatgpt {low}",
    ]


def _copy(
    iso: str,
    *,
    ads_count: int,
    advertiser_count: int,
    advertiser_names: Sequence[str],
) -> Dict[str, Any]:
    place = COUNTRY_NAMES.get(iso.upper(), iso.upper())
    ads_n = max(0, int(ads_count or 0))
    brands_n = max(0, int(advertiser_count or 0))
    title = f"Anuncios en ChatGPT {place} | CreceRank"
    h1 = f"Biblioteca de anuncios de ChatGPT en {place}"
    description = (
        f"Anuncios en ChatGPT {place}. La biblioteca de anuncios de ChatGPT muestra marcas, textos y fechas "
        f"de los ChatGPT Ads en {place}."
    )
    observed = observed_sentence(place, ads_n, brands_n, advertiser_names)
    intro = (
        f"La biblioteca de anuncios de ChatGPT muestra los anuncios en ChatGPT {place}: "
        "la marca, el texto y la fecha de cada creativo. "
        f"{observed} "
        "Esos anuncios van debajo de la respuesta y no cambian lo que ChatGPT contesta. "
        "No es la biblioteca oficial de OpenAI."
    )
    faqs = [
        (
            f"¿Hay anuncios de ChatGPT en {place}?",
            f"Sí. Esta página reúne los anuncios que CreceRank observó en respuestas de ChatGPT para {place}. "
            "La cobertura depende de las búsquedas que medimos, así que puede faltar alguno.",
        ),
        (
            "¿Esta biblioteca es oficial de OpenAI?",
            "No. Es independiente. No muestra el gasto, el público ni el resultado de la campaña.",
        ),
        (
            f"¿Qué puedes ver de cada anuncio en {place}?",
            "El título, el texto, la marca, la categoría y las fechas en las que apareció.",
        ),
    ]
    return {
        "iso": iso.upper(),
        "slug": country_slug(iso),
        "lang": "es",
        "name": place,
        "title": title,
        "description": description,
        "keywords": _keywords(place),
        "h1": h1,
        "intro": intro,
        "faqs": [{"q": q, "a": a} for q, a in faqs],
        "faq_heading": f"Preguntas sobre anuncios de ChatGPT en {place}",
        "countries_label": "Anuncios de ChatGPT por país",
        "empty": f"Todavía no hay anuncios observados en {place}.",
    }


def build_country_seo(
    iso: str,
    *,
    ads_count: int = 0,
    advertiser_count: int = 0,
    advertiser_names: Sequence[str] = (),
    origin: Optional[str] = None,
) -> Dict[str, Any]:
    code = (iso or "").strip().upper()
    if code not in COUNTRY_NAMES:
        raise KeyError(code)
    seo = _copy(
        code,
        ads_count=ads_count,
        advertiser_count=advertiser_count,
        advertiser_names=advertiser_names,
    )
    base = (origin or ads_library_origin()).rstrip("/")
    seo["origin"] = base
    seo["canonical"] = official_country_url(code)
    seo["countries_url"] = official_index_url()
    return seo


def _esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _json_ld(data: Mapping[str, Any]) -> str:
    raw = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return raw


def _country_links(current_iso: str = "") -> str:
    current = (current_iso or "").upper()
    items = []
    for iso in sorted(COUNTRY_NAMES, key=lambda code: COUNTRY_NAMES[code].casefold()):
        label = COUNTRY_NAMES[iso]
        if iso == current:
            items.append(f'<span aria-current="page">{_esc(label)}</span>')
        else:
            items.append(f'<a href="{_esc(official_country_url(iso))}" target="_top">{_esc(label)}</a>')
    return '<nav class="country-nav" aria-label="Países">' + "".join(items) + "</nav>"


def country_paths_script() -> str:
    paths = {iso: country_path(iso) for iso in COUNTRY_NAMES}
    return "<script>window.COUNTRY_PATHS = " + json.dumps(paths, ensure_ascii=True) + ";</script>"


def _faq_html(seo: Mapping[str, Any]) -> str:
    blocks = []
    for item in seo["faqs"]:
        blocks.append(
            "<details>"
            f"<summary>{_esc(item['q'])}</summary>"
            f"<p>{_esc(item['a'])}</p>"
            "</details>"
        )
    return (
        '<section class="seo-faq">'
        f"<h2>{_esc(seo['faq_heading'])}</h2>"
        + "".join(blocks)
        + "</section>"
    )


def _ads_html(ads: Sequence[Mapping[str, Any]]) -> str:
    cards = []
    for ad in ads:
        title = ad.get("title") or "Sin título"
        body = ad.get("body") or ""
        category = ad.get("category_label") or ad.get("category") or ""
        advertiser = " · ".join(
            part for part in (ad.get("advertiser_name") or "", ad.get("advertiser_domain") or "") if part
        )
        cards.append(
            f'<article class="card" id="ad-{_esc(ad.get("id"))}">'
            f"<h2>{_esc(title)}</h2>"
            f"<p>{_esc(body)}</p>"
            + (f'<span class="chip">{_esc(category)}</span>' if category else "")
            + (f'<div class="meta">{_esc(advertiser)}</div>' if advertiser else "")
            + "</article>"
        )
    return "".join(cards)


def _graph(seo: Mapping[str, Any], ads: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    faq_entities = [
        {
            "@type": "Question",
            "name": item["q"],
            "acceptedAnswer": {"@type": "Answer", "text": item["a"]},
        }
        for item in seo["faqs"]
    ]
    item_list = [
        {
            "@type": "ListItem",
            "position": index,
            "name": ad.get("title") or ad.get("advertiser_name") or "Anuncio",
            "description": (ad.get("body") or "")[:280],
            "url": f"{seo['canonical']}#ad-{ad.get('id')}",
        }
        for index, ad in enumerate(ads, start=1)
        if ad.get("id")
    ]
    graph: List[Dict[str, Any]] = [
        {
            "@type": "CollectionPage",
            "name": seo["title"],
            "headline": seo["h1"],
            "description": seo["description"],
            "url": seo["canonical"],
            "inLanguage": seo["lang"],
            "keywords": ", ".join(seo["keywords"]),
            "isPartOf": {"@type": "WebSite", "name": "CreceRank", "url": "https://crecerank.com"},
            "about": {"@type": "Thing", "name": seo["h1"]},
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "Biblioteca de anuncios de ChatGPT",
                    "item": LIBRARY_HUB,
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": seo["name"],
                    "item": seo["canonical"],
                },
            ],
        },
        {"@type": "FAQPage", "mainEntity": faq_entities},
    ]
    if item_list:
        graph.append({"@type": "ItemList", "itemListElement": item_list})
    return {"@context": "https://schema.org", "@graph": graph}


def _head_tags(seo: Mapping[str, Any], ads: Sequence[Mapping[str, Any]]) -> str:
    keywords = ", ".join(seo["keywords"])
    locale = {"es": "es_ES", "en": "en_US", "pt": "pt_BR"}.get(seo["lang"], "es_ES")
    return "\n".join(
        [
            f'<link rel="canonical" href="{_esc(seo["canonical"])}">',
            f'<meta name="description" content="{_esc(seo["description"])}">',
            f'<meta name="keywords" content="{_esc(keywords)}">',
            f'<meta property="og:title" content="{_esc(seo["title"])}">',
            f'<meta property="og:description" content="{_esc(seo["description"])}">',
            f'<meta property="og:url" content="{_esc(seo["canonical"])}">',
            f'<meta property="og:type" content="website">',
            f'<meta property="og:locale" content="{locale}">',
            '<meta name="twitter:card" content="summary">',
            f'<meta name="twitter:title" content="{_esc(seo["title"])}">',
            f'<meta name="twitter:description" content="{_esc(seo["description"])}">',
            f'<script type="application/ld+json">{_json_ld(_graph(seo, ads))}</script>',
        ]
    )


def render_country_page(
    template: str,
    seo: Mapping[str, Any],
    ads: Sequence[Mapping[str, Any]],
) -> str:
    page = template.replace('<html lang="es">', f'<html lang="{_esc(seo["lang"])}">', 1)
    page = page.replace(
        '<meta name="robots" content="noindex">',
        '<meta name="robots" content="index, follow">',
        1,
    )
    page = page.replace("<title>Biblioteca de anuncios de ChatGPT</title>", f"<title>{_esc(seo['title'])}</title>", 1)
    page = page.replace("</head>", _head_tags(seo, ads) + "\n</head>", 1)
    hero = (
        '<header class="hero">'
        f'<p class="seo-note"><a href="{_esc(official_index_url())}">{_esc(seo["countries_label"])}</a>'
        f" · {_esc(seo['name'])}</p>"
        f"<h1>{_esc(seo['h1'])}</h1>"
        f"<p>{_esc(seo['intro'])}</p>"
        + _faq_html(seo)
        + "</header>"
    )
    page = page.replace(
        "<header class=\"hero\">\n      <h1>Anuncios de ChatGPT</h1>\n"
        "      <p>Creativos capturados en ChatGPT. Se actualizan solos a medida que Testing guarda anuncios nuevos.</p>\n"
        "    </header>",
        hero,
        1,
    )
    page = page.replace("<!--country-nav-->", _country_links(seo["iso"]), 1)
    page = page.replace(
        '<summary id="country-index-label">Anuncios de ChatGPT por país</summary>',
        f'<summary id="country-index-label">{_esc(seo["countries_label"])}</summary>',
        1,
    )
    if ads:
        grid = f'<section class="grid" id="grid">{_ads_html(ads)}</section>'
        page = page.replace('<div id="status" class="status">Cargando anuncios…</div>', '<div id="status" class="status" hidden>Cargando anuncios…</div>', 1)
    else:
        grid = '<section class="grid" id="grid" hidden></section>'
        page = page.replace(
            '<div id="status" class="status">Cargando anuncios…</div>',
            f'<div id="status" class="status">{_esc(seo["empty"])}</div>',
            1,
        )
    page = page.replace('<section class="grid" id="grid" hidden></section>', grid, 1)
    page = page.replace(
        "<body>",
        f'<body data-seo="1" data-country="{_esc(seo["iso"])}" data-countries-path="{_esc(COUNTRIES_PATH)}">',
        1,
    )
    page = page.replace(
        "  <script>\n    const PAGE_SIZE",
        country_paths_script() + "\n  <script>\n    const PAGE_SIZE",
        1,
    )
    return page


def render_gallery_nav(template: str) -> str:
    return template.replace("<!--country-nav-->", _country_links(""), 1)


def render_countries_index(
    coverage: Iterable[Mapping[str, Any]] = (),
    *,
    origin: Optional[str] = None,
) -> str:
    base = (origin or ads_library_origin()).rstrip("/")
    canonical = official_index_url()
    counts = {
        str(row.get("country") or "").upper(): row
        for row in coverage
        if row.get("country")
    }
    title = "Biblioteca de anuncios de ChatGPT | CreceRank"
    description = (
        "Biblioteca de anuncios de ChatGPT por país. "
        "Entra a un mercado y mira los anuncios en ChatGPT, los ChatGPT Ads y la publicidad ChatGPT que CreceRank observó."
    )
    keywords = "biblioteca de anuncios de chatgpt, anuncios en chatgpt, chatgpt ads, publicidad chatgpt"
    items = []
    for iso in sorted(COUNTRY_NAMES, key=lambda code: COUNTRY_NAMES[code].casefold()):
        row = counts.get(iso) or {}
        ads_n = int(row.get("ads") or 0)
        brands_n = int(row.get("advertisers") or 0)
        detail = f"{ads_n} anuncios · {brands_n} marcas" if ads_n else "Sin anuncios observados todavía"
        items.append(
            "<li>"
            f'<a href="{_esc(official_country_url(iso))}">{_esc(COUNTRY_NAMES[iso])}</a>'
            f"<span>{_esc(detail)}</span>"
            "</li>"
        )
    graph = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": description,
        "url": canonical,
        "inLanguage": "es",
        "keywords": keywords,
        "isPartOf": {"@type": "WebSite", "name": "CreceRank", "url": "https://crecerank.com"},
    }
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="index, follow">
  <title>{_esc(title)}</title>
  <link rel="canonical" href="{_esc(canonical)}">
  <meta name="description" content="{_esc(description)}">
  <meta name="keywords" content="{_esc(keywords)}">
  <meta property="og:title" content="{_esc(title)}">
  <meta property="og:description" content="{_esc(description)}">
  <meta property="og:url" content="{_esc(canonical)}">
  <script type="application/ld+json">{_json_ld(graph)}</script>
  <style>
    body {{ margin: 0; background: #f6f8f7; color: #10261f; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }}
    main {{ max-width: 760px; margin: 0 auto; padding: 32px 16px 64px; }}
    h1 {{ font-size: 32px; letter-spacing: -0.03em; margin: 0 0 12px; }}
    p {{ line-height: 1.5; color: #3d4f48; }}
    a {{ color: #0f766e; }}
    ul {{ list-style: none; padding: 0; margin: 24px 0 0; }}
    li {{ display: flex; justify-content: space-between; gap: 12px; padding: 12px 0; border-bottom: 1px solid #e4ece8; }}
    li span {{ color: #5b6b64; font-size: 14px; }}
  </style>
</head>
<body>
  <main>
    <p><a href="{_esc(LIBRARY_HUB)}">Biblioteca de anuncios de ChatGPT</a></p>
    <h1>Biblioteca de anuncios de ChatGPT</h1>
    <p>{_esc(description)}</p>
    <ul>
      {''.join(items)}
    </ul>
  </main>
</body>
</html>
"""


def render_sitemap(origin: Optional[str] = None) -> str:
    locs = [official_index_url()]
    locs.extend(
        official_country_url(iso) for iso in sorted(COUNTRY_NAMES, key=lambda code: country_slug(code))
    )
    body = "\n".join(f"  <url><loc>{_esc(loc)}</loc></url>" for loc in locs)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}\n"
        "</urlset>\n"
    )


def render_robots_txt(origin: Optional[str] = None) -> str:
    base = (origin or ads_library_origin()).rstrip("/")
    return "\n".join(
        [
            "User-agent: *",
            "Allow: /",
            "",
            f"Sitemap: {base}{SITEMAP_PATH}",
            "",
        ]
    )


def llms_ads_section(origin: Optional[str] = None) -> str:
    base = (origin or ads_library_origin()).rstrip("/")
    lines = [
        "## Biblioteca de anuncios de ChatGPT",
        "Cada país tiene su propia URL, título y keywords. Los anuncios se observaron dentro de ChatGPT. No es una biblioteca oficial de OpenAI.",
        f"- Índice: {official_index_url()}",
        f"- Mapa del sitio: {base}{SITEMAP_PATH}",
    ]
    for iso in sorted(COUNTRY_NAMES, key=lambda code: COUNTRY_NAMES[code].casefold()):
        lines.append(f"- {COUNTRY_NAMES[iso]}: {official_country_url(iso)}")
    return "\n".join(lines)
