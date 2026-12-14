"""Snapshot de Piloto automático para una marca real (admin testing). No escribe en la marca."""
from __future__ import annotations

import html as html_lib
import re
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.dashboard.content_studio_article import (
    assemble_article_html,
    ensure_person_author,
    fetch_site_authors,
    is_team_author_name,
)
from app.dashboard.content_studio_qa import sanitize_published_html
from app.dashboard.geo_digest_content import classify_intent_heuristic, recommended_page_type
from app.dashboard.geo_digest_directories import KNOWN_DIRECTORIES, directory_payload_allowed, infer_brand_kind
from app.dashboard.gmb_profile import load_profile_cache
from app.dashboard.models import ContentStudioRun, GeoDigestRun, RawResponse, Scan, ScanResult
from app.plans import max_prompt_slots_for_user
from app.setup.ai_logic import get_country_name
from app.setup.brand_access import brand_owner_user
from app.setup.brand_display import brand_display_name
from app.setup.models import AnalysisPrompt, Brand


def _num(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def _host(url: object) -> str:
    raw = str(url or "").strip().replace("https://", "").replace("http://", "").split("/")[0]
    return raw


def _scan_errored(summary: object) -> bool:
    return isinstance(summary, dict) and bool(summary.get("error"))


def extract_competitors(summary: object, *, limit: int = 4) -> list[dict[str, Any]]:
    rows = summary.get("competitors") if isinstance(summary, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("is_own_brand"):
            continue
        name = str(row.get("name") or row.get("display_name") or "").strip()
        vis = _num(row.get("visibility_pct"))
        if not name or vis is None:
            continue
        domain = str(row.get("domain") or row.get("host") or row.get("url") or "").strip()
        out.append({"name": name[:80], "visibility_pct": vis, "domain": domain[:160]})
    out.sort(key=lambda r: -float(r["visibility_pct"]))
    return out[:limit]


def competitor_hosts_from_summary(summary: object, *, limit: int = 40) -> list[str]:
    """Hosts de competidores del análisis, para no tratar su blog como un listado ajeno."""
    rows = summary.get("competitors") if isinstance(summary, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("is_own_brand"):
            continue
        raw = str(row.get("domain") or row.get("host") or row.get("url") or "").strip()
        if not raw:
            continue
        host = _page_host(raw if "://" in raw else f"https://{raw}")
        if not host or host in seen:
            continue
        seen.add(host)
        out.append(host)
        if len(out) >= limit:
            break
    return out


def _check_row(check: dict) -> dict[str, str]:
    code = str(check.get("id") or "").strip().replace("_", " ")[:22]
    text = str(check.get("summary") or check.get("title") or "").strip()
    title = str(check.get("title") or text).strip()
    return {"code": code or "check", "text": text or title, "title": title}


def extract_open_checks(cache: object) -> tuple[list[dict[str, str]], list[dict[str, str]], bool]:
    """Checks del cache GEO, con los que ya pasan marcados ok. (técnicos, confianza, hubo_auditoría)."""
    if not isinstance(cache, dict):
        return [], [], False
    raw = cache.get("checks")
    if not isinstance(raw, list):
        return [], [], True
    technical: list[dict[str, str]] = []
    trust: list[dict[str, str]] = []
    ranked = []
    for check in raw:
        if not isinstance(check, dict):
            continue
        status = str(check.get("status") or "").lower()
        if status not in ("fail", "warn", "pass"):
            continue
        rank = 0 if status == "fail" else 1 if status == "warn" else 2
        ranked.append((rank, check, status))
    ranked.sort(key=lambda pair: pair[0])
    for _rank, check, status in ranked:
        row = _check_row(check)
        row["ok"] = status == "pass"
        cat = str(check.get("category") or "technical")
        if cat == "technical":
            technical.append(row)
        else:
            trust.append(row)
    return technical, trust, True


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_GB_REC = {
    "unclaimed": "Reclama tu perfil. Sin dueño verificado no puedes cargar fotos ni responder reseñas.",
    "missing_phone": "Agrega un teléfono a tu ficha.",
    "missing_website": "Carga tu sitio web en la ficha.",
    "missing_address": "Completa la dirección o la zona de servicio.",
    "missing_hours": "Publica tus horarios.",
    "missing_category": "Define la categoría principal.",
    "missing_description": "Escribe la descripción: qué haces y para quién.",
    "missing_photos": "Sube fotos de tu marca.",
    "few_photos": "Tu ficha tiene {count} fotos. Llega al menos a {min}.",
    "missing_logo": "Falta el logo o la imagen de portada.",
    "no_reviews": "Pide reseñas a clientes recientes.",
    "few_reviews": "Tienes {count} reseñas. Apunta al menos a {min}.",
    "low_rating": "Tu puntaje es {rating}/5. Responde las reseñas malas y pide opiniones nuevas.",
    "negative_reviews": "{low} de {total} reseñas son de 1 o 2 estrellas. Respóndelas.",
    "add_categories": "Suma categorías secundarias.",
    "domain_mismatch": "La ficha apunta a {maps_domain} y tu marca es {brand_domain}.",
    "closed_forever": "Google marca el lugar como cerrado. Si sigues operando, actualiza el estado.",
    "temporarily_closed": "Google marca el lugar como cerrado temporalmente.",
    "no_listing": "Crea tu perfil de empresa en Google Maps.",
    "ask_reviews": "Pide reseñas con el enlace a clientes que ya te compraron.",
    "reply_reviews": "Responde todas tus reseñas, también las buenas.",
    "publish_content": "Publica en el perfil al menos una vez por semana.",
    "upload_videos": "Sube un video corto: un tour, un caso o cómo trabajas.",
    "keywords_copy": "Mete en el título y la descripción las palabras con las que te buscan.",
    "products_services": "Carga tus productos o servicios en la ficha.",
    "q_and_a": "Responde las preguntas de la ficha y deja 4 o 5 frecuentes.",
}

_CREDIBILITY_ORDER = (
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
_CREDIBILITY_ACTION = {
    "about_page": "Publica una página Sobre nosotros con quiénes son, trayectoria y contacto, y enlázala desde el menú o el pie.",
    "privacy_page": "Publica una política de privacidad y enlázala desde el pie de todas las páginas.",
    "blog_presence": "Publica un blog con guías o casos y enlázalo desde el menú o el pie.",
    "blog_authors": "Completa la ficha del autor en cada artículo: nombre, foto, bio corta y link público.",
    "blog_toc": "Añade al inicio un índice con anclas a cada sección.",
    "blog_tldr": "Empieza cada artículo con un resumen de 2 o 3 frases.",
    "blog_faq": "Cierra cada artículo con 3 a 5 preguntas frecuentes.",
    "blog_headings": "Deja un solo título principal y organiza el resto en secciones, sin saltos.",
    "blog_urls": "Usa URLs cortas, en minúsculas y con guiones.",
    "blog_speed": "Haz que la página responda en menos de 1,5 segundos.",
}
_CREDIBILITY_TITLE = {
    "about_page": "Sobre nosotros",
    "privacy_page": "Política de privacidad",
    "blog_presence": "Blog con artículos",
    "blog_authors": "Autor del artículo",
    "blog_toc": "Índice del artículo",
    "blog_tldr": "Resumen al inicio",
    "blog_faq": "Preguntas frecuentes",
    "blog_headings": "Títulos del artículo",
    "blog_urls": "URLs",
    "blog_speed": "Velocidad",
}
_CREDIBILITY_HOW = {
    "about_page": "Abre la home y busca en el menú o el pie un enlace a Sobre nosotros o Quiénes somos.",
    "privacy_page": "Abre el pie de la home y busca Política de privacidad. Ábrela y confirma que carga.",
    "blog_presence": "Abre la home y busca Blog, Noticias o Artículos. Si no hay, el sitio todavía no tiene blog visible.",
    "blog_authors": "Abre el artículo y busca el nombre de quien lo escribió, cerca del título o al final.",
    "blog_toc": "Al inicio del artículo tiene que haber un índice que salte a cada sección.",
    "blog_tldr": "Lee las primeras líneas. Si no hay un resumen de 2 o 3 frases antes del cuerpo, falta.",
    "blog_faq": "Baja al final del artículo. Si no hay un bloque de preguntas y respuestas, falta.",
    "blog_headings": "Tiene que haber un solo título principal y secciones en orden, sin saltar de un nivel a otro.",
    "blog_urls": "Mira la dirección: minúsculas, guiones y sin parámetros.",
    "blog_speed": "Abre el artículo. Si el texto tarda más de un segundo y medio en aparecer, falta.",
}
_TECH_HOW = {
    "snippet_directives": "Abre la home y confirma que el texto importante se puede copiar y citar (no solo menús o legales).",
    "ga4": "En CreceRank, mira si las visitas de la marca ya aparecen conectadas. Si no, conecta la medición desde el panel.",
    "ga4_connected": "En el panel de la marca, conecta la medición de visitas con el botón de Google Analytics.",
    "gsc": "Si ya registraste el sitio en el buscador de Google, márcalo como listo. Si no, regístralo y confirma que eres el dueño.",
    "bing_webmaster": "Si ya registraste el sitio en el buscador de Microsoft, márcalo como listo. Si no, regístralo (ChatGPT se apoya en ese buscador).",
    "robots_txt": "Abre la dirección /robots.txt de tu sitio y confirma que carga una lista de reglas.",
    "ai_crawlers_access": "En /robots.txt confirma que no bloqueas a las IAs principales de leer el sitio.",
    "sitemap_xml": "Abre /sitemap.xml y confirma que lista las páginas del sitio.",
    "h1_tag": "En la home tiene que haber un solo título principal con la marca y qué hace.",
    "indexability": "La home no debe decirle a los buscadores que la oculten.",
    "ssr_content": "El texto principal de la home debe leerse al abrir la página, sin esperar animaciones.",
    "structured_data": "La home debería describir la empresa de forma clara para máquinas (ficha de negocio).",
    "internal_linking": "En la home tienen que haber enlaces a otras páginas del mismo sitio.",
    "http_errors": "Abre tres páginas del mapa del sitio y confirma que cargan bien.",
}


_STYLE_SCRIPT = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)


def _sections_plain(article: dict) -> str:
    """Reconstruye el cuerpo desde sections/faqs cuando el HTML no sirve."""
    chunks: list[str] = []
    prompt = article.get("prompt_answer") if isinstance(article.get("prompt_answer"), dict) else {}
    if str(prompt.get("prompt") or "").strip():
        chunks.append(str(prompt["prompt"]).strip())
    if str(prompt.get("answer") or "").strip():
        chunks.append(str(prompt["answer"]).strip())
    for bullet in prompt.get("bullets") or []:
        text = str(bullet or "").strip()
        if text:
            chunks.append(f"• {text}")
    for sec in article.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        h2 = str(sec.get("h2") or sec.get("title") or "").strip()
        if h2:
            chunks.append(h2)
        lead = str(sec.get("lead") or "").strip()
        if lead:
            chunks.append(lead)
        for para in sec.get("paragraphs") or []:
            text = str(para or "").strip()
            if text:
                chunks.append(text)
        for bullet in sec.get("bullets") or []:
            text = str(bullet or "").strip()
            if text:
                chunks.append(f"• {text}")
        quote = sec.get("quote") if isinstance(sec.get("quote"), dict) else {}
        qtext = str(quote.get("text") or "").strip()
        if qtext:
            cite = str(quote.get("cite") or "").strip()
            chunks.append(f"“{qtext}”" + (f" — {cite}" if cite else ""))
        for sub in sec.get("h3s") or []:
            if not isinstance(sub, dict):
                continue
            h3 = str(sub.get("h3") or "").strip()
            if h3:
                chunks.append(h3)
            for para in sub.get("paragraphs") or []:
                text = str(para or "").strip()
                if text:
                    chunks.append(text)
    faqs = article.get("faqs") if isinstance(article.get("faqs"), list) else []
    if faqs:
        chunks.append("Preguntas frecuentes")
        for row in faqs:
            if not isinstance(row, dict):
                continue
            q = str(row.get("q") or "").strip()
            a = str(row.get("a") or "").strip()
            if q:
                chunks.append(q)
            if a:
                chunks.append(a)
    return "\n\n".join(chunks).strip()


def article_plain(article: object, *, limit: int = 24000) -> str:
    """Texto completo del artículo de Content Studio, sin HTML, para el editor."""
    if not isinstance(article, dict):
        return ""
    title = str(article.get("title") or "").strip()
    tldr = article.get("tldr")
    if isinstance(tldr, str):
        lead = tldr.strip()
    elif isinstance(tldr, list):
        lead = " ".join(str(part).strip() for part in tldr if str(part).strip())
    else:
        lead = ""
    html = _STYLE_SCRIPT.sub(" ", str(article.get("html") or ""))
    plain = _WS.sub(" ", _TAG.sub(" ", html)).strip()
    # El CSS embebido a veces queda como texto; si el cuerpo no parece artículo, usa sections.
    css_like = bool(plain) and (
        plain.startswith(".")
        or "cs-article" in plain[:160]
        or "{color" in plain[:200]
        or (plain.count("{") >= 2 and plain.count("}") >= 2)
    )
    if css_like:
        plain = ""
    from_sections = _sections_plain(article)
    # Preferí HTML bueno; si no hay, el JSON de sections; si no, el lead.
    body = plain if (plain and len(plain.split()) >= 20) else (from_sections or plain or lead)
    author = article.get("author") if isinstance(article.get("author"), dict) else {}
    author_name = str(author.get("name") or "").strip()
    parts: list[str] = []
    if title:
        parts.append(title)
    if author_name:
        role = str(author.get("role") or "").strip()
        parts.append(f"Escrito por {author_name}" + (f" · {role}" if role else ""))
    if lead and lead not in body:
        parts.append(lead)
    if body:
        parts.append(body)
    return "\n\n".join(parts)[:limit].strip()


def _fill(template: str, params: object) -> str:
    values = params if isinstance(params, dict) else {}

    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        raw = values.get(key)
        return "" if raw is None else str(raw)

    return re.sub(r"\{([a-z_]+)\}", repl, template).strip()


def google_business_payload(kind: str, result: object) -> Optional[dict[str, Any]]:
    """Perfil ya elegido en Google Maps y sus recomendaciones. None si es software."""
    if str(kind or "") == "software":
        return None
    if not isinstance(result, dict):
        return {"status": "missing", "title": "", "profile": None, "recommendations": []}
    profile = result.get("profile") if isinstance(result.get("profile"), dict) else None
    if not result.get("found") or profile is None:
        return {"status": "none", "title": "", "profile": None, "recommendations": []}
    recs_raw = profile.get("recommendations")
    if not isinstance(recs_raw, list):
        recs_raw = result.get("recommendations") if isinstance(result.get("recommendations"), list) else []
    recommendations: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in recs_raw:
        if not isinstance(row, dict):
            continue
        rid = str(row.get("id") or "").strip()
        template = _GB_REC.get(rid)
        if not template or rid in seen:
            continue
        seen.add(rid)
        text = _fill(template, row.get("params"))
        if text:
            recommendations.append({"text": text, "ok": False})
    title = str(profile.get("title") or "").strip()
    rating = profile.get("rating")
    votes = profile.get("votes_count")
    return {
        "status": "ready",
        "title": title,
        "profile": {
            "title": title,
            "category": str(profile.get("category") or "").strip(),
            "address": str(profile.get("address") or "").strip(),
            "rating": rating if isinstance(rating, (int, float)) else None,
            "votes": int(votes) if isinstance(votes, (int, float)) else 0,
        },
        "recommendations": recommendations,
    }


_LISTADO_RE = re.compile(
    r"(mejores|best|top[- ]?\d|alternativas|versus|compar|cual-es-el-mejor|cuál-es-el-mejor|ranking|"
    r"plataformas[-/]|herramientas[-/]|providers?|guias?/)",
    re.I,
)
_ONBOARDING_PATH_RE = re.compile(
    r"/(legal|privacidad|privacy|terminos|términos|terms|cookies|ayuda|help|docs|soporte|support|onboarding)(/|$)",
    re.I,
)
# Docs de producto / ayuda (no el blog público).
_TOOL_DOCS_RE = re.compile(
    r"/(docs|help|ayuda|soporte|support|onboarding|getting-started|quickstart)(/|$)",
    re.I,
)
# Contenido interno del cliente (academia / academy): no recomendar en Piloto.
_INTERNAL_CONTENT_RE = re.compile(r"/(academia|academy)(/|$)", re.I)
_CORPORATE_PATH_RE = re.compile(
    r"^/($|nosotros|about|about-us|company|producto|productos|product|pricing|precios|integraciones|integrations|contacto|contact)(/|$)",
    re.I,
)
_EXTRA_DIRECTORY_HOSTS = {"apps.shopify.com", "play.google.com", "apps.apple.com"}


def _page_host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _root_host(url: str) -> str:
    host = _page_host(url)
    parts = host.split(".")
    if len(parts) > 2 and parts[-1] in {"com", "uy", "io", "ai", "co"}:
        return ".".join(parts[-2:])
    return host


def clean_cited_url(url: str) -> str:
    parsed = urlparse(str(url or "").strip())
    host = _page_host(url)
    if not host:
        return ""
    path = (parsed.path or "").rstrip("/")
    return f"https://{host}{path}"


def _host_is_competitor(host: str, competitor_hosts: object) -> bool:
    h = (host or "").lower().removeprefix("www.")
    if not h:
        return False
    labels = set(h.split("."))
    for raw in competitor_hosts or []:
        rival = str(raw or "").lower().removeprefix("www.").strip()
        if not rival:
            continue
        if h == rival or h.endswith("." + rival) or rival.endswith("." + h):
            return True
        root = _root_host(f"https://{h}/")
        rival_root = _root_host(f"https://{rival}/")
        if root and rival_root and root == rival_root:
            return True
        # Mirror tipo respond.rableb.com cuando el rival es respond.io
        rival_label = rival_root.split(".")[0] if rival_root else rival.split(".")[0]
        if len(rival_label) >= 5 and rival_label in labels:
            return True
    return False


def page_kind(url: str, *, brand_host: str = "", competitor_hosts: object = ()) -> str:
    """own | competitor | directory | onboarding | corporate | listado | other."""
    raw = str(url or "").strip()
    if not raw.startswith("http"):
        return "other"
    host = _page_host(raw)
    path = urlparse(raw).path or "/"
    brand = brand_host.lower().removeprefix("www.")
    if _ONBOARDING_PATH_RE.search(path):
        return "onboarding"
    if brand and (host == brand or host.endswith("." + brand)):
        return "own"
    if _host_is_competitor(host, competitor_hosts):
        return "competitor"
    root = _root_host(raw)
    if host in KNOWN_DIRECTORIES or root in KNOWN_DIRECTORIES or host in _EXTRA_DIRECTORY_HOSTS:
        return "directory"
    if _LISTADO_RE.search(path):
        return "listado"
    if path in ("", "/") or _CORPORATE_PATH_RE.search(path):
        return "corporate"
    return "other"


def listados_from_citations(
    pairs: object,
    *,
    brand_host: str = "",
    competitor_hosts: object = (),
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Listados citados: sin directorios, sin home corporativa y sin blogs de competidores."""
    counts: dict[str, int] = {}
    if not isinstance(pairs, list):
        return []
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or not pair:
            continue
        url = clean_cited_url(str(pair[0] or ""))
        try:
            n = int(pair[1]) if len(pair) > 1 else 1
        except (TypeError, ValueError):
            n = 1
        if not url or page_kind(url, brand_host=brand_host, competitor_hosts=competitor_hosts) != "listado":
            continue
        counts[url] = counts.get(url, 0) + max(1, n)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    out: list[dict[str, Any]] = []
    for url, cites in ranked[:limit]:
        path = urlparse(url).path.strip("/")
        slug = (path.split("/")[-1] if path else "").replace("-", " ")
        out.append({
            "url": url,
            "host": _root_host(url),
            "label": (slug or _root_host(url))[:90],
            "cites": cites,
        })
    return out


def cited_listados_for_scan(
    db: Session,
    scan_id: str,
    *,
    brand_host: str,
    competitor_hosts: object = (),
) -> list[dict[str, Any]]:
    rows = (
        db.query(RawResponse.sources)
        .join(ScanResult, ScanResult.id == RawResponse.scan_result_id)
        .filter(ScanResult.scan_id == scan_id, RawResponse.sources.isnot(None))
        .all()
    )
    pairs: list[tuple[str, int]] = []
    for (sources,) in rows:
        if not isinstance(sources, list):
            continue
        for item in sources:
            if isinstance(item, dict) and item.get("url"):
                pairs.append((str(item["url"]), 1))
    return listados_from_citations(
        pairs,
        brand_host=brand_host,
        competitor_hosts=competitor_hosts,
    )


# Orden de prioridad al recomendar contenido (1 = primero). “Tablas de referencias” =
# tablas comparativas (precios, features). “Benchmarks rankeados” = ranking con puntaje
# y criterios frente a alternativas del rubro.
CONTENT_PRIORITY = (
    ("original_metrics", 1, "Mediciones originales y trackeos del rubro"),
    ("reference_tables", 2, "Tablas de referencias (comparativas)"),
    ("ranked_benchmarks", 3, "Benchmarks rankeados"),
    ("location_facts", 4, "Facts y hechos de ubicaciones"),
    ("own_surveys", 5, "Encuestas propias y experimentos"),
    ("real_tests", 6, "Pruebas y comparaciones reales"),
    ("industry_trends", 7, "Datos y tendencias de las industrias"),
    ("best_of_lists", 8, "Listas de mejores o ranking"),
)
CONTENT_PRIORITY_RANK = {key: rank for key, rank, _ in CONTENT_PRIORITY}
CONTENT_PRIORITY_LABEL = {key: label for key, _, label in CONTENT_PRIORITY}


def content_priority_for_text(*parts: object) -> tuple[str, int, str]:
    """Clasifica un ángulo de contenido según el orden de prioridad del Piloto."""
    blob = " ".join(str(p or "") for p in parts).lower()
    checks = (
        ("original_metrics", ("medicion", "medición", "trackeo", "tiempo de respuesta", "tasa de", "promedio", "muestra", "analytics", "conversiones")),
        ("reference_tables", ("tabla", "comparativa de precios", "matriz", "feature", "ficha técnica", "side by side", "vs precios")),
        ("ranked_benchmarks", ("benchmark", "puntaje", "scorecard", "criterios ponderados", "ranking con nota")),
        ("location_facts", ("ciudad", "barrio", "país", "local", "montevideo", "buenos aires", "méxico", "ubicacion", "ubicación")),
        ("own_surveys", ("encuesta", "experimento", "a/b", "panel propio", "preguntamos a")),
        ("real_tests", ("probamos", "prueba real", "hands-on", "testeamos", "comparación real", "pusimos a prueba")),
        ("industry_trends", ("tendencia", "industria", "mercado 20", "informe del sector", "crecimiento del rubro")),
        ("best_of_lists", ("mejores", "top ", "ranking", "listado", "alternativas")),
    )
    for key, markers in checks:
        if any(m in blob for m in markers):
            return key, CONTENT_PRIORITY_RANK[key], CONTENT_PRIORITY_LABEL[key]
    return "best_of_lists", CONTENT_PRIORITY_RANK["best_of_lists"], CONTENT_PRIORITY_LABEL["best_of_lists"]


def own_data_briefs(
    *,
    name: str,
    country: str,
    keywords: object,
    prompts: object,
) -> list[dict[str, Any]]:
    """Ángulos citables, ordenados por prioridad de contenido (mediciones → listas)."""
    place = (country or "").strip() or "tu mercado"
    topics = [str(k).strip() for k in (keywords or []) if str(k or "").strip()][:4]
    topic = topics[0] if topics else "WhatsApp"
    prompt_blob = " ".join(str(p.get("text") if isinstance(p, dict) else p or "") for p in (prompts or [])[:6]).lower()
    briefs: list[dict[str, Any]] = [
        {
            "id": "response_time",
            "content_kind": "original_metrics",
            "title": f"Cuánto tardan las empresas de {place} en responder por chat",
            "why": "Medición original del rubro: las IA citan cifras propias con período y muestra.",
            "needs": [
                "Tiempo de respuesta promedio (minutos u horas), con el período medido",
                "Cuántas conversaciones entran en esa media",
                "Si el dato es de un rubro concreto (ecommerce, automotoras, etc.)",
            ],
        },
        {
            "id": "message_habits",
            "content_kind": "original_metrics",
            "title": f"Cómo manejan los mensajes las empresas de {place}",
            "why": f"Trackeo del rubro que solo {name} puede respaldar con su base de clientes.",
            "needs": [
                "Qué porcentaje atiende en horario de oficina frente a fuera de hora",
                "Cuántas personas suelen tocar un mismo chat antes de cerrarlo",
                "Si usan plantillas, bots o solo humanos, y en qué proporción",
            ],
        },
        {
            "id": "reference_table",
            "content_kind": "reference_tables",
            "title": f"Tabla de referencias: qué incluye cada opción de {topic} en {place}",
            "why": "Tabla comparativa (precios, features, plazos). No es un ranking: es una ficha lado a lado para decidir.",
            "needs": [
                "Filas: 4–6 alternativas reales del rubro (incluida la marca)",
                "Columnas: precio o rango, qué incluye, plazo, soporte",
                "Fecha de la comparación",
            ],
        },
        {
            "id": "ranked_benchmark",
            "content_kind": "ranked_benchmarks",
            "title": f"Benchmark rankeado de {topic} en {place}",
            "why": "Ranking con puntaje y criterios ponderados (no solo “mejores X” sin método).",
            "needs": [
                "Lista de criterios y el peso de cada uno",
                "Nota 1–10 por alternativa según esos criterios",
                "Quién midió y en qué fecha",
            ],
        },
        {
            "id": "local_peak",
            "content_kind": "location_facts",
            "title": f"En qué horarios pega más {topic} en {place}",
            "why": "Hecho local por día y hora: un listado genérico no lo tiene.",
            "needs": [
                "Los dos o tres bloques horarios con más mensajes",
                "Si cambia entre días de semana y fin de semana",
                "El período de la muestra",
            ],
        },
        {
            "id": "own_survey",
            "content_kind": "own_surveys",
            "title": f"Encuesta propia: qué priorizan los compradores de {topic} en {place}",
            "why": "Encuesta o experimento de la marca. Sin N y fechas, no sirve como cita.",
            "needs": [
                "Pregunta exacta y opciones",
                "Número de respuestas y fechas de campo",
                "El hallazgo principal en una frase",
            ],
        },
        {
            "id": "real_test",
            "content_kind": "real_tests",
            "title": f"Prueba real: {name} frente a 2 alternativas de {topic}",
            "why": "Comparación hands-on (misma tarea, mismos criterios), no opinión.",
            "needs": [
                "Qué se probó y con qué guion",
                "Resultado medible (tiempo, errores, costo)",
                "Capturas o logs que respalden el resultado",
            ],
        },
        {
            "id": "industry_trend",
            "content_kind": "industry_trends",
            "title": f"Tendencia del rubro: qué está cambiando en {topic} ({place})",
            "why": "Dato de industria con fuente; si es propio, indicar muestra y período.",
            "needs": [
                "La cifra o el cambio año a año",
                "Fuente (propia o externa con enlace)",
                "Qué implica para quien elige proveedor",
            ],
        },
        {
            "id": "best_of",
            "content_kind": "best_of_lists",
            "title": f"Mejores opciones de {topic} en {place} (con método)",
            "why": "Listado tipo ranking: va al final porque las IA ya ven muchos “top N” sin datos propios.",
            "needs": [
                "Criterios de inclusión",
                "Por qué entra cada opción",
                "Fecha de actualización",
            ],
        },
    ]
    if "automotor" in prompt_blob or "ecommerce" in prompt_blob or "carrito" in prompt_blob:
        briefs.append({
            "id": "recovery",
            "content_kind": "original_metrics",
            "title": f"Qué pasa con los carritos o leads que contestan tarde en {place}",
            "why": "Medición original del rubro. Sin el número de la marca, el artículo es opinión.",
            "needs": [
                "Tasa de recuperación o de cierre cuando se responde en menos de X minutos",
                "La misma tasa cuando la respuesta tarda más",
                "El tamaño de la muestra",
            ],
        })
    for row in briefs:
        kind = str(row.get("content_kind") or "best_of_lists")
        row["content_priority"] = CONTENT_PRIORITY_RANK.get(kind, 8)
        row["content_priority_label"] = CONTENT_PRIORITY_LABEL.get(kind, CONTENT_PRIORITY_LABEL["best_of_lists"])
    briefs.sort(key=lambda r: (int(r.get("content_priority") or 99), str(r.get("title") or "")))
    return briefs


def social_content_briefs(*, name: str, country: str, keywords: object) -> list[dict[str, Any]]:
    """Posts de texto para redes externas (LinkedIn, Reddit, etc.), no el sitio."""
    place = (country or "").strip() or "tu mercado"
    topics = [str(k).strip() for k in (keywords or []) if str(k or "").strip()][:3]
    topic = topics[0] if topics else name
    return [
        {
            "id": "linkedin_post",
            "channel": "linkedin",
            "title": f"Post en LinkedIn: un dato de {topic} en {place}",
            "why": "Contenido de texto en una red que las IA citan. No se publica en el sitio.",
            "angle": "Un hallazgo concreto + por qué importa + pregunta al final.",
        },
        {
            "id": "reddit_comment_thread",
            "channel": "reddit",
            "title": f"Aporte útil en Reddit sobre {topic}",
            "why": "Texto largo y concreto en un hilo relevante. Sin pitch agresivo.",
            "angle": "Respuesta a la pregunta del hilo con pasos y un dato verificable.",
        },
        {
            "id": "linkedin_carousel_copy",
            "channel": "linkedin",
            "title": f"Guion de carrusel LinkedIn: 5 errores al elegir {topic}",
            "why": "Texto listo para diseño. Refuerza entidad sin depender del blog.",
            "angle": "5 slides: problema → error → criterio → ejemplo → CTA suave.",
        },
    ]


def ugc_rows_for_piloto(db: object, brand_id: str, *, limit: int = 8) -> list[dict[str, Any]]:
    """Oportunidades de comentar en RRSS/UGC (Reddit, LinkedIn, YouTube, etc.)."""
    from app.dashboard.models import UgcMentionItem

    rows = (
        db.query(UgcMentionItem)
        .filter(UgcMentionItem.brand_id == brand_id, UgcMentionItem.commented.is_(False))
        .order_by(
            UgcMentionItem.relevance_score.desc().nullslast(),
            UgcMentionItem.created_at.desc(),
        )
        .limit(40)
        .all()
    )
    preferred = ("reddit", "linkedin", "youtube", "instagram", "quora", "twitter", "facebook", "tiktok")
    by_ch: dict[str, list] = {}
    for row in rows:
        ch = str(row.channel or "other").strip().lower() or "other"
        by_ch.setdefault(ch, []).append(row)
    ordered: list = []
    for ch in preferred:
        ordered.extend(by_ch.pop(ch, [])[:2])
    for ch in sorted(by_ch.keys()):
        ordered.extend(by_ch[ch][:1])
    out: list[dict[str, Any]] = []
    for row in ordered[:limit]:
        comments = list(row.suggested_comments or [])
        out.append(
            {
                "id": row.id,
                "channel": row.channel,
                "url": row.url,
                "title": row.title or row.url,
                "why": row.why_it_matters or "",
                "comment": (comments[0] if comments else "") or "",
                "relevance_score": row.relevance_score,
                "citation_count": row.citation_count,
            }
        )
    return out


def measurement_checklist(*, ga4: bool, gsc: bool) -> list[dict[str, Any]]:
    """Checks de mediciones alineados al accionable GEO “Mediciones” (lenguaje simple)."""
    from app.dashboard.piloto_mails.plain_copy import (
        client_facing_result,
        plain_summary,
        plain_title,
    )

    def _row(cid: str, *, ok: bool) -> dict[str, Any]:
        title = plain_title(cid)
        summary = plain_summary(cid, ok=ok)
        return {
            "id": cid,
            "label": title,
            "title": title,
            "ok": ok,
            "detail": summary,
            "summary": summary,
            "result": summary if ok else client_facing_result(cid, summary=summary, owner_only=True),
            "owner_only": not ok,
        }

    return [
        _row("ga4_connected", ok=bool(ga4)),
        _row("gsc", ok=bool(gsc)),
        _row("bing_webmaster", ok=False),
        _row("conversion_events", ok=False),
    ]


def _http_links(payload: dict[str, Any]) -> list[str]:
    raw = payload.get("sources") if isinstance(payload.get("sources"), list) else []
    links: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text.startswith("http") and text not in links:
            links.append(text)
    detail = str(payload.get("detail") or "").strip()
    if detail.startswith("http") and detail not in links:
        links.append(detail.split()[0])
    return links[:6]


def _credibility_article_links(urls: object) -> list[str]:
    """Artículos editables del blog público. Fuera academia interna, legales y tutoriales."""
    out: list[str] = []
    for raw in urls or []:
        url = str(raw or "").strip()
        if not url.startswith("http"):
            continue
        kind = page_kind(url)
        if kind == "onboarding":
            continue
        path = urlparse(url).path or "/"
        if _TOOL_DOCS_RE.search(path):
            continue
        if _INTERNAL_CONTENT_RE.search(path):
            continue
        if url not in out:
            out.append(url)
    return out[:6]


def _article_lang_from_links(links: object) -> str:
    """Idioma del artículo a partir de la URL (/en/ → inglés). Default español."""
    for raw in links or []:
        path = (urlparse(str(raw or "")).path or "").lower()
        if re.search(r"(^|/)en(/|$)", path) or "/en-" in path or path.endswith("/en"):
            return "en"
    return "es"


def _credibility_result(cid: str, links: list[str], *, authors: object = None) -> str:
    """Texto listo para pegar / aplicar. Idioma alineado al artículo (no plantillas genéricas)."""
    lang = _article_lang_from_links(links)
    en = lang == "en"
    where = links[0] if links else ("the blog article" if en else "el artículo del blog")
    author_name = ""
    author_role = ""
    author_bio = ""
    author_url = ""
    author_photo = ""
    for row in authors or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        author_name = name
        author_role = str(row.get("role") or "").strip()
        author_bio = str(row.get("bio") or "").strip()
        author_url = str(row.get("url") or row.get("linkedin") or row.get("profile") or "").strip()
        author_photo = str(row.get("photo") or row.get("photo_url") or row.get("image") or "").strip()
        break
    if cid == "blog_tldr":
        if en:
            return (
                f"CreceRank will add this block at the top of {where} (English, matching the article):\n\n"
                "In short\n"
                "Two or three concrete sentences from this article: what it solves, who it’s for, "
                "and the next step. No “in this post we’ll tell you”."
            )
        return (
            f"CreceRank propone este bloque al inicio de {where}:\n\n"
            "En breve\n"
            "Dos o tres frases concretas de este artículo: qué problema resuelve, para quién es "
            "y cuál es el siguiente paso. Sin “en este post te contamos”."
        )
    if cid == "blog_faq":
        if en:
            return (
                f"CreceRank will add an FAQ at the end of {where} (English):\n\n"
                "Frequently asked questions\n"
                "Three short Q&As written from this article’s topic — not generic placeholders. "
                "Generated when you approve execution."
            )
        return (
            f"CreceRank propone un bloque de preguntas frecuentes al final de {where}:\n\n"
            "Preguntas frecuentes\n"
            "Tres preguntas y respuestas cortas escritas a partir del tema de este artículo "
            "(no plantillas genéricas). Se generan al aprobar la ejecución."
        )
    if cid == "blog_presence":
        if en:
            return (
                "We didn’t find a blog with articles on your site (not linked from the homepage, "
                "and nothing clear in the sitemap or RSS).\n\n"
                "AI systems cite brands that publish their own guides and case studies. "
                "CreceRank can help you set up a blog and the first articles."
            )
        return (
            "No encontramos un blog con artículos en tu sitio (ni enlazado desde la home "
            "ni en el sitemap o el RSS).\n\n"
            "Las IA citan mejor a marcas que publican guías y casos propios. "
            "CreceRank te puede ayudar a armar el blog y los primeros artículos."
        )
    if cid == "blog_authors":
        who = author_name or ("the site author" if en else "el autor del sitio")
        role_bit = f" ({author_role})" if author_role else ""
        if author_name:
            found_line = (
                f"On {where}, the author currently appears as “{who}”{role_bit}, "
                f"but the byline is incomplete."
                if en
                else f"En {where} el autor aparece como «{who}»{role_bit}, "
                f"pero la ficha está incompleta."
            )
        else:
            found_line = (
                f"On {where}, it isn’t clear who wrote the article."
                if en
                else f"En {where} no se ve con claridad quién escribió el artículo."
            )
        bits = []
        if author_bio:
            bits.append(author_bio)
        else:
            bits.append("a short bio is missing" if en else "falta una bio corta")
        if author_url:
            bits.append(f"profile link: {author_url}" if en else f"link al perfil: {author_url}")
        else:
            bits.append("a public profile link is missing" if en else "falta un link a su perfil público")
        if author_photo:
            bits.append("photo found" if en else "foto encontrada")
        else:
            bits.append("no usable photo found" if en else "no encontramos una foto usable")
        detail = "; ".join(bits)
        if en:
            return (
                f"{found_line} Today: {detail}.\n\n"
                "CreceRank can complete the author card on the article with name, photo, "
                "a short real bio, and a public link (website or LinkedIn). "
                "If there’s no photo on the site, we’ll ask you for one when you approve."
            )
        return (
            f"{found_line} Hoy: {detail}.\n\n"
            "CreceRank puede completar la ficha del autor en el artículo con nombre, foto, "
            "una bio corta real y un enlace público (web o LinkedIn). "
            "Si no hay foto en el sitio, te la pedimos cuando apruebes."
        )
    if cid == "blog_toc":
        if en:
            return (
                f"CreceRank will add a table of contents at the top of {where}:\n\n"
                "In this article\n"
                "Anchors to each real H2 in the article (generated on execution)."
            )
        return (
            f"CreceRank propone este índice al inicio de {where}:\n\n"
            "En este artículo\n"
            "Anclas a cada H2 real del artículo (se genera al ejecutar)."
        )
    if cid == "about_page":
        return (
            "CreceRank will publish an About page (who you are, track record, contact) and link it from the menu or footer."
            if en
            else "CreceRank propone publicar Sobre nosotros (quiénes son, trayectoria, contacto) y enlazarla desde el menú o el pie."
        )
    if cid == "privacy_page":
        return (
            "CreceRank will publish a privacy policy and link it from the footer on every page."
            if en
            else "CreceRank propone publicar la política de privacidad y enlazarla desde el pie de todas las páginas."
        )
    return _CREDIBILITY_ACTION.get(cid, "")


def _site_has_page(brand_url: str, *, kind: str) -> bool:
    """Rechequeo rápido: si la página ya existe, no la recomendamos."""
    import httpx
    from urllib.parse import urljoin

    from app.dashboard.geo_digest_credibility import (
        _ABOUT_LINK,
        _ABOUT_PATHS,
        _PRIVACY_LINK,
        _PRIVACY_PATHS,
        find_linked_page,
    )

    base = str(brand_url or "").strip()
    if base and not base.startswith("http"):
        base = f"https://{base}"
    if not base:
        return False
    link_re = _ABOUT_LINK if kind == "about" else _PRIVACY_LINK
    paths = _ABOUT_PATHS if kind == "about" else _PRIVACY_PATHS
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": "CreceRank/1.0"}) as client:
            home = client.get(base)
            html_doc = home.text if home.status_code == 200 else ""
            found, _how = find_linked_page(html_doc, site_url=base, link_re=link_re, fallback_paths=paths)
            candidates = [found] if found else []
            candidates.extend(urljoin(base, path) for path in paths[:5])
            for url in candidates:
                if not url:
                    continue
                try:
                    res = client.get(url)
                except Exception:
                    continue
                if res.status_code == 200 and len((res.text or "").strip()) > 400:
                    return True
    except Exception:
        return False
    return False


def credibility_from_digest(
    items: object,
    *,
    brand_url: str = "",
    site_authors: object = None,
    ensure_authors: bool = True,
) -> list[dict[str, Any]]:
    """Recomendaciones de credibilidad del último digest, en el orden del mail."""
    if not isinstance(items, list):
        return []
    # Solo lo que todavía falta y vale la pena. Si Sobre nosotros / privacidad ya están, no salen.
    live_ok = {
        "about_page": _site_has_page(brand_url, kind="about") if brand_url else False,
        "privacy_page": _site_has_page(brand_url, kind="privacy") if brand_url else False,
    }
    by_id: dict[str, dict[str, Any]] = {}
    article_links: list[str] = []
    for item in items:
        if not isinstance(item, dict) or str(item.get("kind") or "") != "technical":
            continue
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        cid = str(payload.get("check_id") or "").strip()
        action = _CREDIBILITY_ACTION.get(cid)
        if not action or cid in by_id:
            continue
        ok = bool(item.get("ok")) or bool(live_ok.get(cid))
        if ok:
            # Guardamos ok=True solo por si el digest lo necesita; el piloto filtra los ok.
            by_id[cid] = {
                "id": cid,
                "title": _CREDIBILITY_TITLE.get(cid, cid),
                "text": action,
                "result": "",
                "summary": "",
                "how": "",
                "links": [],
                "ok": True,
            }
            continue
        all_links = _http_links(payload)
        links = _credibility_article_links(all_links)
        for url in links:
            if url not in article_links:
                article_links.append(url)
        summary = str(payload.get("summary") or "").strip()
        how = _CREDIBILITY_HOW.get(cid, "Abre el enlace y confirma si ya está.")
        if all_links and not links:
            summary = "En la muestra no quedó un artículo editable (había academia interna, legales o tutoriales)."
            how = "Abre un artículo del blog público (no academia interna, legales ni tutoriales de la herramienta). Ahí se mira este punto."
        result = _credibility_result(cid, links, authors=site_authors)
        by_id[cid] = {
            "id": cid,
            "title": _CREDIBILITY_TITLE.get(cid, cid),
            "text": action,
            "result": result,
            "summary": summary[:280],
            "how": how,
            "links": links,
            "ok": False,
        }

    def _looks_like_missing_blog(row: dict[str, Any]) -> bool:
        """Solo cuando el digest dice que no hay blog/artículos (no por links filtrados)."""
        summary = str(row.get("summary") or "").lower()
        result = str(row.get("result") or "").lower()
        cid = str(row.get("id") or "")
        if cid == "blog_presence" and not row.get("ok"):
            return True
        if "no encontramos artículos" in summary or "sitemap ni en el rss" in summary:
            return True
        if "no encontramos un blog" in result or "didn’t find a blog" in result:
            return True
        return False

    # Sin artículos: una sola recomendación de “armar blog”, no 7 textos de byline/FAQ.
    blog_open = [
        cid
        for cid, row in by_id.items()
        if not row.get("ok") and (cid == "blog_presence" or cid.startswith("blog_"))
    ]
    if blog_open and all(_looks_like_missing_blog(by_id[cid]) for cid in blog_open):
        for cid in list(blog_open):
            by_id.pop(cid, None)
        by_id["blog_presence"] = {
            "id": "blog_presence",
            "title": _CREDIBILITY_TITLE["blog_presence"],
            "text": _CREDIBILITY_ACTION["blog_presence"],
            "result": _credibility_result("blog_presence", [], authors=site_authors),
            "summary": "No encontramos artículos de blog para evaluar autor, resumen o FAQ.",
            "how": _CREDIBILITY_HOW["blog_presence"],
            "links": [],
            "ok": False,
        }
    else:
        # Si hay artículos a tocar y no vino "autores" como falta, lo sumamos:
        # mejorar byline es prioritario para citabilidad aunque el digest lo diera por ok a medias.
        open_blog = [cid for cid, row in by_id.items() if not row.get("ok") and cid.startswith("blog_")]
        authors_row = by_id.get("blog_authors")
        if ensure_authors and open_blog and (authors_row is None or authors_row.get("ok")):
            links = list(article_links[:3])
            by_id["blog_authors"] = {
                "id": "blog_authors",
                "title": _CREDIBILITY_TITLE["blog_authors"],
                "text": _CREDIBILITY_ACTION["blog_authors"],
                "result": _credibility_result("blog_authors", links, authors=site_authors),
                "summary": "Conviene reforzar el autor aunque el digest no lo marcara como fallido.",
                "how": _CREDIBILITY_HOW["blog_authors"],
                "links": links,
                "ok": False,
            }

    return [by_id[cid] for cid in _CREDIBILITY_ORDER if cid in by_id]


def technical_review_from_digest(items: object) -> list[dict[str, Any]]:
    """Controles técnicos del digest que no son credibilidad, para revisarlos a mano."""
    from app.dashboard.piloto_mails.plain_copy import (
        client_facing_result,
        is_client_owned_check,
        plain_howto,
        plain_summary,
        plain_title,
    )

    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or str(item.get("kind") or "") != "technical" or item.get("ok"):
            continue
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        cid = str(payload.get("check_id") or "").strip()
        if not cid or cid in _CREDIBILITY_ACTION or cid in seen:
            continue
        seen.add(cid)
        raw_title = str(item.get("title") or payload.get("title") or cid).strip()
        raw_summary = str(payload.get("summary") or "").strip()
        title = plain_title(cid, raw_title)[:120]
        summary = plain_summary(cid, ok=False, fallback=raw_summary)[:420]
        howto = plain_howto(cid)
        how = howto or _TECH_HOW.get(cid) or "Ábrelo en el sitio y confirma si ya está."
        owner_only = is_client_owned_check(cid)
        result = client_facing_result(cid, summary=summary, owner_only=owner_only) if owner_only else (
            f"{summary}\n\n{how}".strip() if how else summary
        )
        out.append({
            "id": cid,
            "title": title,
            "summary": summary[:280],
            "how": how,
            "result": result,
            "links": _http_links(payload),
            "ok": False,
            "owner_only": owner_only,
        })
    return out


def listings_from_digest(items: object) -> list[dict[str, Any]]:
    """Fuentes del digest que son listados (directorios y comparadores)."""
    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict) or str(item.get("kind") or "") != "directory":
            continue
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        if not directory_payload_allowed(payload):
            continue
        host = str(payload.get("host") or "").strip()
        name = str(payload.get("name") or item.get("title") or host).strip()
        if not name:
            continue
        signup = str(payload.get("signup_url") or "").strip()
        known = payload.get("known") is True
        cites = payload.get("citation_count")
        try:
            cites_n = int(cites) if cites is not None else 0
        except (TypeError, ValueError):
            cites_n = 0
        out.append({
            "text": name[:120],
            "code": host[:80],
            "ok": payload.get("listed") is True or bool(item.get("ok")),
            "url": signup[:240],
            "action": "register" if known and signup else "email",
            "cites": cites_n,
        })
    return out


def digest_rows_for_brand(db: Session, brand_id: str) -> list[dict[str, Any]]:
    run = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand_id)
        .order_by(GeoDigestRun.created_at.desc())
        .first()
    )
    if run is None:
        return []
    return [
        {
            "kind": item.kind,
            "title": item.title,
            "ok": bool(item.ok),
            "payload": item.payload if isinstance(item.payload, dict) else {},
        }
        for item in (run.items or [])
        if not item.dismissed
    ]


_GAP_ORDER = {"gap": 0, "weak": 1, "covered": 2}
_GAP_LABEL = {"gap": "Hueco de contenido", "weak": "A mejorar", "covered": "Ya cubierto"}
_EXAMPLE_LINK_RE = re.compile(
    r'<a\b[^>]*(?:ejemplo|example)[^>]*>[\s\S]*?</a>',
    re.I,
)
_AUTHOR_ASIDE_RE = re.compile(
    r'<aside class="cs-author">[\s\S]*?</aside>',
    re.I,
)


def article_display_html(article: object, *, site_authors: object = None) -> str:
    """HTML del artículo como en Content Studio, con autor real del sitio si existe."""
    if not isinstance(article, dict) or not article:
        return ""
    data = dict(article)
    english = bool(data.get("english"))
    author = ensure_person_author(
        data.get("author") if isinstance(data.get("author"), dict) else {},
        keyword=str(data.get("keyword") or ""),
        brand=str(data.get("brand_name") or data.get("brand") or ""),
        country=str(data.get("country") or ""),
        english=english,
        site_authors=site_authors,
        allow_example_links=not bool(site_authors),
    )
    data["author"] = author
    data["site_authors"] = list(site_authors or [])
    html_doc = ""
    if isinstance(data.get("sections"), list) and data["sections"]:
        try:
            html_doc = sanitize_published_html(assemble_article_html(data, english=english))
        except Exception:
            html_doc = ""
    if not html_doc:
        html_doc = sanitize_published_html(str(data.get("html") or ""))
    if not html_doc:
        return ""
    html_doc = _EXAMPLE_LINK_RE.sub("", html_doc)
    name = str(author.get("name") or "").strip()
    role = str(author.get("role") or "").strip()
    bio = str(author.get("bio") or "").strip()
    if name and _AUTHOR_ASIDE_RE.search(html_doc):
        label = "Written by" if english else "Escrito por"
        updated = "Updated" if english else "Actualizado"
        published = str(data.get("date_published") or "").strip()
        safe_name = html_lib.escape(name)
        safe_role = html_lib.escape(role)
        safe_bio = html_lib.escape(bio)
        safe_published = html_lib.escape(published)
        aside = (
            f'<aside class="cs-author"><p class="cs-author-kicker">{label}</p>'
            f"<p><strong>{safe_name}</strong>"
            f'{f" · {safe_role}" if safe_role else ""}</p>'
            f'{f"<p>{safe_bio}</p>" if safe_bio else ""}'
            f'{f"<p>{updated} {safe_published}</p>" if safe_published else ""}'
            f"</aside>"
        )
        html_doc = _AUTHOR_ASIDE_RE.sub(aside, html_doc, count=1)
    return html_doc.strip()


def ideas_from_content_studio(
    rows: object,
    *,
    limit: int = 12,
    site_authors: object = None,
) -> list[dict[str, Any]]:
    """Recomendaciones del content gap que usa Content Studio para generar artículos."""
    if not isinstance(rows, list):
        return []
    site_name = ""
    for row in site_authors or []:
        if isinstance(row, dict) and str(row.get("name") or "").strip():
            site_name = str(row["name"]).strip()
            break
    ranked: list[tuple[int, int, str, str, str, str, str, str, str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("keyword") or "").strip()
        if not title:
            continue
        analysis = row.get("analysis") if isinstance(row.get("analysis"), dict) else {}
        status = str(analysis.get("gap_status") or "gap").strip().lower()
        try:
            rank_n = int(row.get("rank")) if row.get("rank") is not None else 99
        except (TypeError, ValueError):
            rank_n = 99
        why = str(analysis.get("headline") or "").strip()
        article = row.get("article") if isinstance(row.get("article"), dict) else {}
        html_doc = article_display_html(article, site_authors=site_authors) if article else ""
        patched = dict(article) if article else {}
        if site_name:
            base_author = patched.get("author") if isinstance(patched.get("author"), dict) else {}
            patched["author"] = {
                **base_author,
                "name": site_name,
                "links": [],
            }
        body = article_plain(patched if patched else article)
        headline = str((patched or article).get("title") or "").strip()
        author = ""
        auth = (patched or article).get("author") if isinstance((patched or article).get("author"), dict) else {}
        author = str(auth.get("name") or "").strip()
        if is_team_author_name(author):
            author = site_name
        elif not author and site_name:
            author = site_name
        keyword_id = str(row.get("keyword_id") or "").strip()
        ranked.append(
            (_GAP_ORDER.get(status, 9), rank_n, title, status, why, body, headline, author, html_doc, keyword_id)
        )
    ranked.sort(key=lambda item: (item[0], item[1], item[2].lower()))
    out: list[dict[str, Any]] = []
    for _order, _rank, title, status, why, body, headline, author, html_doc, keyword_id in ranked:
        kind, prio, prio_label = content_priority_for_text(title, why, headline)
        item: dict[str, Any] = {
            "type": _GAP_LABEL.get(status, "Content gap"),
            "title": title[:180],
            "why": why[:180],
            "page_type": recommended_page_type(classify_intent_heuristic(title), False),
            "content_kind": kind,
            "content_priority": prio,
            "content_priority_label": prio_label,
        }
        if keyword_id:
            item["keyword_id"] = keyword_id[:64]
        if headline:
            item["headline"] = headline[:180]
        if author:
            item["author"] = author[:80]
        if html_doc:
            item["html"] = html_doc
        if body:
            item["body"] = body
            item["ready"] = True
        elif html_doc:
            item["ready"] = True
        out.append(item)
        if len(out) >= limit:
            break
    out.sort(
        key=lambda row: (
            int(row.get("content_priority") or 99),
            0 if row.get("type") == "Hueco de contenido" else 1,
            str(row.get("title") or "").lower(),
        )
    )
    return out


def load_content_gap_ideas(
    db: Session,
    brand_id: str,
    *,
    brand_url: str = "",
    site_authors: object = None,
) -> list[dict[str, Any]]:
    run = (
        db.query(ContentStudioRun)
        .filter(ContentStudioRun.brand_id == brand_id)
        .order_by(ContentStudioRun.created_at.desc())
        .first()
    )
    if run is None:
        return []
    authors = list(site_authors or [])
    if not authors and brand_url:
        authors = fetch_site_authors(brand_url)
    rows = [
        {
            "keyword": kw.keyword,
            "keyword_id": kw.id,
            "rank": kw.rank,
            "analysis": kw.analysis if isinstance(kw.analysis, dict) else {},
            "article": kw.article if isinstance(kw.article, dict) else {},
        }
        for kw in (run.keywords or [])
    ]
    return ideas_from_content_studio(rows, site_authors=authors)


def extract_ideas(cache: object) -> list[dict[str, str]]:
    if not isinstance(cache, dict):
        return []
    plan = cache.get("plan") if isinstance(cache.get("plan"), dict) else cache
    ideas = plan.get("ideas") if isinstance(plan, dict) else None
    if not isinstance(ideas, list):
        return []
    out: list[dict[str, str]] = []
    for idea in ideas:
        if not isinstance(idea, dict):
            continue
        title = str(idea.get("title") or idea.get("recommended_title") or "").strip()
        if not title:
            continue
        kind = str(idea.get("format") or idea.get("type") or idea.get("channel") or "Idea").strip()
        why = str(
            idea.get("why")
            or idea.get("rationale")
            or idea.get("reason")
            or idea.get("angle")
            or idea.get("summary")
            or ""
        ).strip()
        ckind, prio, prio_label = content_priority_for_text(title, why, kind)
        out.append(
            {
                "type": kind[:40] or "Idea",
                "title": title[:180],
                "why": why[:180],
                "content_kind": ckind,
                "content_priority": prio,
                "content_priority_label": prio_label,
            }
        )
        if len(out) >= 12:
            break
    out.sort(key=lambda row: (int(row.get("content_priority") or 99), str(row.get("title") or "").lower()))
    return out


def last_analysis_label(started_at: Optional[datetime], *, now: Optional[datetime] = None) -> str:
    if started_at is None:
        return "Todavía no hay un análisis"
    moment = now or datetime.now(timezone.utc)
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    delta = moment - started_at
    hours = delta.total_seconds() / 3600
    if hours < 1:
        return "Último análisis: recién"
    if hours < 24:
        n = max(1, int(hours))
        return f"Último análisis: hace {n} h" if n != 1 else "Último análisis: hace 1 h"
    days = max(1, int(hours // 24))
    if days == 1:
        return "Último análisis: hace 1 día"
    return f"Último análisis: hace {days} días"


def _wordpress_snapshot(db: Session, brand_id: str) -> dict[str, Any]:
    try:
        from app.dashboard.cms.connections import connection_public_dict, get_connection

        return connection_public_dict(get_connection(db, brand_id))
    except Exception:
        return {"connected": False, "platform": "wordpress"}


def camino_geo_snapshot(db: Session, brand_id: str) -> Optional[dict[str, Any]]:
    brand_id = str(brand_id or "").strip()
    if not brand_id:
        return None
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if brand is None:
        return None

    scans = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            Scan.finished_at.isnot(None),
            Scan.visibility_pct.isnot(None),
        )
        .order_by(Scan.started_at.desc())
        .limit(8)
        .all()
    )
    history = [scan for scan in scans if not _scan_errored(scan.summary)]
    latest = history[0] if history else None
    previous = history[1] if len(history) > 1 else None
    current = _num(latest.visibility_pct) if latest else None
    prev = _num(previous.visibility_pct) if previous else None
    summary = latest.summary if latest and isinstance(latest.summary, dict) else {}

    prompt_rows = (
        db.query(AnalysisPrompt)
        .filter(
            AnalysisPrompt.brand_id == brand.id,
            AnalysisPrompt.deleted_at.is_(None),
            AnalysisPrompt.included_in_scan.is_(True),
        )
        .order_by(AnalysisPrompt.order.asc())
        .all()
    )
    prompts = [{"text": str(p.text or "").strip()} for p in prompt_rows if str(p.text or "").strip()]
    technical, trust, has_audit = extract_open_checks(
        latest.geo_recommendations_cache if latest else None
    )
    name = brand_display_name(db, brand, latest)
    delta = None
    if current is not None and prev is not None:
        delta = round(current - prev, 1)
    owner = brand_owner_user(db, brand)
    iso = (brand.country_iso or "").strip().upper()
    country = get_country_name(iso) if iso else ""
    digest_rows = digest_rows_for_brand(db, brand.id)
    keywords = []
    for row in brand.keywords or []:
        text = str(row.keyword or "").strip()
        if text:
            keywords.append(text[:80])
    rivals = competitor_hosts_from_summary(summary)
    host = _host(brand.url)
    site_authors = fetch_site_authors(brand.url or "")
    ideas = load_content_gap_ideas(
        db,
        brand.id,
        brand_url=brand.url or "",
        site_authors=site_authors,
    )
    ideas_source = "content_gap" if ideas else ""
    if not ideas:
        ideas = extract_ideas(brand.content_recommendations_cache)

    return {
        "brand_id": brand.id,
        "name": name,
        "url": (brand.url or "").strip(),
        "host": host,
        "visibility_pct": current,
        "previous_visibility_pct": prev,
        "delta_pp": delta,
        "last_scan_at": latest.started_at.isoformat() if latest and latest.started_at else None,
        "last_analysis": last_analysis_label(latest.started_at if latest else None),
        "scan_count": len(history),
        "ga4_connected": bool(brand.ga4_property_id or brand.ga4_refresh_token_enc),
        "gsc_connected": bool(brand.gsc_site_url),
        "prompt_count": len(prompts),
        "prompt_slots": max_prompt_slots_for_user(owner) if owner else 8,
        "country": country,
        "keywords": keywords[:8],
        "prompts": prompts[:8],
        "competitors": extract_competitors(summary),
        "technical": technical,
        "trust": trust,
        "has_audit": has_audit,
        "ideas": ideas,
        "ideas_source": ideas_source,
        "authors": site_authors,
        "google_business": google_business_payload(
            infer_brand_kind(keywords, name),
            (load_profile_cache(brand).get("result")),
        ),
        "credibility": credibility_from_digest(
            digest_rows,
            brand_url=brand.url or "",
            site_authors=site_authors,
            ensure_authors=True,
        ),
        "technical_review": technical_review_from_digest(digest_rows),
        "listings": listings_from_digest(digest_rows),
        "listados": cited_listados_for_scan(
            db,
            latest.id,
            brand_host=host,
            competitor_hosts=rivals,
        ) if latest else [],
        "own_data": own_data_briefs(
            name=name,
            country=country,
            keywords=keywords,
            prompts=prompts,
        ),
        "measurements": measurement_checklist(
            ga4=bool(brand.ga4_property_id or brand.ga4_refresh_token_enc),
            gsc=bool(brand.gsc_site_url),
        ),
        "ugc": ugc_rows_for_piloto(db, brand.id),
        "social_content": social_content_briefs(name=name, country=country, keywords=keywords),
        "content_priority_guide": [
            {"rank": rank, "key": key, "label": label} for key, rank, label in CONTENT_PRIORITY
        ],
        "wordpress": _wordpress_snapshot(db, brand.id),
    }


_PILOTO_ARTICLE_JOBS: dict[str, dict[str, Any]] = {}


def _idea_from_article(
    *,
    keyword: str,
    article: dict[str, Any],
    site_authors: object = None,
) -> dict[str, Any]:
    html_doc = article_display_html(article, site_authors=site_authors)
    body = article_plain({**article, "html": html_doc or article.get("html")})
    author = ""
    auth = article.get("author") if isinstance(article.get("author"), dict) else {}
    author = str(auth.get("name") or "").strip()
    if site_authors and (not author or is_team_author_name(author)):
        for row in site_authors or []:
            if isinstance(row, dict) and str(row.get("name") or "").strip():
                author = str(row["name"]).strip()
                break
    headline = str(article.get("title") or "").strip()
    return {
        "title": keyword[:180],
        "headline": (headline or keyword)[:180],
        "author": author[:80],
        "body": body,
        "html": html_doc,
        "ready": bool(html_doc or (body and len(body) > 120)),
        "page_type": recommended_page_type(classify_intent_heuristic(keyword), False),
        "type": "Hueco de contenido",
    }


def generate_piloto_article(db: Session, brand_id: str, keyword: str) -> dict[str, Any]:
    """Misma lógica que Content Studio, para la simulación de Piloto. Puede persistir en el run si hay keyword."""
    from sqlalchemy.orm.attributes import flag_modified

    from app.dashboard.content_studio_analyze import sanitize_justification
    from app.dashboard.content_studio_generate import generate_keyword_article
    from app.dashboard.content_studio_service import _brand_context, domain_from_brand_url

    brand_id = str(brand_id or "").strip()
    keyword = str(keyword or "").strip()
    if not brand_id or not keyword:
        raise ValueError("Falta la marca o la keyword")
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if brand is None:
        raise ValueError("Marca no encontrada")

    site_authors = fetch_site_authors(brand.url or "")
    run = (
        db.query(ContentStudioRun)
        .filter(ContentStudioRun.brand_id == brand.id)
        .order_by(ContentStudioRun.created_at.desc())
        .first()
    )
    kw_row = None
    analysis: dict[str, Any] = {}
    if run is not None:
        needle = keyword.lower()
        for row in run.keywords or []:
            if str(row.keyword or "").strip().lower() == needle:
                kw_row = row
                break
        if kw_row is None:
            for row in run.keywords or []:
                text = str(row.keyword or "").strip().lower()
                if needle in text or text in needle:
                    kw_row = row
                    break
        if kw_row is not None:
            analysis = kw_row.analysis if isinstance(kw_row.analysis, dict) else {}
            existing = kw_row.article if isinstance(kw_row.article, dict) else {}
            if existing.get("html") or existing.get("sections"):
                idea = _idea_from_article(keyword=keyword, article=existing, site_authors=site_authors)
                idea["keyword_id"] = str(kw_row.id)
                return idea

    sample, palette, prompts = _brand_context(brand)
    brand_name = getattr(brand, "official_name", None) or domain_from_brand_url(brand.url or "") or "marca"
    country_iso = (brand.country_iso or (run.country_iso if run else "") or "UY").strip().upper()[:2]
    if not analysis:
        analysis = {
            "content_type": "guide",
            "target_word_count": 1200,
            "gap_status": "gap",
            "headline": f"{brand_name} no aparece hoy en el top 10",
            "justification": {"reasons": [f"Keyword: {keyword}"]},
            "top_urls": [],
        }
    article = generate_keyword_article(
        keyword=keyword,
        brand_name=brand_name,
        brand_url=brand.url or "",
        country_iso=country_iso,
        writing_sample=sample,
        analysis=sanitize_justification(analysis),
        palette=palette,
        brand_prompts=prompts,
        site_authors=site_authors,
    )
    if kw_row is not None:
        kw_row.article = article
        flag_modified(kw_row, "article")
        kw_row.status = "ready"
        from datetime import datetime as _dt

        kw_row.generated_at = _dt.now(timezone.utc)
        kw_row.error_message = None
        db.commit()
    idea = _idea_from_article(keyword=keyword, article=article, site_authors=site_authors)
    if kw_row is not None:
        idea["keyword_id"] = str(kw_row.id)
    return idea


def start_piloto_article_job(brand_id: str, keyword: str) -> dict[str, Any]:
    import threading
    import uuid

    from app.database import SessionLocal

    job_id = str(uuid.uuid4())
    _PILOTO_ARTICLE_JOBS[job_id] = {
        "status": "generating",
        "brand_id": str(brand_id or "").strip(),
        "keyword": str(keyword or "").strip(),
        "idea": None,
        "error": None,
    }

    def _run() -> None:
        db = SessionLocal()
        try:
            idea = generate_piloto_article(db, brand_id, keyword)
            _PILOTO_ARTICLE_JOBS[job_id] = {
                **_PILOTO_ARTICLE_JOBS.get(job_id, {}),
                "status": "ready",
                "idea": idea,
                "error": None,
            }
        except Exception as exc:
            _PILOTO_ARTICLE_JOBS[job_id] = {
                **_PILOTO_ARTICLE_JOBS.get(job_id, {}),
                "status": "failed",
                "idea": None,
                "error": str(exc)[:400],
            }
        finally:
            db.close()

    threading.Thread(target=_run, daemon=True).start()
    return {"job_id": job_id, "status": "generating"}


def piloto_article_job(job_id: str) -> Optional[dict[str, Any]]:
    job = _PILOTO_ARTICLE_JOBS.get(str(job_id or "").strip())
    if not job:
        return None
    return {
        "job_id": str(job_id),
        "status": job.get("status") or "generating",
        "keyword": job.get("keyword") or "",
        "idea": job.get("idea"),
        "error": job.get("error"),
    }


_MAILTO_RE = re.compile(r"mailto:([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})", re.I)
_EMAIL_RE = re.compile(r"\b([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})\b")
_CONTACT_PATHS = (
    "/contacto",
    "/contact",
    "/contactanos",
    "/contact-us",
    "/about",
    "/sobre-nosotros",
    "/nosotros",
    "/equipo",
    "/team",
    "/advertise",
    "/publicidad",
    "/colabora",
    "/write-for-us",
)


def find_listado_contact(listado_url: str) -> dict[str, str]:
    """Busca un mail o página de contacto en el listado (y rutas típicas del mismo host)."""
    import httpx
    from urllib.parse import urljoin

    url = str(listado_url or "").strip()
    if not url.startswith("http"):
        return {"email": "", "contact_url": "", "page_title": "", "host": ""}
    host = _page_host(url)
    root = f"https://{host}/"
    emails: list[str] = []
    contact_url = ""
    page_title = ""
    skip = {"noreply", "no-reply", "donotreply", "example", "sentry", "wixpress", "cloudflare"}

    def _eat(html_doc: str, page_url: str) -> None:
        nonlocal contact_url, page_title
        if not html_doc:
            return
        title_m = re.search(r"<title[^>]*>([^<]{3,120})</title>", html_doc, re.I)
        if title_m and not page_title:
            page_title = re.sub(r"\s+", " ", title_m.group(1)).strip()[:120]
        for match in _MAILTO_RE.finditer(html_doc):
            mail = match.group(1).lower()
            if any(part in mail for part in skip):
                continue
            if mail not in emails:
                emails.append(mail)
        for match in _EMAIL_RE.finditer(html_doc[:120_000]):
            mail = match.group(1).lower()
            if any(part in mail for part in skip):
                continue
            if mail not in emails:
                emails.append(mail)
        if not contact_url:
            for href in re.findall(r'href=["\']([^"\'#]+)["\']', html_doc[:80_000], re.I):
                low = href.lower()
                if any(tok in low for tok in ("contact", "contacto", "advertise", "publicidad", "write-for", "colabor")):
                    contact_url = urljoin(page_url, href).split("?")[0]
                    break

    try:
        with httpx.Client(timeout=8.0, follow_redirects=True, headers={"User-Agent": "CreceRank/1.0"}) as client:
            try:
                res = client.get(url)
                if res.status_code == 200:
                    _eat(res.text or "", str(res.url))
            except Exception:
                pass
            for path in _CONTACT_PATHS:
                if emails and contact_url:
                    break
                try:
                    res = client.get(urljoin(root, path))
                except Exception:
                    continue
                if res.status_code == 200 and len((res.text or "").strip()) > 200:
                    _eat(res.text or "", str(res.url))
    except Exception:
        pass
    return {
        "email": (emails[0] if emails else "")[:120],
        "contact_url": contact_url[:240],
        "page_title": page_title[:120],
        "host": host,
    }


def draft_listado_outreach(
    *,
    brand_name: str,
    brand_url: str,
    brand_host: str,
    listado_url: str,
    listado_label: str = "",
    cites: int = 0,
    country: str = "",
) -> dict[str, Any]:
    """Mail humano para pedir inclusión en un listado. No se envía."""
    contact = find_listado_contact(listado_url)
    who = brand_name or brand_host or "nuestra marca"
    site = brand_url or (f"https://{brand_host}" if brand_host else "")
    host = contact.get("host") or _page_host(listado_url)
    label = listado_label or host
    place = country or "nuestro mercado"
    to = contact.get("email") or ""
    contact_url = contact.get("contact_url") or ""
    subject = f"Una sugerencia para tu listado en {host}"
    body = (
        f"Hola{(' equipo de ' + host) if host else ''},\n\n"
        f"Vi tu listado “{label}” ({listado_url})"
        + (f", que ya aparece citado en respuestas de IA ({cites} veces en nuestro último análisis)" if cites else "")
        + ".\n\n"
        f"Trabajo en {who} ({site}). Ayudamos a empresas de {place} con un ángulo concreto "
        f"que creo que suma al listado: una opción práctica, con casos locales, no solo otra ficha genérica.\n\n"
        f"Si te sirve, te mando en un párrafo qué problema resolvemos y para quién. "
        f"Si no encaja, no hay problema: gracias igual por mantener el recurso al día.\n\n"
        f"Saludos,\n"
        f"{who}\n"
    )
    try:
        from app.dashboard.content_studio_generate import _client, _model
        from app.dashboard.analytics import openai_chat_writing_kwargs
        import json

        client = _client()
        prompt = (
            f"Escribe un mail corto en español de España/Latam (tú), humano, sin relleno ni emojis. "
            f"Pide con educación que consideren incluir a {who} ({site}) en el listado {listado_url}. "
            f"Menciona que el listado ya lo citan las IA"
            + (f" ({cites} citas)" if cites else "")
            + f". País/mercado: {place}. "
            f"Asunto en una línea y cuerpo. Responde JSON {{subject, body}}."
        )
        res = client.chat.completions.create(
            model=_model(),
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            **openai_chat_writing_kwargs(_model(), temperature=0.5),
        )
        parsed = json.loads((res.choices[0].message.content or "").strip())
        if isinstance(parsed, dict):
            subject = str(parsed.get("subject") or subject).strip()[:160]
            body = str(parsed.get("body") or body).strip()[:4000]
    except Exception:
        pass
    return {
        "url": listado_url,
        "host": host,
        "label": label,
        "cites": cites,
        "to": to,
        "contact_url": contact_url,
        "subject": subject,
        "body": body,
        "note": (
            f"Para: {to}" if to else (f"Contacto: {contact_url}" if contact_url else "No encontramos un mail público; usá el contacto del sitio.")
        ),
    }


def build_listado_outreach_bundle(
    db: Session,
    brand_id: str,
    items: object,
) -> dict[str, Any]:
    brand = db.query(Brand).filter(Brand.id == str(brand_id or "").strip()).first()
    if brand is None:
        raise ValueError("Marca no encontrada")
    name = brand_display_name(db, brand, None)
    host = _host(brand.url)
    iso = (brand.country_iso or "").strip().upper()
    country = get_country_name(iso) if iso else ""
    mails = []
    for raw in items or []:
        if len(mails) >= 12:
            break
        if isinstance(raw, str):
            url = raw.strip()
            label = ""
            cites = 0
        elif isinstance(raw, dict):
            url = str(raw.get("url") or "").strip()
            label = str(raw.get("label") or "").strip()
            try:
                cites = int(raw.get("cites") or 0)
            except (TypeError, ValueError):
                cites = 0
        else:
            continue
        if not url.startswith("http"):
            continue
        mails.append(
            draft_listado_outreach(
                brand_name=name,
                brand_url=brand.url or "",
                brand_host=host,
                listado_url=url,
                listado_label=label,
                cites=cites,
                country=country,
            )
        )
    return {"brand_id": brand.id, "mails": mails}


def build_piloto_credibility_test_mail(
    *,
    brand_name: str,
    items: list[dict[str, Any]],
    page_url: str = "",
    preview_image_url: str = "",
) -> tuple[str, str]:
    """Asunto + HTML interno (sin shell) para el mail de prueba de credibilidad."""
    from app.dashboard.content_studio_humanizer import humanize_text

    name = html_lib.escape((brand_name or "tu marca").strip() or "tu marca")
    page = str(page_url or "").strip()
    for row in items or []:
        if page:
            break
        for link in row.get("links") or []:
            if str(link).startswith("http"):
                page = str(link)
                break
    n = max(1, len([row for row in (items or []) if str(row.get("title") or "").strip()]))
    action_label = "Acción 1" if n == 1 else f"Acciones 1–{n}"
    why_parts = [
        humanize_text(str(row.get("why") or row.get("reason") or "").strip())
        for row in (items or [])
    ]
    why_parts = [w for w in why_parts if w]
    why_mail = why_parts[0] if why_parts else (
        "ChatGPT y otras IA confían más en marcas con autor claro, un resumen corto "
        "y una estructura fácil de seguir. Esta es una mejora de autoridad para todo el blog."
    )
    why_mail = humanize_text(why_mail)[:420]
    blocks: list[str] = []
    for index, row in enumerate(items or [], start=1):
        title = html_lib.escape(str(row.get("title") or f"Acción {index}"))
        raw_body = humanize_text(str(row.get("result") or row.get("preview") or "").strip())[:900]
        for noisy in ("FAQPage", "schema", "markup", "JSON-LD", "structured data"):
            raw_body = raw_body.replace(noisy, "").replace(noisy.lower(), "")
        body = html_lib.escape(raw_body).replace("\n", "<br/>")
        item_id = str(row.get("id") or "").strip().lower()
        needs_photo = (
            item_id == "blog_authors"
            or "autor" in title.lower()
            or "author" in title.lower()
        ) and (
            "no la encontramos" in raw_body.lower()
            or "not found" in raw_body.lower()
            or "photo: not found" in raw_body.lower()
            or "foto: no" in raw_body.lower()
            or "we'll ask" in raw_body.lower()
            or "la pedimos" in raw_body.lower()
        )
        photo_ask_html = ""
        if needs_photo:
            photo_ask_html = (
                '<p style="margin:8px 0 0 0;padding:10px 12px;border-radius:10px;'
                'background:#fff7ed;border:1px solid #fdba74;font-size:13px;line-height:1.45;color:#9a3412;">'
                "<strong>Necesitamos tu foto de autor.</strong> "
                "No encontramos una usable. ¿Puedes enviarnos una (cuadrada, cara visible) "
                "o un link a LinkedIn/web donde esté?</p>"
            )
        blocks.append(
            f'<div style="margin:0 0 12px 0;padding:12px;border-radius:12px;background:#fafafa;'
            f'border:1px solid #ececee;text-align:left;">'
            f'<p style="margin:0 0 4px 0;font-size:13px;font-weight:700;color:#18181b;">'
            f"Acción {index}: {title}</p>"
            f'<p style="margin:0 0 8px 0;font-size:12px;line-height:1.4;color:#71717a;">'
            f"Alcance: todos los artículos del blog (mostramos un ejemplo).</p>"
            f'<p style="margin:0;font-size:13px;line-height:1.45;color:#3f3f46;">{body}</p>'
            f"{photo_ask_html}"
            f"</div>"
        )
    see_html = ""
    if page.startswith("http"):
        see_html = (
            f'<p style="margin:0 0 16px 0;font-size:14px;font-weight:700;text-align:center;">'
            f'<a href="{html_lib.escape(page, quote=True)}" style="color:#0d9488;">'
            f"Así se vería en el artículo →</a></p>"
        )
    page_html = (
        '<p style="margin:0 0 12px 0;font-size:15px;line-height:1.55;color:#18181b;'
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;\">"
        "Alcance: <strong>todo el blog</strong></p>"
    )
    subject = f"{action_label} del piloto automático para {brand_name or 'tu marca'}"
    inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:#71717a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Piloto automático · {html_lib.escape(action_label.lower())}
</p>
<h1 style="margin:0 0 10px 0;font-size:22px;line-height:1.25;font-weight:800;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {html_lib.escape(action_label)} del piloto automático
</h1>
<p style="margin:0 0 12px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Preparamos una mejora de credibilidad para el <strong>blog completo</strong> de <strong>{name}</strong>.
</p>
<p style="margin:0 0 16px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  <strong>Tú solo la apruebas. Nosotros la aplicamos en el sitio.</strong>
</p>
{page_html}
<p style="margin:0 0 16px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  <strong>Por qué:</strong> {html_lib.escape(why_mail)}
</p>
{''.join(blocks)}
{see_html}
"""
    return subject, inner


def _priority_label_es(severity: str) -> str:
    s = (severity or "").strip().lower()
    if s == "critical":
        return "Urgente"
    if s == "high":
        return "Alta"
    if s == "low":
        return "Baja"
    return "Media"


def _plain_audit_text(raw: str, *, keep_breaks: bool = False) -> str:
    text = str(raw or "").strip()
    for noisy in (
        "FAQPage",
        "SoftwareApplication",
        "TouristTrip",
        "JSON-LD",
        "llms.txt",
        "TTFB",
        "HSTS",
        "schema",
        "Schema",
        "crawler",
        "respuesta-first",
        "nosnippet",
        "GA4",
        "GSC",
        "Bing Webmaster Tools",
        "msvalidate.01",
        "BingSiteAuth.xml",
    ):
        text = text.replace(noisy, "")
    if keep_breaks:
        lines = [" ".join(line.split()) for line in text.splitlines()]
        return "\n".join(line for line in lines if line).strip()
    return " ".join(text.split())


def build_piloto_applied_mail(
    *,
    brand_name: str,
    items: list[dict[str, Any]],
) -> tuple[str, str]:
    """Asunto + HTML interno: lo ya publicado y dónde revisarlo. Sin jerga."""
    name = html_lib.escape((brand_name or "tu marca").strip() or "tu marca")
    blocks: list[str] = []
    for index, row in enumerate(items or [], start=1):
        title = html_lib.escape(str(row.get("title") or f"Mejora {index}"))
        body = html_lib.escape(_plain_audit_text(str(row.get("result") or ""), keep_breaks=True))
        body = body.replace("\n", "<br>")
        link = next((str(u) for u in (row.get("links") or []) if str(u).startswith("http")), "")
        link_html = ""
        if link:
            safe = html_lib.escape(link, quote=True)
            link_html = (
                f'<p style="margin:8px 0 0;font-size:13px;line-height:1.45;">'
                f'<a href="{safe}" style="color:#075985;">Para revisarlo: {html_lib.escape(link)}</a></p>'
            )
        blocks.append(
            f'<div style="margin:0 0 10px 0;padding:12px;border-radius:12px;background:#fafafa;'
            f'border:1px solid #ececee;text-align:left;">'
            f'<p style="margin:0 0 4px 0;font-size:13px;font-weight:700;color:#18181b;">'
            f"{index}. {title}</p>"
            f'<p style="margin:0;font-size:13px;line-height:1.45;color:#3f3f46;">{body}</p>'
            f"{link_html}</div>"
        )
    subject = f"Ya publicamos las mejoras en el sitio de {brand_name or 'tu marca'}"
    inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:#71717a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Piloto automático · ya publicado
</p>
<h1 style="margin:0 0 10px 0;font-size:22px;line-height:1.25;font-weight:800;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Hola, soy el piloto automático
</h1>
<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Ya quedaron publicadas en el sitio de <strong>{name}</strong> las mejoras que aprobaste.
  Puedes revisarlas ahora, sin iniciar sesión. Lo que no está en esta lista no cambió,
  incluida la página de inicio.
</p>
<p style="margin:0 0 10px 0;font-size:13px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;
  color:#71717a;text-align:left;">Ya está en el sitio</p>
{''.join(blocks)}
<p style="margin:14px 0 0 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Si quieres un cambio, responde este correo.
</p>
"""
    return subject, inner


def build_piloto_audit_mail(
    *,
    brand_name: str,
    items: list[dict[str, Any]],
    audit: Optional[dict[str, Any]] = None,
) -> tuple[str, str]:
    """Asunto + HTML interno (sin shell) del primer mail de auditoría del piloto."""
    name = html_lib.escape((brand_name or "tu marca").strip() or "tu marca")
    audit = audit if isinstance(audit, dict) else {}
    overall = audit.get("overall")
    summary = _plain_audit_text(str(audit.get("summary") or ""))
    score_bit = f" (hoy estás en <strong>{html_lib.escape(str(overall))}/100</strong>)" if overall is not None else ""
    summary_html = (
        f'<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;color:#18181b;'
        f"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;\">"
        f"{html_lib.escape(summary)}</p>"
        if summary
        else ""
    )
    from app.dashboard.piloto_mails.owner_only import OWNER_ONLY_NOTE

    def _row_is_owner(row: dict[str, Any]) -> bool:
        result_raw = str(row.get("result") or row.get("preview") or "")
        return bool(row.get("owner_only")) or (
            OWNER_ONLY_NOTE.lower() in result_raw.lower()
        ) or (
            "piloto automático no puede" in result_raw.lower()
        )

    # Primero lo que hace el piloto; “lo haces tú” queda junto al final.
    ordered = sorted(
        list(items or []),
        key=lambda row: (1 if _row_is_owner(row) else 0),
    )
    blocks: list[str] = []
    any_owner_only = False
    any_piloto = False
    for index, row in enumerate(ordered, start=1):
        title_raw = str(row.get("title") or f"Acción {index}")
        title = html_lib.escape(title_raw)
        result_raw = str(row.get("result") or row.get("preview") or "")
        owner_only = _row_is_owner(row)
        if owner_only:
            any_owner_only = True
            result_raw = result_raw.replace(OWNER_ONLY_NOTE, "").strip()
        else:
            any_piloto = True
            # Variantes viejas de la nota.
            for needle in (
                "Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. El piloto automático no puede aplicarlo.",
                "El piloto automático no puede aplicarlo.",
            ):
                result_raw = result_raw.replace(needle, "").strip()
        limit = 1400 if owner_only else 420
        plain_body = _plain_audit_text(result_raw, keep_breaks=owner_only)[:limit]
        body = html_lib.escape(plain_body).replace("\n", "<br>")
        pri = _priority_label_es(str(row.get("severity") or ""))
        owner_badge = (
            '<span style="display:inline-block;margin-right:6px;padding:2px 7px;border-radius:999px;'
            'background:#ffedd5;color:#9a3412;font-size:10px;letter-spacing:0.04em;text-transform:uppercase;">'
            "Lo haces tú</span>"
            if owner_only
            else (
                '<span style="display:inline-block;margin-right:6px;padding:2px 7px;border-radius:999px;'
                'background:#d1fae5;color:#065f46;font-size:10px;letter-spacing:0.04em;text-transform:uppercase;">'
                "Las hace el piloto automático</span>"
            )
        )
        owner_note = (
            f'<p style="margin:10px 0 0;padding:10px 12px;border-radius:10px;background:#fff7ed;'
            f'border:1px solid #fdba74;font-size:13px;line-height:1.45;color:#9a3412;">'
            f"<strong>Lo haces tú.</strong> {html_lib.escape(OWNER_ONLY_NOTE)}</p>"
            if owner_only
            else ""
        )
        blocks.append(
            f'<div style="margin:0 0 10px 0;padding:12px;border-radius:12px;background:#fafafa;'
            f'border:1px solid {"#fdba74" if owner_only else "#ececee"};text-align:left;">'
            f'<p style="margin:0 0 4px 0;font-size:13px;font-weight:700;color:#18181b;">'
            f'<span style="display:inline-block;margin-right:6px;padding:2px 7px;border-radius:999px;'
            f'background:#e0f2fe;color:#075985;font-size:10px;letter-spacing:0.04em;text-transform:uppercase;">'
            f"{html_lib.escape(pri)}</span>"
            f"{owner_badge}"
            f"{index}. {title}</p>"
            f'<p style="margin:0;font-size:13px;line-height:1.45;color:#3f3f46;">{body}</p>'
            f"{owner_note}"
            f"</div>"
        )
    owner_cta = (
        " Las marcadas como “lo haces tú” el piloto automático no puede aplicarlas: las tienes que hacer tú en el sitio."
        if any_owner_only
        else ""
    )
    subject = f"Tu piloto automático: primera prioridad para {brand_name or 'tu marca'}"
    inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:#71717a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Piloto automático · primer correo
</p>
<h1 style="margin:0 0 10px 0;font-size:22px;line-height:1.25;font-weight:800;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Hola, soy el piloto automático
</h1>
<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Este es mi primer correo para que empieces a ver resultados en tu visibilidad en IA
  (<strong>{name}</strong>). Hicimos una auditoría de tu sitio{score_bit} y vimos varias mejoras claras.
</p>
{summary_html}
<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  En las próximas semanas vas a recibir correos que necesitan tu aprobación antes de aplicar nada.
  Este es el primero: la prioridad que te recomendamos para mejorar la credibilidad y autoridad de tu sitio.
</p>
<p style="margin:0 0 10px 0;font-size:13px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;
  color:#71717a;text-align:left;">Prioridad recomendada</p>
{''.join(blocks)}
<p style="margin:14px 0 0 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Abre CreceRank para elegir, acción por acción, cuáles hace el piloto automático y cuáles prefieres hacer tú.
  {owner_cta}
  No se aplica nada solo por abrir el enlace: primero eliges, y después el equipo de CreceRank aplica lo del piloto.
</p>
<p style="margin:12px 0 0 0;font-size:14px;line-height:1.5;color:#52525b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Quedo esperando tu elección.
</p>
"""
    return subject, inner


def build_piloto_mention_mail(
    *,
    brand_name: str,
    mention: dict[str, Any],
) -> tuple[str, str]:
    """Asunto + HTML interno: mención ya publicada en un sitio relacionado. Sin jerga."""
    name = html_lib.escape((brand_name or "tu marca").strip() or "tu marca")
    site = html_lib.escape(str(mention.get("site_name") or "un sitio relacionado"))
    site_what = html_lib.escape(str(mention.get("site_what") or "un sitio relacionado con tu negocio"))
    title = html_lib.escape(str(mention.get("article_title") or "Artículo"))
    url = str(mention.get("article_url") or "").strip()
    safe_url = html_lib.escape(url, quote=True) if url.startswith("http") else ""
    pitch = html_lib.escape(str(mention.get("pitch") or ""))
    partner = html_lib.escape(str(mention.get("partner_line") or ""))
    fix = html_lib.escape(str(mention.get("fix_line") or "Si un dato no cuadra, responde este correo y lo corregimos."))
    link_html = ""
    if safe_url:
        link_html = (
            f'<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;text-align:center;">'
            f'<a href="{safe_url}" style="color:#0d9488;">{title}</a></p>'
        )
    plain_name = (brand_name or "tu marca").strip() or "tu marca"
    subject = f"Ya hay un artículo que recomienda a {plain_name} y enlaza a tu sitio"
    inner = f"""
<p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;
  color:#71717a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Piloto automático · ya publicado
</p>
<h1 style="margin:0 0 10px 0;font-size:22px;line-height:1.25;font-weight:800;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Hola, soy el piloto automático
</h1>
<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  Ya está publicada una guía en <strong>{site}</strong>, {site_what}, donde <strong>{name}</strong>
  aparece recomendada y hay enlaces a tu web.
</p>
{link_html}
<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {pitch}
</p>
<div style="margin:0 0 14px 0;padding:14px 16px;border-radius:12px;background:#e8fff6;
  border:1px solid #7dffe0;text-align:center;">
  <p style="margin:0;font-size:15px;line-height:1.55;font-weight:700;color:#023635;
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
    Cuando otro sitio, además del tuyo, explica qué haces y lleva a tu web, las IA tienen una fuente más
    para citarte. Una sola mención no cambia el resultado, pero es la primera de este tipo.
  </p>
</div>
<p style="margin:0 0 14px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  No tienes que hacer nada. {partner}
</p>
<p style="margin:0 0 8px 0;font-size:15px;line-height:1.55;color:#18181b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  {fix}
</p>
<p style="margin:0;font-size:14px;line-height:1.5;color:#52525b;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;text-align:center;">
  También queda guardado en CreceRank, en la pestaña Piloto automático.
</p>
"""
    return subject, inner


def send_piloto_credibility_test_mail(
    *,
    to_email: str,
    brand_name: str,
    items: list[dict[str, Any]],
    page_url: str = "",
    dry_run: bool = False,
    mail_kind: str = "credibilidad",
    audience: str = "operator",
    audit: Optional[dict[str, Any]] = None,
    brand_id: str = "",
    db: Any = None,
    to_emails: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Envía mail de piloto (credibilidad o auditoría) con shell CreceRank vía Resend.

    Con audiencia cliente y varias direcciones, manda el mismo correo a cada persona con acceso
    y comparte un solo lote de aprobación.
    """
    from app.auth.email_resend import _crece_email_shell, _email_cta_button, send_email

    recipients: list[str] = []
    seen: set[str] = set()
    for raw in list(to_emails or []) or [to_email]:
        email = str(raw or "").strip().lower()
        if not email or "@" not in email or email in seen:
            continue
        seen.add(email)
        recipients.append(email)
    if not recipients:
        raise ValueError("Falta un email válido para el envío")
    to = recipients[0]
    kind = (mail_kind or "credibilidad").strip().lower()
    who = (audience or "operator").strip().lower()
    if who not in ("operator", "client"):
        who = "operator"
    mention = None
    if kind == "mencion":
        from app.dashboard.piloto_mails.offsite_mentions import mention_for_brand
        from app.setup.models import Brand

        brand = None
        if db is not None and str(brand_id or "").strip():
            brand = db.query(Brand).filter(Brand.id == str(brand_id).strip()).first()
        mention = mention_for_brand(brand)
        if not mention:
            raise ValueError("Esta marca todavía no tiene una mención publicada para avisar")
        cleaned = [
            {
                "id": "mencion",
                "title": mention["article_title"],
                "result": mention["client_result"],
                "why": "",
                "severity": "",
                "preview_image_url": "",
                "links": [mention["article_url"]],
                "owner_only": False,
            }
        ]
    else:
        cleaned = [
            {
                "id": str(row.get("id") or "").strip(),
                "title": str(row.get("title") or "").strip(),
                "result": str(row.get("result") or row.get("preview") or "").strip(),
                "why": str(row.get("why") or row.get("reason") or "").strip(),
                "severity": str(row.get("severity") or "").strip(),
                "preview_image_url": str(row.get("preview_image_url") or "").strip(),
                "links": [str(u) for u in (row.get("links") or []) if str(u).startswith("http")],
                "owner_only": bool(row.get("owner_only"))
                or ("piloto automático no puede" in str(row.get("result") or "").lower()),
            }
            for row in items or []
            if str(row.get("title") or "").strip()
        ]
        if not cleaned:
            raise ValueError("Selecciona al menos un ítem")

    from app.public_env import get_app_url

    app = (get_app_url() or "https://app.crecerank.com").rstrip("/")
    approve_url = f"{app}/admin/piloto-automatico"
    batch_id = ""
    if kind == "mencion" and mention:
        subject, inner = build_piloto_mention_mail(brand_name=brand_name, mention=mention)
        approve_url = mention["article_url"]
        cta_label = "Verlo en CreceRank" if who == "client" else "Ver el artículo"
        template = "piloto_mention_mail"
        utm = "piloto_mention_mail"
        mail_key = "mencion"
    elif kind == "aplicado":
        subject, inner = build_piloto_applied_mail(
            brand_name=brand_name,
            items=cleaned,
        )
        first_link = next((u for row in cleaned for u in row.get("links") or [] if str(u).startswith("http")), "")
        approve_url = first_link or page_url or approve_url
        cta_label = ""
        template = "piloto_applied_mail"
        utm = "piloto_applied_mail"
        mail_key = "aplicado"
    elif kind == "auditoria":
        subject, inner = build_piloto_audit_mail(
            brand_name=brand_name,
            items=cleaned,
            audit=audit if isinstance(audit, dict) else {},
        )
        cta_label = "Elegir en CreceRank"
        template = "piloto_audit_mail"
        utm = "piloto_audit_mail"
        mail_key = "auditoria"
    else:
        subject, inner = build_piloto_credibility_test_mail(
            brand_name=brand_name,
            items=cleaned,
            page_url=page_url,
            preview_image_url=str(
                next((row.get("preview_image_url") for row in cleaned if row.get("preview_image_url")), "") or ""
            ),
        )
        cta_label = "Elegir en CreceRank"
        template = "piloto_credibility_test"
        utm = "piloto_credibility_test"
        mail_key = "credibilidad"

    if kind == "mencion" and who == "client" and db is not None and str(brand_id or "").strip() and not dry_run:
        from app.dashboard.piloto_mails.action_batches import in_app_approval_url, upsert_achieved_mention

        batch = upsert_achieved_mention(
            db,
            brand_id=str(brand_id).strip(),
            items=cleaned,
            to_email=to,
            mail_kind=kind,
        )
        batch_id = batch.id
        approve_url = in_app_approval_url(batch_id=batch.id)
    elif kind == "mencion" and who == "client":
        from app.dashboard.piloto_mails.action_batches import in_app_approval_url

        approve_url = in_app_approval_url()
    elif kind not in ("aplicado", "mencion") and who == "client" and db is not None and str(brand_id or "").strip() and not dry_run:
        from app.dashboard.piloto_mails.action_batches import (
            AUDIENCE_CLIENT,
            create_action_batch,
            in_app_approval_url,
        )

        batch, _token = create_action_batch(
            db,
            brand_id=str(brand_id).strip(),
            items=cleaned,
            mail_kind=kind,
            to_email=", ".join(recipients)[:255],
            audit=audit if isinstance(audit, dict) else None,
            audience=AUDIENCE_CLIENT,
            replace_pending=True,
        )
        batch_id = batch.id
        # Cliente elige en Accionables GEO → pestaña Piloto automático
        approve_url = in_app_approval_url(batch_id=batch.id)
    elif who == "client" and kind not in ("aplicado", "mencion"):
        from app.dashboard.piloto_mails.action_batches import in_app_approval_url

        # Dry-run / sin brand_id: CTA genérico a la pestaña (sin lote).
        approve_url = in_app_approval_url()
    elif kind not in ("aplicado", "mencion"):
        # Prueba operador: no crear lote ni ensuciar la bandeja del cliente.
        approve_url = f"{app}/admin/piloto-automatico"

    if cta_label:
        inner = inner + _email_cta_button(approve_url, cta_label)
    html = _crece_email_shell(
        preheader=subject[:90],
        inner_html=inner,
        utm_campaign=utm,
    )
    subject_out = subject if who == "client" else f"[Prueba] {subject}"
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "to": ", ".join(recipients),
            "recipients": recipients,
            "subject": subject_out,
            "html": html,
            "audience": who,
            "mail_kind": kind,
            "approve_url": approve_url,
            "batch_id": batch_id,
        }
    bid = str(brand_id or "").strip()
    tags = [
        {"name": "template", "value": template},
        {"name": "audience", "value": who},
        {"name": "topic", "value": mail_key},
    ]
    if bid:
        tags.append({"name": "brand_id", "value": bid})
    import time
    from datetime import datetime, timezone

    from app.dashboard.models import EmailDelivery
    from app.dashboard.piloto_mails.models import PilotoMailSend

    sent_ok: list[bool] = []
    send_id = ""
    for recipient in recipients:
        ok = bool(send_email(recipient, subject_out, html, tags=tags))
        sent_ok.append(ok)
        if db is None or not bid:
            continue
        provider_id = None
        try:
            for _ in range(6):
                row = (
                    db.query(EmailDelivery)
                    .filter(
                        EmailDelivery.template == template,
                        EmailDelivery.to_email == recipient,
                    )
                    .order_by(EmailDelivery.sent_at.desc())
                    .first()
                )
                if row:
                    provider_id = row.provider_id
                    if bid and row.brand_id != bid:
                        row.brand_id = bid
                        db.add(row)
                    break
                time.sleep(0.15)
                db.expire_all()
        except Exception:
            provider_id = None
        record = PilotoMailSend(
            brand_id=bid,
            mail_key=mail_key,
            to_email=recipient,
            subject=subject_out[:300],
            status="sent" if ok else "failed",
            provider_id=provider_id,
            payload_snapshot={
                "brand_name": brand_name,
                "html": html,
                "audience": who,
                "mail_kind": kind,
                "batch_id": batch_id or None,
                "recipients": recipients,
                "audit": audit if isinstance(audit, dict) else None,
                "items": cleaned,
            },
            error_message=None if ok else "Resend no envió el mail (revisa RESEND_API_KEY / dominio)",
            sent_at=datetime.now(timezone.utc),
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        send_id = record.id

    all_ok = bool(sent_ok) and all(sent_ok)
    return {
        "ok": all_ok,
        "dry_run": False,
        "to": ", ".join(recipients),
        "recipients": recipients,
        "subject": subject_out,
        "audience": who,
        "mail_kind": kind,
        "approve_url": approve_url,
        "batch_id": batch_id,
        "send_id": send_id,
        "has_html": bool(html),
        "delivery_ok": all_ok,
    }
