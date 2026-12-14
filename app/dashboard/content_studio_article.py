"""Assemble SEO/GEO HTML from a structured article payload."""
from __future__ import annotations

import copy
import hashlib
import html
import json
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.dashboard.content_studio_analyze import count_words
from app.dashboard.content_studio_humanizer import humanize_heading, humanize_text


def _t(s: Any) -> str:
    return humanize_text(str(s or "").strip())


def _h(s: Any) -> str:
    return html.escape(_t(s))


_FACT_EMPHASIS = re.compile(
    r"\b(\d[\d.,]*\s*(?:%|m2|m²|hs|horas?|días?|pesos?|USD|EUR|años?|manos?)?)\b",
    re.I,
)
_BOLD_MARK = re.compile(r"__([^_]{1,80})__")
_BOLD_STOP = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "lo", "al", "del",
    "de", "en", "y", "o", "u", "e", "que", "qué", "como", "cómo", "no", "si", "sí",
    "para", "por", "con", "sin", "su", "sus", "tu", "tus", "mi", "mis",
    "mientras", "cuando", "donde", "dónde", "aunque", "pero", "más", "mas",
    "ya", "eso", "esa", "ese", "este", "esta", "estos", "estas", "entre",
    "sobre", "según", "segun", "durante", "antes", "después", "despues",
    "luego", "entonces", "además", "ademas", "también", "tambien",
    "diferencia", "the", "a", "an", "and", "or", "but", "if", "when", "while",
    "this", "that", "these", "those", "to", "of", "in", "on", "at", "for",
    "from", "with", "without", "as", "by", "into", "over", "under",
    "difference", "however", "therefore", "although",
}
_MIN_TLDR_WORDS = 28
_TEAM_AUTHOR = re.compile(
    r"\b(equipo|team|editorial|staff|redacci[oó]n|crecerank|crece rank)\b",
    re.I,
)
_FIRST_ES = (
    "Camila", "Martín", "Valentina", "Diego", "Lucía", "Andrés", "Sofía",
    "Nicolás", "Elena", "Javier", "Paula", "Tomás", "Mariana", "Felipe",
    "Carolina", "Gonzalo", "Inés", "Mateo", "Florencia", "Santiago",
)
_LAST_ES = (
    "Herrera", "Ruiz", "Castro", "Molina", "Vega", "Navarro", "Rojas",
    "Peña", "Silva", "Ortega", "Benítez", "Aguilar", "Paredes", "Ibáñez",
    "Sosa", "Reyes", "Cabrera", "Luna",
)
_FIRST_EN = (
    "Maya", "Jordan", "Priya", "Owen", "Elena", "Marcus", "Nadia", "Leo",
    "Hannah", "Kai", "Sofia", "Noah",
)
_LAST_EN = (
    "Chen", "Hale", "Shah", "Brooks", "Vargas", "Reed", "Okoye", "Klein",
    "Patel", "Nguyen", "Diaz", "Walsh",
)
_ROLES_ES = ("Editora", "Periodista", "Consultora", "Investigador")
_ROLES_EN = ("Editor", "Industry reporter", "Researcher", "Contributor")


def _letters(word: str) -> str:
    return re.sub(r"[^\wáéíóúüñ]", "", word or "", flags=re.I)


def is_useful_bold_span(span: str) -> bool:
    """Keep numbers, places, or a 2-6 word recommendation. Drop articles and syllables."""
    s = (span or "").strip()
    if not s or len(s) > 48:
        return False
    words = s.split()
    if not words or len(words) > 6:
        return False
    if re.search(r"\d", s):
        return True
    content = [w for w in words if _letters(w).lower() not in _BOLD_STOP]
    if not content:
        return False
    if len(words) == 1:
        letters = _letters(words[0])
        if letters.lower() in _BOLD_STOP:
            return False
        if letters.isupper() and 2 <= len(letters) <= 5:
            return True
        return bool(letters[:1].isupper() and len(letters) >= 5)
    if (
        len(words) == 2
        and _letters(words[0]).lower() in _BOLD_STOP
        and _letters(words[1]).lower() in _BOLD_STOP
    ):
        return False
    return True


def _apply_underscore_bold(text: str) -> str:
    def _repl(match: re.Match[str]) -> str:
        span = match.group(1)
        after = text[match.end() : match.end() + 1]
        if after and after.isalnum():
            return span
        if not is_useful_bold_span(span):
            return span
        return f"<strong>{span}</strong>"

    return _BOLD_MARK.sub(_repl, text)


def _inject_emphasis(text: str) -> str:
    raw = (text or "").strip()
    if not raw or "__" in raw:
        return raw
    match = _FACT_EMPHASIS.search(raw)
    if not match:
        return raw
    span = match.group(1).strip()
    if not span or len(span.split()) > 4:
        return raw
    return raw.replace(span, f"__{span}__", 1)


def _rich(s: Any) -> str:
    text = html.escape(_inject_emphasis(_t(s)))
    text = _apply_underscore_bold(text)
    text = re.sub(
        r"(?<![\w>])(\d+(?:[.,]\d+)?\s*%|\d{1,3}(?:[.\s]\d{3})+(?:\s*(?:millones|billion|million))?)(?![\w<])",
        r"<strong>\1</strong>",
        text,
    )
    return text


def _author_seed(*parts: str) -> int:
    raw = "|".join(str(p or "") for p in parts)
    return int(hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8], 16)


def invent_person_author(
    *,
    keyword: str = "",
    brand: str = "",
    country: str = "",
    english: bool = False,
) -> Dict[str, Any]:
    i = _author_seed(keyword, brand, country, "en" if english else "es")
    if english:
        first = _FIRST_EN[i % len(_FIRST_EN)]
        last = _LAST_EN[(i // 11) % len(_LAST_EN)]
        role = _ROLES_EN[i % len(_ROLES_EN)]
        topic = keyword or "this market"
        place = country or "the region"
        bio = f"{first} writes practical guides for people comparing {topic} in {place}."
    else:
        first = _FIRST_ES[i % len(_FIRST_ES)]
        last = _LAST_ES[(i // 11) % len(_LAST_ES)]
        role = _ROLES_ES[i % len(_ROLES_ES)]
        topic = keyword or "estas opciones"
        place = country or "la región"
        bio = f"{first} escribe guías prácticas para quien compara {topic} en {place}."
    return {
        "name": f"{first} {last}",
        "role": role,
        "bio": bio,
        "links": list(_EXAMPLE_AUTHOR_LINKS),
    }


def is_team_author_name(name: str) -> bool:
    raw = (name or "").strip()
    if not raw:
        return True
    if _TEAM_AUTHOR.search(raw):
        return True
    return len(raw.split()) < 2


def ensure_person_author(
    author: Any,
    *,
    keyword: str = "",
    brand: str = "",
    country: str = "",
    english: bool = False,
    site_authors: Any = None,
    allow_example_links: bool = True,
    allow_invent: bool = True,
) -> Dict[str, Any]:
    site = pick_site_author(site_authors, brand=brand, country=country, english=english)
    if site:
        return site
    # Si pedimos autores del sitio (lista, aunque vacía), no inventamos ni reciclamos nombres inventados.
    if site_authors is not None:
        allow_invent = False
    base = dict(author) if isinstance(author, dict) else {}
    name = str(base.get("name") or "").strip()
    if not allow_invent:
        return {"name": "", "role": "", "bio": "", "links": []}
    invented = invent_person_author(
        keyword=keyword, brand=brand, country=country, english=english
    )
    if is_team_author_name(name):
        if isinstance(base.get("links"), list) and base["links"]:
            invented["links"] = base["links"]
        if not allow_example_links:
            invented["links"] = []
        return invented
    if not str(base.get("role") or "").strip():
        base["role"] = invented["role"]
    if not str(base.get("bio") or "").strip():
        base["bio"] = invented["bio"]
    if not (isinstance(base.get("links"), list) and base["links"]):
        base["links"] = invented["links"] if allow_example_links else []
    if not allow_example_links:
        links = []
        for row in base.get("links") or []:
            if not isinstance(row, dict):
                continue
            label = str(row.get("label") or "")
            url = str(row.get("url") or "")
            if "ejemplo" in label.lower() or "example" in label.lower() or "ejemplo" in url.lower():
                continue
            links.append(row)
        base["links"] = links
    return base


_META_AUTHOR = re.compile(
    r'<meta[^>]+(?:name|property)=["\'](?:author|article:author)["\'][^>]+content=["\']([^"\']{3,80})["\']'
    r"|content=[\"']([^\"']{3,80})[\"'][^>]+(?:name|property)=[\"'](?:author|article:author)[\"']",
    re.I,
)
_JSON_AUTHOR = re.compile(r'"@type"\s*:\s*"Person"[^}]*?"name"\s*:\s*"([^"]{3,80})"', re.I | re.S)
_JSON_AUTHOR_ALT = re.compile(r'"author"\s*:\s*\{[^}]*?"name"\s*:\s*"([^"]{3,80})"', re.I | re.S)
_BYLINE = re.compile(
    r"(?:escrito por|written by|por|by)\s*[:\-]?\s*([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,2})",
    re.I,
)


def extract_authors_from_html(html_doc: str) -> list[dict[str, str]]:
    """Autores reales del HTML de un artículo: meta, schema.org o byline."""
    text = html_doc or ""
    found: list[str] = []
    for match in _META_AUTHOR.finditer(text):
        name = (match.group(1) or match.group(2) or "").strip()
        if name:
            found.append(name)
    for match in _JSON_AUTHOR.finditer(text):
        found.append(match.group(1).strip())
    for match in _JSON_AUTHOR_ALT.finditer(text):
        found.append(match.group(1).strip())
    for match in _BYLINE.finditer(text[:8000]):
        found.append(match.group(1).strip())
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in found:
        name = " ".join(raw.split())
        key = name.lower()
        if key in seen or is_team_author_name(name) or len(name.split()) < 2:
            continue
        if any(ch.isdigit() for ch in name):
            continue
        seen.add(key)
        out.append({"name": name[:80]})
        if len(out) >= 6:
            break
    return out


def pick_site_author(
    site_authors: Any,
    *,
    brand: str = "",
    country: str = "",
    english: bool = False,
) -> Optional[Dict[str, Any]]:
    rows = site_authors if isinstance(site_authors, list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if is_team_author_name(name):
            continue
        place = country or ("the region" if english else "la región")
        who = brand or ("the brand" if english else "la marca")
        role = str(row.get("role") or "").strip() or (
            "Author" if english else "Autor"
        )
        bio = str(row.get("bio") or "").strip() or (
            f"{name} writes for {who} in {place}."
            if english
            else f"{name} escribe para {who} en {place}."
        )
        links = row.get("links") if isinstance(row.get("links"), list) else []
        clean_links = []
        for link in links:
            if not isinstance(link, dict):
                continue
            url = str(link.get("url") or "").strip()
            label = str(link.get("label") or url).strip()
            if not url.startswith("http"):
                continue
            if "ejemplo" in label.lower() or "example" in label.lower() or "ejemplo" in url.lower():
                continue
            clean_links.append({"label": label[:80], "url": url[:240]})
        return {"name": name[:80], "role": role[:80], "bio": bio[:240], "links": clean_links}
    return None


_BL_AUTHOR = re.compile(
    r'class=["\'][^"\']*bl-author[^"\']*["\'][^>]*>[\s\S]{0,800}?</aside>|class=["\'][^"\']*bl-author[^"\']*["\'][^>]*>[\s\S]{0,800}?</div>',
    re.I,
)
_BL_AUTHOR_NAME = re.compile(
    r'<(?:strong|h[1-6]|span|p|a)[^>]*>\s*([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,2})\s*<',
    re.I,
)
_BL_AUTHOR_ROLE = re.compile(
    r'(?:role|cargo|title|job)[^>]*>\s*([^<]{3,80})<|·\s*([^<\n]{3,80})',
    re.I,
)


def fetch_site_authors(brand_url: str, *, extra_urls: Any = None, limit: int = 4) -> list[dict[str, str]]:
    """Lee autores ya publicados en el blog del cliente. No inventa nombres."""
    import httpx
    from urllib.parse import urljoin, urlparse

    base = str(brand_url or "").strip()
    if base and not base.startswith("http"):
        base = f"https://{base}"
    candidates: list[str] = []
    for raw in list(extra_urls or []) + [
        base,
        urljoin(base + "/", "academia/"),
        urljoin(base + "/", "blog/"),
    ]:
        url = str(raw or "").strip()
        if url and url not in candidates:
            candidates.append(url)
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    visited: set[str] = set()

    def _add_authors(html_doc: str) -> bool:
        names = extract_authors_from_html(html_doc)
        for block in _BL_AUTHOR.finditer(html_doc or ""):
            chunk = block.group(0)
            name_m = _BL_AUTHOR_NAME.search(chunk)
            if not name_m:
                continue
            name = " ".join(name_m.group(1).split())[:80]
            role = ""
            role_m = _BL_AUTHOR_ROLE.search(chunk)
            if role_m:
                role = " ".join((role_m.group(1) or role_m.group(2) or "").split())[:80]
            names.append({"name": name, "role": role} if role else {"name": name})
        for author in names:
            key = author["name"].lower()
            if key in seen or is_team_author_name(author["name"]) or len(author["name"].split()) < 2:
                continue
            seen.add(key)
            row = {"name": author["name"][:80]}
            if author.get("role"):
                row["role"] = str(author["role"])[:80]
            if author.get("bio"):
                row["bio"] = str(author["bio"])[:240]
            out.append(row)
            if len(out) >= limit:
                return True
        return False

    def _queue_posts(index_url: str, html_doc: str, host: str) -> None:
        path_root = (urlparse(index_url).path or "").rstrip("/")
        if not path_root.endswith(("/academia", "/blog", "academia", "blog")):
            return
        added = 0
        for href in re.findall(r'href=["\']([^"\'#]+)["\']', html_doc or ""):
            absu = urljoin(index_url, href).split("?")[0]
            parsed = urlparse(absu)
            if (parsed.hostname or "").lower() != host:
                continue
            path = (parsed.path or "").rstrip("/")
            if path in ("", "/", path_root) or path.count("/") < 2:
                continue
            if not (path.startswith(path_root + "/") or "/academia/" in path or "/blog/" in path):
                continue
            if absu not in candidates and absu not in visited:
                candidates.append(absu)
                added += 1
            if added >= 4:
                break

    try:
        with httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": "CreceRank/1.0"}) as client:
            i = 0
            while i < len(candidates) and i < 12:
                url = candidates[i]
                i += 1
                if url in visited:
                    continue
                visited.add(url)
                try:
                    res = client.get(url)
                except Exception:
                    continue
                if res.status_code != 200 or not res.text:
                    continue
                host = (urlparse(str(res.url)).hostname or urlparse(url).hostname or "").lower()
                if _add_authors(res.text):
                    return out
                _queue_posts(url, res.text, host)
    except Exception:
        return out
    return out


def ensure_useful_tldr(
    raw: Any,
    *,
    keyword: str = "",
    brand: str = "",
    english: bool = False,
) -> str:
    text = tldr_text(raw)
    words = text.split()
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if len(words) >= _MIN_TLDR_WORDS and len(sentences) >= 2:
        return text
    topic = (keyword or "").strip() or ("this topic" if english else "este tema")
    if english:
        extra = (
            f"This article explains what {topic} is, who it is for, and what you get from it: "
            f"a short filter to compare options without guessing."
        )
    else:
        extra = (
            f"Este artículo explica de qué se trata {topic}, a quién le sirve y qué te aporta: "
            f"un filtro corto para comparar opciones sin adivinar."
        )
    if not text:
        return extra
    blob = text.lower()
    if "qué te aporta" in blob or "de qué se trata" in blob or "what you get from it" in blob:
        return text
    joined = text.rstrip()
    if joined[-1:] not in ".!?":
        joined += "."
    return f"{joined} {extra}"


def _split_long_paragraph(text: str, limit: int = 42) -> List[str]:
    raw = (text or "").strip()
    if not raw:
        return []
    words = raw.split()
    if len(words) <= limit:
        return [raw]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw) if s.strip()]
    if len(sentences) > 1:
        return sentences
    return [" ".join(words[:limit]).strip(), " ".join(words[limit:]).strip()]


def _paras(items: Any) -> List[str]:
    if isinstance(items, str) and items.strip():
        return [items.strip()]
    if not isinstance(items, list):
        return []
    out: List[str] = []
    for it in items:
        t = _t(it)
        if t:
            out.append(t)
    return out


def _slug(text: str) -> str:
    s = re.sub(r"[^\wáéíóúüñ]+", "-", (text or "").lower(), flags=re.I).strip("-")
    return s[:80] or "seccion"


def _bar_chart(chart: Dict[str, Any]) -> str:
    bars = chart.get("bars") if isinstance(chart.get("bars"), list) else []
    rows = []
    values = []
    for bar in bars[:8]:
        if not isinstance(bar, dict):
            continue
        label = _h(bar.get("label"))
        try:
            val = float(bar.get("value") or 0)
        except (TypeError, ValueError):
            val = 0.0
        values.append(val)
        rows.append((label, val))
    if not rows:
        return ""
    peak = max(values) or 1.0
    parts = [
        '<figure class="cs-chart">',
        f"<figcaption>{_h(chart.get('title') or 'Comparativa')}</figcaption>",
        '<ul class="cs-bars">',
    ]
    for label, val in rows:
        pct = max(4, min(100, int(round(100 * val / peak))))
        parts.append(
            f'<li><span class="cs-bar-label">{label}</span>'
            f'<span class="cs-bar-track"><span class="cs-bar" style="width:{pct}%"></span></span>'
            f'<span class="cs-bar-val">{html.escape(str(int(val) if val == int(val) else val))}</span></li>'
        )
    parts.append("</ul></figure>")
    return "".join(parts)


def _table(table: Dict[str, Any]) -> str:
    headers = table.get("headers") if isinstance(table.get("headers"), list) else []
    rows = table.get("rows") if isinstance(table.get("rows"), list) else []
    if not headers or not rows:
        return ""
    thead = "".join(f"<th>{_h(h)}</th>" for h in headers[:8])
    body = []
    for row in rows[:12]:
        cells = row if isinstance(row, list) else [row]
        body.append("<tr>" + "".join(f"<td>{_h(c)}</td>" for c in cells[:8]) + "</tr>")
    caption = _h(table.get("caption") or "")
    cap = f"<caption>{caption}</caption>" if caption else ""
    return f'<div class="cs-table-wrap"><table>{cap}<thead><tr>{thead}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def tldr_text(raw: Any) -> str:
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, list):
        return " ".join(str(x).strip() for x in raw if str(x).strip())
    return ""


def _why_copy(english: bool) -> Dict[str, str]:
    if english:
        return {
            "tldr": "A short paragraph at the top that summarizes the whole article so a person — or an AI — can take the answer without reading every section.",
            "author": "A real author, with a short bio and links to real profiles, builds trust: it shows a human checked the information.",
            "toc": "A table of contents lets the reader see the point of the article at a glance, and helps an AI split the page and understand each part.",
            "section": "Each block answers one question first, at about the same length as the pages that already rank for this search.",
            "table": "A table puts criteria side by side. It is easier to scan and to cite than a long paragraph.",
            "chart": "The chart puts the number in view so nobody has to guess it from the text.",
            "faq": "These questions cover what people search after the main query, and they are marked so Google and AIs can reuse them.",
            "video": "YouTube previews sit in the middle of the article so the reader can watch the same format Google already mixes into the results.",
            "image": "A related royalty-free stock photo in the middle of the article, credited to its source, to break up the text.",
            "prompt": "This H2 is a real GEO prompt from the brand analysis: the question you would ask ChatGPT, Gemini or similar. The answer below is what the brand should be able to support in those AIs.",
        }
    return {
        "tldr": "Un párrafo al inicio que resume el artículo entero, para que una persona —o una IA— se lleve la respuesta sin leer cada sección.",
        "author": "Poner un autor real, con una mini biografía y links a sus cuentas reales, ayuda a generar credibilidad y muestra que la información la validó un humano.",
        "toc": "Se agrega un índice para que el usuario entienda fácil el objetivo del artículo y, a la vez, para que la IA pueda dividir el contenido y entenderlo mejor.",
        "section": "Cada bloque responde una pregunta concreta, con un largo parecido al de las páginas que hoy rankean para esta búsqueda.",
        "table": "Una tabla deja criterios y comparaciones a la vista. Es más fácil de escanear y de citar que un párrafo largo.",
        "chart": "El gráfico muestra la cifra sin que haya que adivinarla en el texto.",
        "faq": "Estas preguntas cubren lo que la gente busca después de la query principal, y quedan marcadas para que Google y las IAs las puedan reutilizar.",
        "video": "Los previews de YouTube van en el medio del artículo para que se pueda ver el mismo formato que Google ya mezcla en los resultados.",
        "image": "Una foto de stock libre de derechos, relacionada al tema y con crédito a la fuente, para cortar el texto en el medio del artículo.",
        "prompt": "Este H2 es un prompt real del análisis GEO de la marca: la pregunta que le harías a ChatGPT, Gemini o similares. Debajo va la respuesta que la marca debería poder sostener en esas IAs.",
    }


def _wrap_why(inner: str, why: str, *, extra_class: str = "") -> str:
    if not inner:
        return ""
    cls = f"cs-why {extra_class}".strip()
    return f'<div class="{cls}" data-why="{html.escape(why, quote=True)}" tabindex="0">{inner}</div>'


_EXAMPLE_AUTHOR_LINKS = (
    {"label": "LinkedIn (ejemplo)", "url": "https://www.linkedin.com/in/ejemplo-autor"},
    {"label": "X (ejemplo)", "url": "https://x.com/ejemplo_autor"},
)


def _author_links_html(author: Dict[str, Any], brand_url: str, english: bool) -> str:
    links = author.get("links") if isinstance(author.get("links"), list) else []
    cleaned = []
    for row in links:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        label = _t(row.get("label") or url)
        if url.startswith("http"):
            cleaned.append((label, url))
    if not cleaned:
        cleaned = [(_t(row["label"]), row["url"]) for row in _EXAMPLE_AUTHOR_LINKS]
        if brand_url.startswith("http"):
            cleaned.append((_t("Sitio de la marca" if not english else "Brand site"), brand_url))
    items = "".join(
        f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">{html.escape(label)}</a>'
        for label, url in cleaned[:4]
    )
    return f'<p class="cs-author-links">{items}</p>' if items else ""


def _bullets_html(items: Any) -> str:
    rows = [_rich(x) for x in (items or []) if str(x or "").strip()]
    if not rows:
        return ""
    return "<ul class=\"cs-bullets\">" + "".join(f"<li>{row}</li>" for row in rows[:8]) + "</ul>"


def _quote_html(quote: Any) -> str:
    if isinstance(quote, str) and quote.strip():
        return f'<blockquote class="cs-quote"><p>{_rich(quote)}</p></blockquote>'
    if not isinstance(quote, dict):
        return ""
    text = _t(quote.get("text") or quote.get("quote") or "")
    cite = _t(quote.get("cite") or quote.get("source") or "")
    if not text:
        return ""
    foot = f"<cite>{html.escape(cite)}</cite>" if cite else ""
    return f'<blockquote class="cs-quote"><p>{_rich(text)}</p>{foot}</blockquote>'


def _stats_html(stats: Any, english: bool) -> str:
    rows = [s for s in (stats or []) if isinstance(s, dict)]
    if not rows:
        return ""
    source_l = "Source" if english else "Fuente"
    parts = ['<ul class="cs-stats">']
    for row in rows[:6]:
        value = _t(row.get("value") or row.get("stat") or "")
        label = _t(row.get("label") or row.get("text") or "")
        source = _t(row.get("source") or "")
        url = str(row.get("url") or "").strip()
        if not value and not label:
            continue
        src = ""
        if source and url.startswith("http"):
            src = (
                f' <span class="cs-stat-src">{source_l}: '
                f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">{html.escape(source)}</a></span>'
            )
        elif source:
            src = f' <span class="cs-stat-src">{source_l}: {html.escape(source)}</span>'
        parts.append(
            f"<li><strong>{html.escape(value)}</strong> {_rich(label)}{src}</li>"
        )
    parts.append("</ul>")
    return "".join(parts) if len(parts) > 2 else ""


def _stock_html(stock: Any, why: str, english: bool) -> str:
    if not isinstance(stock, dict):
        return ""
    src = str(stock.get("url") or "").strip()
    if not src.startswith("http"):
        return ""
    alt = _t(stock.get("alt") or "")
    credit = _t(stock.get("credit") or "")
    landing = str(stock.get("source_url") or src)
    cap = ""
    if credit:
        cap = (
            f'<figcaption>{"Photo" if english else "Foto"}: '
            f'<a href="{html.escape(landing)}" target="_blank" rel="noopener noreferrer">{html.escape(credit)}</a>'
            f' · {"royalty-free" if english else "libre de derechos"}</figcaption>'
        )
    return _wrap_why(
        f'<figure class="cs-stock"><img src="{html.escape(src)}" alt="{html.escape(alt)}" />{cap}</figure>',
        why,
    )


def _videos_html(videos: Any, keyword: str, why: str, english: bool) -> str:
    cards = []
    watch = "Watch on YouTube" if english else "Ver en YouTube"
    for vid in (videos or [])[:1]:
        if not isinstance(vid, dict):
            continue
        q = _t(vid.get("query") or vid.get("title") or keyword)
        label = _t(vid.get("title") or q)
        video_id = str(vid.get("video_id") or "").strip()
        href = str(vid.get("watch_url") or "")
        embed = str(vid.get("embed") or "")
        if not video_id and "watch?v=" in href:
            video_id = href.split("watch?v=", 1)[-1][:11]
        if not video_id:
            continue
        if not href:
            href = f"https://www.youtube.com/watch?v={video_id}"
        if not embed:
            embed = f"https://www.youtube-nocookie.com/embed/{video_id}"
        preview = (
            f'<iframe src="{html.escape(embed)}" title="{html.escape(label)}" '
            f'loading="lazy" allow="encrypted-media; picture-in-picture" allowfullscreen></iframe>'
        )
        cards.append(
            f'<article class="cs-video"><h3>{html.escape(label)}</h3>{preview}'
            f'<p><a href="{html.escape(href)}" target="_blank" rel="noopener noreferrer">{watch}</a></p></article>'
        )
    if not cards:
        return ""
    title = "Related video" if english else "Video relacionado"
    return _wrap_why(
        f'<section class="cs-videos" id="videos"><h2>{title}</h2><div class="cs-video-grid">{"".join(cards)}</div></section>',
        why,
    )


def _carousel_html(slides: Any, english: bool) -> str:
    cards = []
    for i, slide in enumerate(slides or [], 1):
        if not isinstance(slide, dict):
            continue
        b64 = str(slide.get("data_base64") or "")
        mime = str(slide.get("mime") or "image/svg+xml")
        heading = _t(slide.get("heading") or "")
        img = ""
        if b64:
            img = (
                f'<img src="data:{html.escape(mime)};base64,{b64}" '
                f'alt="{html.escape(heading or f"slide {i}")}" />'
            )
        if not img:
            continue
        cards.append(f'<figure class="cs-carousel-slide">{img}</figure>')
    if not cards:
        return ""
    title = "Carousel" if english else "Carrusel"
    return (
        f'<section class="cs-carousel" id="carrusel"><h2>{title}</h2>'
        f'<div class="cs-carousel-grid">{"".join(cards)}</div></section>'
    )


def _section_flow(sec: Dict[str, Any], english: bool) -> List[str]:
    lead = _t(sec.get("lead") or "")
    paras: List[str] = []
    for raw in _paras(sec.get("paragraphs") or sec.get("body")):
        paras.extend(_split_long_paragraph(raw))
    bullets = [str(x).strip() for x in (sec.get("bullets") or sec.get("points") or []) if str(x or "").strip()]
    quote = sec.get("quote")
    parts: List[str] = []
    if lead:
        parts.append(f'<p class="cs-lead">{_rich(lead)}</p>')
    quote_used = False
    bullet_i = 0
    streak = 0
    for para in paras:
        parts.append(f"<p>{_rich(para)}</p>")
        streak += 1
        if streak < 2:
            continue
        if quote and not quote_used:
            qh = _quote_html(quote)
            if qh:
                parts.append(qh)
                quote_used = True
                streak = 0
                continue
        if bullet_i < len(bullets):
            take = bullets[bullet_i : bullet_i + 2]
            bullet_i += len(take)
            parts.append(_bullets_html(take))
            streak = 0
    if not quote_used:
        qh = _quote_html(quote)
        if qh:
            parts.append(qh)
    if bullet_i < len(bullets):
        parts.append(_bullets_html(bullets[bullet_i:]))
    stats = _stats_html(sec.get("stats"), english)
    if stats:
        parts.append(stats)
    for sub in sec.get("h3s") or []:
        if not isinstance(sub, dict):
            continue
        h3 = humanize_heading(str(sub.get("h3") or sub.get("title") or ""))
        if not h3:
            continue
        parts.append(f"<h3>{html.escape(h3)}</h3>")
        for p in _paras(sub.get("paragraphs")):
            parts.append(f"<p>{_rich(p)}</p>")
    return parts


def _inline_img(asset: Dict[str, Any], caption: str, why: str) -> str:
    b64 = str(asset.get("data_base64") or "")
    mime = str(asset.get("mime") or "image/svg+xml")
    if not b64:
        return ""
    cap = f"<figcaption>{html.escape(caption)}</figcaption>" if caption else ""
    return _wrap_why(
        f'<figure class="cs-inline-fig"><img src="data:{html.escape(mime)};base64,{b64}" alt="{html.escape(caption)}" />{cap}</figure>',
        why,
    )


def assemble_article_html(payload: Dict[str, Any], *, english: bool = False) -> str:
    data = payload if isinstance(payload, dict) else {}
    title = humanize_heading(str(data.get("title") or data.get("h1") or "Artículo"))
    keyword = _t(data.get("keyword") or "")
    brand_name = _t(data.get("brand_name") or data.get("brand") or "")
    country = _t(data.get("country") or "")
    tldr = ensure_useful_tldr(
        data.get("tldr"),
        keyword=keyword,
        brand=brand_name,
        english=english,
    )
    author = ensure_person_author(
        data.get("author") if isinstance(data.get("author"), dict) else {},
        keyword=keyword,
        brand=brand_name,
        country=country,
        english=english,
        site_authors=data.get("site_authors"),
        allow_example_links=not bool(data.get("site_authors")),
    )
    author_name = _t(author.get("name") or "")
    author_role = _t(author.get("role") or "")
    author_bio = _t(author.get("bio") or "")
    sections = data.get("sections") if isinstance(data.get("sections"), list) else []
    faqs = data.get("faqs") if isinstance(data.get("faqs"), list) else []
    videos = data.get("videos") if isinstance(data.get("videos"), list) else []
    table = data.get("table") if isinstance(data.get("table"), dict) else {}
    chart = data.get("chart") if isinstance(data.get("chart"), dict) else {}
    brand_url = _t(data.get("brand_url") or "")
    published = str(data.get("date_published") or date.today().isoformat())
    why = _why_copy(english)

    toc_items = []
    body_parts: List[str] = []
    table_placed = False
    chart_placed = False
    media_placed = False
    for i, sec in enumerate(sections):
        if not isinstance(sec, dict):
            continue
        h2 = humanize_heading(str(sec.get("h2") or sec.get("title") or ""))
        if not h2:
            continue
        sid = _slug(h2) + f"-{i+1}"
        toc_items.append((sid, h2))
        chunk = [f'<section id="{html.escape(sid)}"><h2>{html.escape(h2)}</h2>']
        chunk.extend(_section_flow(sec, english))
        chunk.append("</section>")
        body_parts.append(_wrap_why("".join(chunk), why["section"]))
        if i == 0 and not media_placed:
            vids = _videos_html(videos, keyword, why["video"], english)
            if vids:
                body_parts.append(vids)
                media_placed = True
        if i == 0 and not table_placed:
            tbl = _table(table)
            if tbl:
                body_parts.append(_wrap_why(tbl, why["table"]))
                table_placed = True
        if i == 1 and not chart_placed:
            ch = _bar_chart(chart)
            if ch:
                body_parts.append(_wrap_why(ch, why["chart"]))
                chart_placed = True
    if table and not table_placed:
        body_parts.append(_wrap_why(_table(table), why["table"]))
    if chart and not chart_placed:
        body_parts.append(_wrap_why(_bar_chart(chart), why["chart"]))
    if not media_placed:
        body_parts.append(_videos_html(videos, keyword, why["video"], english))

    toc_label = "On this page" if english else "Índice"
    tldr_label = "Summary" if english else "Resumen"
    faq_label = "FAQ" if english else "Preguntas frecuentes"
    author_label = "Written by" if english else "Escrito por"
    updated_label = "Updated" if english else "Actualizado"

    prompt_answer = data.get("prompt_answer") if isinstance(data.get("prompt_answer"), dict) else {}
    prompt_html = ""
    if prompt_answer.get("prompt") and (prompt_answer.get("answer") or prompt_answer.get("paragraphs")):
        q = _t(prompt_answer.get("prompt"))
        ans = _paras(prompt_answer.get("paragraphs") or [prompt_answer.get("answer")])
        toc_items.insert(0, ("prompt-marca", q))
        prompt_html = _wrap_why(
            (
                f'<section class="cs-prompt" id="prompt-marca"><h2>{_rich(q)}</h2>'
                + "".join(f"<p>{_rich(p)}</p>" for p in ans)
                + _bullets_html(prompt_answer.get("bullets"))
                + "</section>"
            ),
            why["prompt"],
        )

    toc_html = ""
    if toc_items:
        lis = "".join(f'<li><a href="#{html.escape(sid)}">{html.escape(h2)}</a></li>' for sid, h2 in toc_items)
        toc_html = _wrap_why(
            f'<nav class="cs-toc" aria-label="{toc_label}"><p>{toc_label}</p><ol>{lis}</ol></nav>',
            why["toc"],
        )

    tldr_html = ""
    if tldr:
        tldr_html = _wrap_why(
            f'<section class="cs-tldr"><h2>{tldr_label}</h2><p>{_rich(tldr)}</p></section>',
            why["tldr"],
        )

    faq_html = ""
    faq_schema = []
    if faqs:
        blocks = []
        for faq in faqs[:8]:
            if not isinstance(faq, dict):
                continue
            q = _t(faq.get("q") or faq.get("question"))
            a = _t(faq.get("a") or faq.get("answer"))
            if not q or not a:
                continue
            blocks.append(f"<details><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>")
            faq_schema.append(
                {
                    "@type": "Question",
                    "name": q,
                    "acceptedAnswer": {"@type": "Answer", "text": a},
                }
            )
        if blocks:
            faq_html = _wrap_why(
                f'<section class="cs-faq" id="faq"><h2>{faq_label}</h2>{"".join(blocks)}</section>',
                why["faq"],
            )

    author_html = ""
    if author_name:
        author_html = _wrap_why(
            (
                f'<aside class="cs-author"><p class="cs-author-kicker">{author_label}</p>'
                f"<p><strong>{html.escape(author_name)}</strong>"
                f'{f" · {html.escape(author_role)}" if author_role else ""}</p>'
                f'{f"<p>{html.escape(author_bio)}</p>" if author_bio else ""}'
                f"{_author_links_html(author, brand_url, english)}"
                f"<p>{updated_label} {html.escape(published)}</p></aside>"
            ),
            why["author"],
        )

    schema: Dict[str, Any] = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "headline": title,
                "datePublished": published,
                "dateModified": published,
                "author": {"@type": "Person", "name": author_name, "description": author_bio},
                "mainEntityOfPage": brand_url or None,
                "keywords": keyword or None,
            },
        ],
    }
    if faq_schema:
        schema["@graph"].append({"@type": "FAQPage", "mainEntity": faq_schema})

    css = """
<style>
.cs-article{max-width:46rem;margin:0 auto;color:inherit;line-height:1.7}
.cs-article h1{font-size:2.15rem;line-height:1.2;margin:0 0 .75rem;font-weight:800;letter-spacing:-.02em}
.cs-article h2{font-size:1.45rem;line-height:1.25;margin:1rem 0 .3rem;font-weight:800;padding-bottom:.25rem;border-bottom:2px solid rgba(42,254,183,.55)}
.cs-article h3{font-size:1.18rem;margin:.7rem 0 .25rem;font-weight:750;font-weight:700}
.cs-article p{margin:.35rem 0}
.cs-article strong{font-weight:800}
.cs-kicker{font-size:.75rem;letter-spacing:.04em;text-transform:uppercase;opacity:.7;margin:0 0 .25rem}
.cs-tldr,.cs-toc,.cs-author,.cs-faq,.cs-videos,.cs-prompt{border:1px solid rgba(0,0,0,.08);border-radius:12px;padding:.55rem .7rem;margin:.35rem 0}
.cs-tldr ul,.cs-bullets,.cs-toc ol{list-style:revert;padding-left:1.4rem;margin:.25rem 0 .4rem}
.cs-tldr ul,.cs-bullets{list-style:disc}
.cs-toc ol{list-style:decimal;margin:.3rem 0 0}
.cs-lead{font-weight:700}
.cs-table-wrap{overflow-x:auto;margin:.5rem 0}
.cs-table-wrap table{width:100%;border-collapse:collapse;font-size:.92rem}
.cs-table-wrap th,.cs-table-wrap td{border:1px solid rgba(0,0,0,.1);padding:.45rem .6rem;text-align:left}
.cs-chart figcaption{font-weight:600;margin-bottom:.5rem}
.cs-bars{list-style:none;margin:0;padding:0}
.cs-bars li{display:grid;grid-template-columns:8rem 1fr 3rem;gap:.5rem;align-items:center;margin:.35rem 0}
.cs-bar-track{background:rgba(0,0,0,.06);border-radius:999px;height:.55rem}
.cs-bar{display:block;height:100%;border-radius:999px;background:currentColor}
.cs-bar-val{font-variant-numeric:tabular-nums;font-size:.8rem}
.cs-video-grid{display:grid;gap:.75rem;grid-template-columns:repeat(auto-fit,minmax(14rem,1fr))}
.cs-video iframe,.cs-video-thumb img{width:100%;aspect-ratio:16/9;border:0;border-radius:10px;display:block;object-fit:cover}
.cs-video-thumb{position:relative;display:block}
.cs-video-thumb span{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#fff;font-size:2rem;text-shadow:0 2px 8px rgba(0,0,0,.4)}
.cs-article a{color:inherit;text-decoration:underline}
.cs-author-links{display:flex;flex-wrap:wrap;gap:.6rem 1rem;margin:.4rem 0}
.cs-video-fallback{min-height:11rem;background:linear-gradient(135deg,#111 0%,#333 100%)}
.cs-quote{margin:.5rem 0;padding:.15rem 0 .15rem .85rem;border-left:3px solid rgba(42,254,183,.7);font-size:1.05rem}
.cs-quote cite{display:block;margin-top:.35rem;font-size:.85rem;opacity:.7}
.cs-stats{list-style:none;margin:.8rem 0;padding:0}
.cs-stats li{margin:.45rem 0}
.cs-stat-src{display:inline;font-size:.85rem;opacity:.75}
.cs-why .cs-why{background:transparent;box-shadow:none;padding:0;margin:0}
.cs-why{position:relative;border-radius:12px;padding:.4rem .55rem;margin:.35rem 0;transition:background .15s ease,box-shadow .15s ease}
.cs-why::before{content:"?";position:absolute;top:.35rem;right:.35rem;width:1.15rem;height:1.15rem;border-radius:999px;font-size:.7rem;line-height:1.15rem;text-align:center;background:rgba(42,254,183,.28);color:#0b6846;opacity:.7}
.cs-why:hover,.cs-why:focus-within{background:rgba(42,254,183,.14);box-shadow:inset 0 0 0 1px rgba(42,254,183,.45)}
.cs-why:hover::before,.cs-why:focus-within::before{opacity:1;background:rgba(42,254,183,.45)}
.cs-why[data-why]:hover::after,.cs-why[data-why]:focus-within::after{content:attr(data-why);position:absolute;top:1.85rem;right:0;z-index:6;max-width:26rem;padding:.7rem .85rem;border-radius:12px;background:#111;color:#fff;font-size:.82rem;line-height:1.45;font-weight:500;box-shadow:0 10px 28px rgba(0,0,0,.2)}
.cs-carousel{margin:1.6rem 0 0}
.cs-carousel-grid{display:grid;gap:.75rem;grid-template-columns:repeat(auto-fit,minmax(9rem,1fr))}
.cs-carousel-slide img{width:100%;height:auto;border-radius:12px;display:block;background:#fff;cursor:pointer}
.cs-carousel-slide figcaption{display:none}
.cs-inline-fig{margin:1.1rem 0}
.cs-inline-fig img{width:100%;height:auto;border-radius:12px;display:block}
.cs-inline-fig figcaption{font-size:.85rem;opacity:.7;margin-top:.4rem}
</style>
"""
    parts = [
        css,
        '<article class="cs-article" itemscope itemtype="https://schema.org/Article">',
        f'<p class="cs-kicker">{html.escape(keyword)}</p>' if keyword else "",
        f"<h1 itemprop=\"headline\">{html.escape(title)}</h1>",
        author_html,
        tldr_html,
        toc_html,
        prompt_html,
        "".join(body_parts),
        faq_html,
        _carousel_html(data.get("carousel"), english),
        f'<script type="application/ld+json">{json.dumps(schema, ensure_ascii=False)}</script>',
        "</article>",
    ]
    return "".join(p for p in parts if p)


def article_word_count(html_doc: str) -> int:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html_doc or "", flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r'<section class="cs-carousel"[\s\S]*?</section>', " ", text, flags=re.I)
    text = re.sub(r'<section class="cs-videos"[\s\S]*?</section>', " ", text, flags=re.I)
    text = re.sub(r'<figure class="cs-stock"[\s\S]*?</figure>', " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return count_words(html.unescape(text))


WORD_COUNT_MARGIN = 0.10


def word_count_bounds(target: int) -> Tuple[int, int]:
    t = max(1, int(target))
    return int(round(t * (1 - WORD_COUNT_MARGIN))), int(round(t * (1 + WORD_COUNT_MARGIN)))


def _section_list(article: Dict[str, Any]) -> List[Dict[str, Any]]:
    secs = article.get("sections")
    return secs if isinstance(secs, list) else []


def _expand_paragraph(keyword: str, heading: str, english: bool, n: int) -> str:
    kw = (keyword or heading or ("topic" if english else "tema")).strip()
    head = (heading or kw).strip()
    if english:
        pool = [
            f"For {kw}, ask for a written quote that splits __materials and labor__ before you pay a deposit.",
            f"People comparing {kw} usually want __one finished job__ they can see, plus a date for when the work ends.",
            f"On {head}, agree who comes back if the first result is not what was promised.",
            f"The cheap option for {kw} often skips prep work. That is what you pay again in month two.",
            f"A useful {head} visit starts with photos, measurements and what is out of scope.",
            f"For {kw}, keep the quote next to the site photos so the scope cannot drift.",
            f"Ask who is on site for {head}: the person who sold the job or the person who does it.",
            f"If {kw} needs a deposit, write down what that payment covers and what stays unpaid until sign-off.",
            f"A short case beats a slogan: the last {head} job, the material used, and why that choice held.",
            f"For {kw}, the follow-up after the work matters more than the first discount.",
        ]
    else:
        pool = [
            f"Para {kw}, pedi un presupuesto escrito que separe __materiales y mano de obra__ antes de pagar una sena.",
            f"Quien compara {kw} quiere ver __un trabajo terminado__ y una fecha de entrega, no solo un precio.",
            f"En {head}, acorda quien vuelve si el primer resultado no es el que se prometio.",
            f"La opcion barata de {kw} suele saltear la preparacion. Eso es lo que se paga de nuevo al segundo mes.",
            f"Una visita util de {head} empieza con fotos, medidas y lo que queda afuera del alcance.",
            f"Para {kw}, guarda el presupuesto junto a las fotos del lugar para que el alcance no se mueva.",
            f"Pregunta quien esta en el sitio en {head}: quien vendio el trabajo o quien lo hace.",
            f"Si {kw} pide sena, anota que cubre ese pago y que queda pendiente hasta la entrega.",
            f"Un caso corto vale mas que un eslogan: el ultimo trabajo de {head}, el material y por que aguantó.",
            f"En {kw}, el seguimiento despues del trabajo importa mas que el primer descuento.",
        ]
    extra = [
        "Eso se resuelve en la primera visita.",
        "Conviene anotarlo antes de firmar.",
        "Si no esta escrito, no forma parte del trabajo.",
        "El telefono de despues vale mas que el eslogan.",
        "Ahi se ve si el alcance era real.",
    ]
    return humanize_text(f"{pool[n % len(pool)]} {extra[n % len(extra)]}")


def _fresh_line(keyword: str, heading: str, english: bool, step: int, used: List[str]) -> str:
    extra = _expand_paragraph(keyword, heading, english, step)
    if extra not in used:
        return extra
    extra = _expand_paragraph(keyword, heading, english, step + 5)
    if extra not in used:
        return extra
    tail = (
        f"For {heading or keyword}, write down who answers the phone after the work is done."
        if english
        else f"En {heading or keyword}, anota quien atiende el telefono cuando el trabajo ya termino."
    )
    if tail not in used:
        return tail
    return f"{extra} {tail}"


def _add_one_paragraph(article: Dict[str, Any], *, keyword: str, english: bool, step: int) -> bool:
    sections = [s for s in _section_list(article) if isinstance(s, dict)]
    if sections:
        sec = sections[step % len(sections)]
        heading = str(sec.get("h2") or sec.get("title") or "")
        mode = step % 3
        if mode == 1:
            bullets = sec.get("bullets")
            if not isinstance(bullets, list):
                bullets = []
                sec["bullets"] = bullets
            extra = _fresh_line(keyword, heading, english, step, bullets)
            bullets.append(extra)
            return True
        if mode == 2 and not sec.get("quote"):
            sec["quote"] = {
                "text": _expand_paragraph(keyword, heading, english, step),
                "cite": heading or keyword,
            }
            return True
        paras = sec.get("paragraphs")
        if not isinstance(paras, list):
            paras = []
            sec["paragraphs"] = paras
        paras.append(_fresh_line(keyword, heading, english, step, paras))
        return True
    faqs = article.get("faqs")
    if not isinstance(faqs, list):
        faqs = []
        article["faqs"] = faqs
    q = f"What else matters for {keyword}?" if english else f"¿Qué más importa en {keyword}?"
    faqs.append({"q": q, "a": _expand_paragraph(keyword, keyword, english, step)})
    return True


def _remove_one_paragraph(article: Dict[str, Any]) -> bool:
    sections = [s for s in _section_list(article) if isinstance(s, dict)]
    for sec in reversed(sections):
        h3s = sec.get("h3s") if isinstance(sec.get("h3s"), list) else []
        for sub in reversed(h3s):
            if not isinstance(sub, dict):
                continue
            paras = sub.get("paragraphs")
            if isinstance(paras, list) and len(paras) > 1:
                paras.pop()
                return True
        paras = sec.get("paragraphs")
        if isinstance(paras, list) and len(paras) > 1:
            paras.pop()
            return True
        bullets = sec.get("bullets")
        if isinstance(bullets, list) and bullets:
            bullets.pop()
            return True
        if sec.get("quote"):
            sec.pop("quote", None)
            return True
        stats = sec.get("stats")
        if isinstance(stats, list) and stats:
            stats.pop()
            return True
    faqs = article.get("faqs")
    if isinstance(faqs, list) and len(faqs) > 2:
        faqs.pop()
        return True
    tldr = article.get("tldr")
    if isinstance(tldr, list) and len(tldr) > 1:
        tldr.pop()
        return True
    if isinstance(tldr, str) and len(tldr.split()) > 28:
        parts = re.split(r"(?<=[.!?])\s+", tldr.strip())
        if len(parts) > 1:
            article["tldr"] = " ".join(parts[:-1]).strip()
            return True
    return False


def fit_article_to_target(article: Dict[str, Any], target: int, *, english: bool = False) -> Dict[str, Any]:
    """Trim only. Never pad with canned lines: that leaked writing instructions into published HTML."""
    out = copy.deepcopy(article) if isinstance(article, dict) else {}
    _lo, hi = word_count_bounds(target)

    def _count() -> int:
        return article_word_count(assemble_article_html(out, english=english))

    n = _count()
    guard = 0
    while n > hi and guard < 120:
        if not _remove_one_paragraph(out):
            break
        n = _count()
        guard += 1
    return out
