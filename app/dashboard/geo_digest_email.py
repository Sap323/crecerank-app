"""
Render de los mails del “Digest GEO”: un mail por tema (técnico / dónde comentar / contenido / directorios),
más una versión combinada. Cada builder devuelve asunto, HTML (shell CreceRank) y texto plano.

Reglas:
- Técnico / medición / credibilidad: primero lo que hay que arreglar (fail, warn, unknown); después todo lo que CreceRank revisó y está bien.
- UGC / content gaps / directorios / competidores: solo pendientes. Si un tema no tiene nada accionable, no se envía.
- Todos los links a la app llevan UTM (campaign geo_digest, content = tema) para medir clics por tema.
"""
from __future__ import annotations

import os
from html import escape
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlparse

from app.auth.email_resend import _crece_email_shell, _email_cta_button, append_email_utm
from app.public_env import get_app_url

UTM_CAMPAIGN = "geo_digest"
MAX_UGC = 3
MAX_CONTENT = 3
MAX_DIRECTORIES = 3

TOPIC_TECHNICAL = "technical"
TOPIC_MEASUREMENT = "measurement"
TOPIC_CREDIBILITY = "credibility"
TOPIC_UGC = "ugc"
TOPIC_CONTENT = "content"
TOPIC_DIRECTORIES = "directories"
TOPIC_COMPETITORS = "competitors"
TOPIC_ALL = "all"
# Orden de envío: trial primero, extra de pago después. Los análisis automáticos van viernes, sábado y domingo de noche.
TOPICS: Tuple[str, ...] = (
    TOPIC_COMPETITORS,
    TOPIC_TECHNICAL,
    TOPIC_MEASUREMENT,
    TOPIC_CREDIBILITY,
    TOPIC_CONTENT,
    TOPIC_UGC,
    TOPIC_DIRECTORIES,
)
TRIAL_TOPICS: Tuple[str, ...] = (TOPIC_COMPETITORS, TOPIC_TECHNICAL, TOPIC_MEASUREMENT, TOPIC_CREDIBILITY)
PAID_ONLY_TOPICS: Tuple[str, ...] = (TOPIC_CONTENT, TOPIC_UGC, TOPIC_DIRECTORIES)
# datetime.weekday: 0=lun … 6=dom. Análisis automático = vie/sáb/dom de noche → digest solo mié/jue/vie.
# Preferir mié y vie (un día de hueco). Jueves solo si mié chocó con MailerLite.
DIGEST_SEND_WEEKDAYS: Tuple[int, ...] = (2, 3, 4)
DIGEST_SEND_WEEKDAYS_PREFERRED: Tuple[int, ...] = (2, 4)
# Días desde el alta (MailerLite: bienvenida, datos, nurture). El cron no manda digest ese día.
MAILERLITE_SKIP_DAYS: Tuple[int, ...] = (0, 2, 7)
MAX_COMPETITORS = 2
# Checks técnicos que van al mail de medición (“lo que no se mide, no se puede mejorar”), no al de rastreo.
MEASUREMENT_CHECKS = frozenset({"ga4", "ga4_connected", "gsc", "bing_webmaster"})
# Checks que van al mail de credibilidad (sitio + blog).
CREDIBILITY_CHECKS = frozenset({"about_page", "privacy_page", "blog_presence", "blog_authors", "blog_toc", "blog_tldr", "blog_faq", "blog_headings", "blog_urls", "blog_speed"})

# Video de YouTube al pie: GEO_DIGEST_VIDEO_URL_TECHNICAL / _UGC / _CONTENT / _DIRECTORIES
# (o GEO_DIGEST_VIDEO_URL para todos). Apagado hasta que haya videos; _render_video queda listo.
DIGEST_VIDEO_ENABLED = False


def video_url_for(topic: str) -> str:
    return (os.getenv(f"GEO_DIGEST_VIDEO_URL_{topic.upper()}") or os.getenv("GEO_DIGEST_VIDEO_URL") or "").strip()


def youtube_id(url: str) -> str:
    try:
        u = urlparse(url)
    except Exception:
        return ""
    host = (u.netloc or "").lower()
    if "youtu.be" in host:
        return (u.path or "").strip("/").split("/")[0]
    if "youtube.com" in host:
        segs = (u.path or "").split("/")
        if len(segs) > 2 and segs[1] in ("embed", "shorts"):
            return segs[2]
        return (parse_qs(u.query).get("v") or [""])[0]
    return ""


_INK = "#111827"
_GREEN_BG = "#ecfdf5"
_GREEN_BORDER = "#a7f3d0"
_MUTED = "#6b7280"
_OK = "#059669"
_BAD = "#dc2626"
_WARN = "#d97706"
_ROW_BG = "#f9fafb"
_FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"

_TECH_ACTION_ES = {
    "sitemap_xml": "Publica /sitemap.xml y decláralo en robots.txt.",
    "robots_txt": "Crea /robots.txt con reglas User-agent y la línea Sitemap.",
    "ai_crawlers_access": "Quita el Disallow: / para los bots de IA bloqueados.",
    "h1_tag": "Deja un único título principal con la marca y qué haces.",
    "ga4": "Instala la medición de visitas en todas las páginas y conéctala a CreceRank.",
    "ga4_connected": "Conecta la medición de visitas a CreceRank desde el panel para ver cuánto tráfico te mandan las IAs.",
    "gsc": "Registra el sitio en el buscador de Google y confirma que eres el dueño.",
    "bing_webmaster": "Registra el sitio en el buscador de Microsoft (a veces se puede importar desde Google).",
    "snippet_directives": "Quita nosnippet / max-snippet:0 de la meta robots y del header X-Robots-Tag.",
    "indexability": "Quita el noindex, el Disallow: / y corrige el canonical para que Google y Bing indexen el sitio.",
    "http_errors": "Corrige o redirige las páginas con error y quítalas del sitemap.",
    "ssr_content": "Renderiza el contenido clave desde el servidor (SSR/prerender) para que esté en el HTML crudo.",
    "structured_data": "Añade JSON-LD (Organization, WebSite, Product/Service, FAQPage, Article) en las páginas clave.",
    "internal_linking": "Enlaza desde la home a cada tema principal y entre páginas del mismo tema.",
    "about_page": "Publica una página “Sobre nosotros” con quiénes son, trayectoria y datos de contacto, y enlázala desde el menú o el pie.",
    "privacy_page": "Publica una política de privacidad y enlázala desde el pie de todas las páginas.",
    "blog_presence": "Publica un blog con guías o casos y enlázalo desde el menú o el pie.",
    "blog_authors": "Completa la ficha del autor en cada artículo: nombre, foto, bio corta y link público.",
    "blog_toc": "Añade al inicio un índice con anclas a cada H2.",
    "blog_tldr": "Empieza cada artículo con un resumen de 2–3 frases (TL;DR o “En resumen”).",
    "blog_faq": "Cierra cada artículo con 3–5 preguntas frecuentes y su schema FAQPage.",
    "blog_headings": "Deja un solo H1, organiza en H2 y usa H3 solo dentro de un H2, sin saltos ni headings vacíos.",
    "blog_urls": "Usa URLs cortas en minúsculas con guiones, sin parámetros ni caracteres raros.",
    "blog_speed": "Activa caché, compresión y CDN para que el HTML responda en menos de 1,5 s.",
}
_TECH_ACTION_EN = {
    "sitemap_xml": "Publish /sitemap.xml and declare it in robots.txt.",
    "robots_txt": "Create /robots.txt with User-agent rules and a Sitemap line.",
    "ai_crawlers_access": "Remove the Disallow: / for the blocked AI bots.",
    "h1_tag": "Keep a single main title with brand + what you do.",
    "ga4": "Install visit tracking on every page and connect it to CreceRank.",
    "ga4_connected": "Connect visit tracking to CreceRank from the Dashboard to see how much traffic AI assistants send you.",
    "gsc": "Register the site in Google’s search tools and confirm you own it.",
    "bing_webmaster": "Register the site in Microsoft’s search tools (you can often import from Google).",
    "snippet_directives": "Remove nosnippet / max-snippet:0 from the robots meta tag and the X-Robots-Tag header.",
    "indexability": "Remove noindex and Disallow: /, and fix the canonical so Google and Bing can index the site.",
    "http_errors": "Fix or redirect the failing pages and remove them from the sitemap.",
    "ssr_content": "Render key content server-side (SSR/prerender) so it is present in the raw HTML.",
    "structured_data": "Add JSON-LD (Organization, WebSite, Product/Service, FAQPage, Article) on key pages.",
    "internal_linking": "Link from the homepage to every main topic and between pages on the same topic.",
    "about_page": "Publish an “About us” page with who you are, track record and contact details, linked from the menu or footer.",
    "privacy_page": "Publish a privacy policy and link it from the footer on every page.",
    "blog_presence": "Publish a blog with guides or case studies and link it from the menu or footer.",
    "blog_authors": "Complete the author card on every article: name, photo, short bio and public link.",
    "blog_toc": "Add a table of contents at the top with anchors to each H2.",
    "blog_tldr": "Open every article with a 2–3 sentence summary (TL;DR or “In short”).",
    "blog_faq": "Close every article with 3–5 FAQs and FAQPage schema.",
    "blog_headings": "Keep a single H1, structure with H2s and use H3 only inside an H2, no level jumps or empty headings.",
    "blog_urls": "Use short lowercase URLs with hyphens, no parameters or odd characters.",
    "blog_speed": "Enable caching, compression and a CDN so the HTML responds in under 1.5 s.",
}
_TECH_TITLE_EN = {
    "sitemap_xml": "Sitemap (XML)",
    "robots_txt": "robots.txt",
    "ai_crawlers_access": "AI bots allowed",
    "h1_tag": "Clear main title on the homepage",
    "ga4": "Measure site visits",
    "ga4_connected": "Connect site visits to CreceRank",
    "gsc": "Register the site with Google search",
    "bing_webmaster": "Register the site with Microsoft search",
    "snippet_directives": "Snippets allowed (nosnippet)",
    "indexability": "Indexable by Google and Bing",
    "http_errors": "Pages without 4xx/5xx errors",
    "ssr_content": "Content visible in raw HTML",
    "structured_data": "Clear machine-readable cards",
    "internal_linking": "Internal linking",
    "about_page": "“About us” page",
    "privacy_page": "Privacy policy",
    "blog_presence": "Blog with articles",
    "blog_authors": "Visible author on articles",
    "blog_toc": "Article table of contents",
    "blog_tldr": "Summary at the top",
    "blog_faq": "Frequently asked questions",
    "blog_headings": "Well-ordered headings",
    "blog_urls": "Clean web addresses",
    "blog_speed": "Load speed",
}
# Qué es y para qué sirve cada check (una frase, va debajo del título en el mail).
_TECH_WHAT_EN = {
    "sitemap_xml": "A list of all your pages; it is how bots discover what to read and cite.",
    "robots_txt": "The file that tells each bot what it may crawl; without it, or with mistakes, they may skip your site.",
    "ai_crawlers_access": "GPTBot, PerplexityBot, Google-Extended, Bingbot, CCBot… if robots.txt blocks them, that AI cannot read or cite you.",
    "snippet_directives": "nosnippet / max-snippet:0 forbid showing fragments of your page: AI cannot quote you.",
    "indexability": "Most AI tools still start from Google's and Bing's index; if you are not indexed, you do not exist for them.",
    "http_errors": "Pages returning 4xx/5xx cannot be read by AI bots and waste crawl budget.",
    "ssr_content": "Many AI bots do not run JavaScript: what is not in the raw HTML is invisible to them.",
    "structured_data": "Schema.org JSON-LD tells machines what each thing is (company, product, FAQ, article) so they can cite it correctly.",
    "internal_linking": "Links between your pages on the same topic help bots find and understand all your content.",
    "h1_tag": "The main title of the page: it tells people and AI in one line who you are and what you do.",
    "ga4": "Visit tracking shows how many people arrive; without it you cannot know whether AI sends you traffic.",
    "ga4_connected": "Connecting visit tracking to CreceRank lets us show visits that come from ChatGPT, Perplexity and Gemini.",
    "gsc": "Google’s owner tools: shows how Google reads you and which searches you appear for.",
    "bing_webmaster": "Microsoft’s owner tools: ChatGPT leans on that search index to find sites on the web.",
    "about_page": "Tells AI who is behind the site; without it, it is an anonymous source.",
    "privacy_page": "A basic trust signal: legitimate sites state how they handle data.",
    "blog_presence": "A public blog with guides and cases is one of the strongest signals AI systems cite.",
    "blog_authors": "AI weighs who writes: a named author with a bio counts as expertise.",
    "blog_toc": "A table of contents makes the structure clear and lets bots jump to the section they need.",
    "blog_tldr": "An opening summary is the fragment AI most often quotes.",
    "blog_faq": "Direct questions and answers match how people ask AI; FAQPage schema makes them easier to cite.",
    "blog_headings": "A clear hierarchy (one H1, H2 sections, H3 sub-points) tells bots what each part is about.",
    "blog_urls": "Short, readable URLs are easier to cite and share.",
    "blog_speed": "Slow pages get crawled less and abandoned by bots.",
}
_TECH_WHAT_ES = {
    "sitemap_xml": "La lista de todas tus páginas; es como los bots descubren qué leer y citar.",
    "robots_txt": "El archivo que le dice a cada bot qué puede rastrear; sin él, o con errores, pueden saltarse tu sitio.",
    "ai_crawlers_access": "GPTBot, PerplexityBot, Google-Extended, Bingbot, CCBot… si robots.txt los bloquea, esa IA no puede leerte ni citarte.",
    "snippet_directives": "nosnippet / max-snippet:0 prohíben mostrar fragmentos de tu página: la IA no puede citarte.",
    "indexability": "La mayoría de las IAs parten del índice de Google y Bing; si no estás indexado, para ellas no existes.",
    "http_errors": "Las páginas que devuelven 4xx/5xx no pueden ser leídas por los bots de IA y gastan rastreo en vano.",
    "ssr_content": "Muchos bots de IA no ejecutan JavaScript: lo que no está en el HTML crudo es invisible para ellos.",
    "structured_data": "El JSON-LD de schema.org le dice a las máquinas qué es cada cosa (empresa, producto, FAQ, artículo) para citarlo bien.",
    "internal_linking": "Los enlaces entre tus páginas de un mismo tema ayudan a los bots a encontrar y entender todo tu contenido.",
    "h1_tag": "El título principal de la página: le dice a personas e IAs en una línea quién eres y qué haces.",
    "ga4": "La medición de visitas muestra cuánta gente llega; sin ella no puedes saber si la IA te manda tráfico.",
    "ga4_connected": "Conectar la medición de visitas a CreceRank nos permite mostrar las visitas que llegan desde ChatGPT, Perplexity y Gemini.",
    "gsc": "La herramienta de Google para dueños de sitios: muestra cómo te lee Google y por qué búsquedas apareces.",
    "bing_webmaster": "La herramienta de Microsoft para dueños de sitios: ChatGPT se apoya en ese buscador para encontrar webs.",
    "about_page": "Le dice a la IA quién está detrás del sitio; sin ella, eres una fuente anónima.",
    "privacy_page": "Una señal básica de confianza: los sitios legítimos explican qué hacen con los datos.",
    "blog_presence": "Un blog público con guías y casos es una de las señales que más citan las IA.",
    "blog_authors": "La IA pondera quién escribe: un autor con nombre y bio cuenta como experiencia.",
    "blog_toc": "Un índice deja clara la estructura y permite a los bots saltar a la sección que necesitan.",
    "blog_tldr": "Un resumen al inicio es el fragmento que la IA más suele citar.",
    "blog_faq": "Preguntas y respuestas directas coinciden con cómo la gente le pregunta a la IA; el schema FAQPage las hace más citables.",
    "blog_headings": "Una jerarquía clara (un H1, secciones H2, subpuntos H3) le dice a los bots de qué va cada parte.",
    "blog_urls": "URLs cortas y legibles se citan y comparten mejor.",
    "blog_speed": "Las páginas lentas se rastrean menos y los bots las abandonan.",
}
_TECH_TITLE_ES = {
    "sitemap_xml": "Sitemap (XML)",
    "robots_txt": "robots.txt",
    "ai_crawlers_access": "Bots de IA permitidos",
    "h1_tag": "Un solo título principal claro en la home",
    "ga4": "Medir las visitas del sitio",
    "ga4_connected": "Conectar las visitas del sitio a CreceRank",
    "gsc": "Registrar el sitio en el buscador de Google",
    "bing_webmaster": "Registrar el sitio en el buscador de Microsoft",
    "snippet_directives": "Citas permitidas (nosnippet)",
    "indexability": "Indexable en Google y Bing",
    "http_errors": "Páginas sin errores 4xx/5xx",
    "ssr_content": "Contenido visible en el HTML",
    "structured_data": "Fichas claras para las máquinas",
    "internal_linking": "Enlaces internos",
    "about_page": "Página “Sobre nosotros”",
    "privacy_page": "Política de privacidad",
    "blog_presence": "Blog con artículos",
    "blog_authors": "Autor visible en los artículos",
    "blog_toc": "Índice del artículo",
    "blog_tldr": "Resumen al inicio",
    "blog_faq": "Preguntas frecuentes",
    "blog_headings": "Títulos bien ordenados",
    "blog_urls": "Direcciones web limpias",
    "blog_speed": "Velocidad de carga",
}
_UNCONFIRMABLE = {"gsc", "bing_webmaster"}
_PROVIDER_LABEL = {"dataforseo": "DataForSEO", "ahrefs": "Ahrefs"}
_CHANNEL_LABEL = {"youtube": "YouTube", "reddit": "Reddit", "linkedin": "LinkedIn", "instagram": "Instagram"}
# Marcas HTML (no PNG): los clientes de mail piden las imágenes a app.crecerank.com (static site) y
# /email/ugc/*.png todavía no está publicado → Gmail muestra el icono roto y recorta el alt (“Red”).
_CHANNEL_BADGE = {
    "reddit": ("#FF4500", "R"),
    "youtube": ("#FF0000", "▶"),
    "linkedin": ("#0A66C2", "in"),
    "instagram": ("#E1306C", "ig"),
}


def _channel_badge_html(ch_key: str, label: str) -> str:
    bg, mark = _CHANNEL_BADGE.get(ch_key, ("#6b7280", (label[:1] or "?").upper()))
    size = 11 if len(mark) > 1 else 14
    return (
        '<table role="presentation" width="28" height="28" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse;"><tr>'
        f'<td width="28" height="28" bgcolor="{bg}" align="center" valign="middle" '
        f'style="width:28px;height:28px;background:{bg};border-radius:6px;color:#ffffff;'
        f'font-size:{size}px;font-weight:800;font-family:Arial,Helvetica,sans-serif;line-height:28px;">'
        f"{escape(mark)}</td></tr></table>"
    )


# ---------------------------------------------------------------------------
# Asuntos
# ---------------------------------------------------------------------------


def digest_subject(*, english: bool, brand_name: str, pending: int, fixed: int = 0) -> str:
    """Asunto del mail combinado."""
    name = (brand_name or "").strip()
    if english:
        if pending <= 0:
            return f"{name}: everything in place this week — keep it up"[:200]
        base = f"{pending} thing{'s' if pending != 1 else ''} to get {name} cited more by AI"
        if fixed:
            base += f" (+{fixed} fixed)"
        return base[:200]
    if pending <= 0:
        return f"{name}: esta semana está todo en orden"[:200]
    base = f"{pending} cosa{'s' if pending != 1 else ''} para que la IA cite más a {name}"
    if fixed:
        base += f" (+{fixed} resuelta{'s' if fixed != 1 else ''})"
    return base[:200]


def _clip_subject_bit(text: str, max_len: int = 48) -> str:
    t = " ".join((text or "").split())
    if len(t) <= max_len:
        return t
    return t[: max_len - 1].rstrip() + "…"


def _join_names(names: Sequence[str], *, english: bool) -> str:
    names = [str(n).strip() for n in names if str(n).strip()]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    conj = " and " if english else " y "
    return conj.join(names[:2])


def topic_subject(
    topic: str,
    *,
    english: bool,
    brand_name: str,
    pending: int,
    fixed: int = 0,
    brand_leads: bool = False,
    competitor_names: Optional[Sequence[str]] = None,
    content_keyword: str = "",
) -> str:
    name = (brand_name or "").strip()
    n = int(pending)
    rivals = [str(x).strip() for x in (competitor_names or []) if str(x).strip()]
    joined = _join_names(rivals, english=english)
    first = rivals[0] if rivals else ""
    kw = _clip_subject_bit(content_keyword)

    if english:
        if topic == TOPIC_TECHNICAL:
            s = (
                f"{name}: technical basics in place"
                if n <= 0
                else ("There's 1 thing on your site that AI can't see" if n == 1 else f"{n} things on your site that AI can't see")
            )
        elif topic == TOPIC_MEASUREMENT:
            s = (
                f"{name}: measurement is in place"
                if n <= 0
                else (f"1 account still missing to know if {name} is growing in AI" if n == 1 else f"{n} accounts still missing to know if {name} is growing in AI")
            )
        elif topic == TOPIC_CREDIBILITY:
            s = (
                f"{name}: credibility in place"
                if n <= 0
                else (f"ChatGPT is missing 1 signal to trust {name}" if n == 1 else f"ChatGPT is missing {n} signals to trust {name}")
            )
        elif topic == TOPIC_UGC:
            s = (
                f"{name}: nowhere new to comment this week"
                if n <= 0
                else (f"1 thread where {name} should comment today" if n == 1 else f"{n} threads where {name} should comment today")
            )
        elif topic == TOPIC_CONTENT:
            if n <= 0:
                s = f"{name}: your key content is covered"
            elif kw:
                s = f"ChatGPT has no page of yours on “{kw}”"
            else:
                s = "ChatGPT has no page of yours to cite"
        elif topic == TOPIC_DIRECTORIES:
            s = (
                f"{name}: listed in the directories AI cites"
                if n <= 0
                else (f"1 site ChatGPT cites that {name} isn't on" if n == 1 else f"{n} sites ChatGPT cites that {name} isn't on")
            )
        elif topic == TOPIC_COMPETITORS:
            if n <= 0:
                s = f"{name}: no competitor outranks you in AI this week"
            elif brand_leads:
                who = first or "a competitor"
                s = f"You're #1, but {who} still beats you on this prompt"
            elif joined:
                verb = "shows up" if len(rivals) == 1 else "show up"
                s = f"{joined} {verb} more than {name} in ChatGPT"
            else:
                s = f"A competitor shows up more than {name} in ChatGPT"
        else:
            raise ValueError(f"Tema desconocido: {topic}")
        if fixed and topic in (TOPIC_TECHNICAL, TOPIC_MEASUREMENT, TOPIC_CREDIBILITY):
            s += f" (+{fixed} fixed)"
        return s[:200]

    if topic == TOPIC_TECHNICAL:
        s = (
            f"{name}: base técnica en orden"
            if n <= 0
            else ("Hay 1 cosa en tu sitio que la IA no ve" if n == 1 else f"Hay {n} cosas en tu sitio que la IA no ve")
        )
    elif topic == TOPIC_MEASUREMENT:
        s = (
            f"{name}: medición en orden"
            if n <= 0
            else (f"1 cuenta que falta para saber si {name} crece en IA" if n == 1 else f"{n} cuentas que faltan para saber si {name} crece en IA")
        )
    elif topic == TOPIC_CREDIBILITY:
        s = (
            f"{name}: credibilidad en orden"
            if n <= 0
            else (f"A ChatGPT le falta 1 señal para confiar en {name}" if n == 1 else f"A ChatGPT le faltan {n} señales para confiar en {name}")
        )
    elif topic == TOPIC_UGC:
        s = (
            f"{name}: sin lugares nuevos donde comentar"
            if n <= 0
            else (f"1 hilo donde conviene que {name} comente hoy" if n == 1 else f"{n} hilos donde conviene que {name} comente hoy")
        )
    elif topic == TOPIC_CONTENT:
        if n <= 0:
            s = f"{name}: tu contenido clave está cubierto"
        elif kw:
            s = f"ChatGPT no tiene una página tuya sobre “{kw}”"
        else:
            s = "ChatGPT no tiene una página tuya que citar"
    elif topic == TOPIC_DIRECTORIES:
        s = (
            f"{name}: ya estás en los directorios que cita la IA"
            if n <= 0
            else (f"1 sitio que ChatGPT cita y {name} no está" if n == 1 else f"{n} sitios que ChatGPT cita y {name} no está")
        )
    elif topic == TOPIC_COMPETITORS:
        if n <= 0:
            s = f"{name}: ningún competidor te supera en la IA esta semana"
        elif brand_leads:
            who = first or "un competidor"
            s = f"Aunque vas 1º, {who} te gana en este prompt"
        elif joined:
            verb = "aparece" if len(rivals) == 1 else "aparecen"
            s = f"{joined} {verb} más que {name} en ChatGPT"
        else:
            s = f"Un competidor aparece más que {name} en ChatGPT"
    else:
        raise ValueError(f"Tema desconocido: {topic}")
    if fixed and topic in (TOPIC_TECHNICAL, TOPIC_MEASUREMENT, TOPIC_CREDIBILITY):
        s += f" (+{fixed} resuelta{'s' if fixed != 1 else ''})"
    return s[:200]


# ---------------------------------------------------------------------------
# Helpers de render
# ---------------------------------------------------------------------------


def _app_link(path: str, content: str) -> str:
    base = get_app_url().rstrip("/")
    return append_email_utm(f"{base}{path}", campaign=UTM_CAMPAIGN, content=content)


def _ext_link(url: str, content: str) -> str:
    return append_email_utm(url, campaign=UTM_CAMPAIGN, content=content)


def _h1(text: str) -> str:
    return f'<h1 style="margin:0 0 6px 0;font-size:22px;line-height:1.25;color:{_INK};text-align:left;font-family:{_FONT};">{escape(text)}</h1>'


def _section_title(text: str, sub: str = "") -> str:
    sub_html = f'<p style="margin:2px 0 0 0;font-size:13px;line-height:1.45;color:{_MUTED};text-align:left;">{escape(sub)}</p>' if sub else ""
    return f'<h2 style="margin:28px 0 8px 0;font-size:17px;line-height:1.3;color:{_INK};text-align:left;font-family:{_FONT};">{escape(text)}</h2>{sub_html}'


def _p(text_html: str, *, muted: bool = False, size: int = 14) -> str:
    color = _MUTED if muted else _INK
    return f'<p style="margin:0 0 8px 0;font-size:{size}px;line-height:1.5;color:{color};text-align:left;">{text_html}</p>'


def _card_open() -> str:
    return '<div style="margin:0 0 12px 0;padding:10px 12px;border:1px solid #e5e7eb;border-radius:10px;text-align:left;">'


def _pick(items: List[Dict[str, Any]], *, limit: int) -> List[Dict[str, Any]]:
    out = [i for i in items if i.get("include_in_email", True) and not i.get("dismissed") and not i.get("done") and not i.get("ok")]
    return out[:limit]


def _listed_check(it: Dict[str, Any]) -> bool:
    """Va al mail si no está descartado ni excluido (incluye los que ya están OK)."""
    return bool(it.get("include_in_email", True)) and not it.get("dismissed")


def _actionable_check(it: Dict[str, Any]) -> bool:
    """True si el check hay que arreglarlo: no OK, no hecho, no descartado. Decide envío y el orden (pendiente primero)."""
    if not _listed_check(it) or it.get("done") or it.get("ok"):
        return False
    status = str((it.get("payload") or {}).get("status") or "fail")
    return status != "pass"


def _top_listed(items: List[Dict[str, Any]], *, limit: int) -> List[Dict[str, Any]]:
    """Directorios donde ya está el sitio, los más importantes primero: conocidos, luego citados por IA, luego más backlinks."""
    rows = [dict(i.get("payload") or {}) for i in items]
    rows.sort(key=lambda p: (0 if p.get("known") else 1, -int(p.get("citation_count") or 0), -int(p.get("backlinks") or 0)))
    return rows[:limit]


def _directory_how_to(p: Dict[str, Any], T: Callable[[str], str]) -> Tuple[str, str]:
    """(url, label) para pedir el alta: formulario conocido > link submit > contacto."""
    if p.get("known") and p.get("signup_url"):
        return p["signup_url"], T("dir_cta")
    kind = p.get("contact_kind") or ""
    if p.get("contact_url"):
        return p["contact_url"], (T("dir_cta") if kind == "submit" else T("dir_contact"))
    if p.get("signup_url") and p["signup_url"].rstrip("/") != f"https://{p.get('host', '')}":
        return p["signup_url"], T("dir_cta")
    return "", ""


class _Ctx:
    """Datos comunes ya filtrados para cualquier mail."""

    def __init__(self, payload: Dict[str, Any]):
        sections = payload.get("sections") or {}
        brand = sections.get("brand") or {}
        self.english = bool(brand.get("english"))
        self.brand_name = brand.get("name") or brand.get("domain") or ("your brand" if self.english else "tu marca")
        # Sitio analizado tal como lo ve el usuario (www.crecerank.com), para los títulos.
        try:
            self.site = (urlparse(brand.get("url") or "").netloc or "").lower() or brand.get("domain") or self.brand_name
        except Exception:
            self.site = brand.get("domain") or self.brand_name
        content_meta = (sections.get("content") or {}).get("meta") or {}
        self.setup_keywords: List[str] = [str(k) for k in (content_meta.get("setup_keywords") or []) if k][:5]
        self.T: Callable[[str], str] = _en if self.english else _es
        items = payload.get("items") or {}
        all_tech: List[Dict[str, Any]] = items.get("technical") or []
        # Rastreo (sitemap, robots, bots IA, H1) vs. medición (GA4, GA4 conectado, GSC, Bing).
        def _cid(i: Dict[str, Any]) -> str:
            return str((i.get("payload") or {}).get("check_id") or "")

        self.tech_items = [i for i in all_tech if _cid(i) not in MEASUREMENT_CHECKS and _cid(i) not in CREDIBILITY_CHECKS]
        self.measure_items = [i for i in all_tech if _cid(i) in MEASUREMENT_CHECKS]
        self.cred_items = [i for i in all_tech if _cid(i) in CREDIBILITY_CHECKS]
        self.tech_pending = [i for i in self.tech_items if _actionable_check(i)]
        self.measure_pending = [i for i in self.measure_items if _actionable_check(i)]
        self.cred_pending = [i for i in self.cred_items if _actionable_check(i)]
        self.tech_ok = [i for i in self.tech_items if _listed_check(i) and not _actionable_check(i)]
        self.measure_ok = [i for i in self.measure_items if _listed_check(i) and not _actionable_check(i)]
        self.cred_ok = [i for i in self.cred_items if _listed_check(i) and not _actionable_check(i)]
        cred_meta = (sections.get("credibility") or {}).get("meta") or {}
        self.cred_articles = int(cred_meta.get("articles") or 0)
        self.content_items = _pick(items.get("content_gap") or [], limit=MAX_CONTENT)
        self.covered_kws = [i["payload"].get("keyword") for i in (items.get("content_gap") or []) if i.get("ok")]
        all_dirs = items.get("directory") or []
        self.dir_items = _pick([i for i in all_dirs if i["payload"].get("listed") is False], limit=MAX_DIRECTORIES)
        self.dir_listed = [i for i in all_dirs if i["payload"].get("listed") is True]
        self.dir_meta = (sections.get("directories") or {}).get("meta") or {}
        self.ugc_items = ((sections.get("ugc") or {}).get("items") or [])[:MAX_UGC]
        self.comp_items = [i for i in (items.get("competitor") or []) if i.get("include_in_email", True) and not i.get("dismissed")][:MAX_COMPETITORS]
        comp_section = sections.get("competitors") or {}
        self.comp_brand = comp_section.get("brand") or {}
        self.comp_meta = comp_section.get("meta") or {}
        self.brand_leads = bool(self.comp_meta.get("brand_leads"))
        self.fixed = ((sections.get("progress") or {}).get("fixed_since_previous")) or []
        self.fixed_measure = [f for f in self.fixed if str(f.get("item_key") or "").split(":", 1)[-1] in MEASUREMENT_CHECKS]
        self.fixed_cred = [f for f in self.fixed if str(f.get("item_key") or "").split(":", 1)[-1] in CREDIBILITY_CHECKS]
        self.fixed_tech = [f for f in self.fixed if f not in self.fixed_measure and f not in self.fixed_cred]
        self.vis = payload.get("visibility_pct")
        self.delta = payload.get("visibility_delta")
        rec = payload.get("recipient") or {}
        self.is_trial = bool(rec.get("is_trial"))
        self.paid = bool(rec.get("paid", not self.is_trial))
        raw_days = rec.get("trial_days_left")
        try:
            self.trial_days_left: Optional[int] = int(raw_days) if self.is_trial and raw_days is not None else None
        except (TypeError, ValueError):
            self.trial_days_left = None

    def pending_for(self, topic: str) -> int:
        return {
            TOPIC_TECHNICAL: len(self.tech_pending),
            TOPIC_MEASUREMENT: len(self.measure_pending),
            TOPIC_CREDIBILITY: len(self.cred_pending),
            TOPIC_UGC: len(self.ugc_items),
            TOPIC_CONTENT: len(self.content_items),
            TOPIC_DIRECTORIES: len(self.dir_items),
            TOPIC_COMPETITORS: len(self.comp_items),
        }[topic]

    def fixed_for(self, topic: str) -> int:
        if topic == TOPIC_TECHNICAL:
            return len(self.fixed_tech)
        if topic == TOPIC_MEASUREMENT:
            return len(self.fixed_measure)
        if topic == TOPIC_CREDIBILITY:
            return len(self.fixed_cred)
        return 0

    def pending_all(self) -> int:
        topics = TOPICS if self.paid else TRIAL_TOPICS
        return sum(self.pending_for(t) for t in topics)


def _render_site_line(c: _Ctx, parts: List[str], text: List[str]) -> None:
    """La marca va en el título; el sitio analizado se aclara en una línea aparte."""
    if not c.site or c.site.lower() == str(c.brand_name).lower():
        return
    line = c.T("site_line").format(site=c.site)
    parts.append(_p(escape(line), muted=True, size=13))
    text.append(line)



def _render_fixed(c: _Ctx, parts: List[str], text: List[str], fixed: Optional[List[Dict[str, Any]]] = None) -> None:
    rows = c.fixed if fixed is None else fixed
    if not rows:
        return
    parts.append(_section_title(c.T("fixed_title")))
    text.append("")
    text.append(c.T("fixed_title"))
    lis = "".join(f'<li style="margin:0 0 4px 0;">{escape(f.get("title") or f.get("item_key") or "")}</li>' for f in rows[:6])
    parts.append(f'<ul style="margin:0 0 8px 18px;padding:0;font-size:14px;line-height:1.5;color:{_OK};text-align:left;">{lis}</ul>')
    text.extend(f"  ✓ {f.get('title') or f.get('item_key')}" for f in rows[:6])


def _subsection_label(text: str) -> str:
    return (
        f'<p style="margin:14px 0 6px 0;font-size:12px;line-height:1.3;color:{_MUTED};'
        f'text-align:left;font-weight:700;letter-spacing:.04em;text-transform:uppercase;">{escape(text)}</p>'
    )


def _append_check_table(c: _Ctx, parts: List[str], text: List[str], rows: List[Dict[str, Any]], *, pass_detail: bool = False) -> None:
    T = c.T
    titles = _TECH_TITLE_EN if c.english else _TECH_TITLE_ES
    actions = _TECH_ACTION_EN if c.english else _TECH_ACTION_ES
    whats = _TECH_WHAT_EN if c.english else _TECH_WHAT_ES
    rows_html: List[str] = []
    for idx, it in enumerate(rows):
        p = it.get("payload") or {}
        cid = p.get("check_id") or ""
        status = p.get("status") or ("pass" if it.get("ok") else "fail")
        if status == "pass":
            mark, color = "✓", _OK
            summary = (p.get("summary") or "").strip()
            note = summary if pass_detail and summary and summary.lower() != "no data" else T("ok")
        elif it.get("done"):
            mark, color, note = "✓", _OK, T("done_by_you")
        elif status == "unknown":
            mark, color, note = "?", _WARN, T("unknown")
        elif cid in _UNCONFIRMABLE and status == "warn":
            # Verificación por DNS / import desde GSC no deja rastro en el HTML: no es “falta”.
            mark, color, note = "?", _WARN, T("unconfirmed").format(action=actions.get(cid, ""))
        elif status == "warn":
            mark, color = "!", _WARN
            note = " ".join(x for x in ((p.get("summary") or "").strip(), actions.get(cid, "")) if x)
        else:
            mark, color = "✗", _BAD
            note = " ".join(x for x in ((p.get("summary") or "").strip(), actions.get(cid, "")) if x)
        label = titles.get(cid, it.get("title") or cid)
        what = whats.get(cid, "")
        bg = _ROW_BG if idx % 2 == 0 else "#ffffff"
        note_color = _OK if mark == "✓" else (_WARN if mark in ("?", "!") else _BAD)
        rows_html.append(
            f'<tr style="background:{bg};">'
            f'<td style="padding:10px 10px;font-size:18px;line-height:1;color:{color};font-weight:700;width:28px;vertical-align:top;">{mark}</td>'
            f'<td style="padding:10px 6px;font-size:14px;color:{_INK};"><strong>{escape(label)}</strong>'
            + (f'<div style="font-size:12px;line-height:1.45;color:{_MUTED};margin-top:2px;">{escape(what)}</div>' if what else "")
            + f'<div style="font-size:12px;line-height:1.45;color:{note_color};margin-top:4px;font-weight:600;">{escape(note)}</div></td></tr>'
        )
        text.append(f"  [{mark}] {label} — {what} — {note}".replace(" —  — ", " — "))
    parts.append(
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;text-align:left;">'
        + "".join(rows_html)
        + "</table>"
    )


def _render_technical(c: _Ctx, parts: List[str], text: List[str], *, numbered: bool, group: str = TOPIC_TECHNICAL) -> None:
    """Tabla de checks: pendientes primero, después lo que ya está bien."""
    T = c.T
    if group == TOPIC_MEASUREMENT:
        pending, ok, title_key, sub_key, num = c.measure_pending, c.measure_ok, "measure_title", "measure_sub", "3 · "
    elif group == TOPIC_CREDIBILITY:
        pending, ok, title_key, sub_key, num = c.cred_pending, c.cred_ok, "cred_title", "cred_sub", "4 · "
    else:
        pending, ok, title_key, sub_key, num = c.tech_pending, c.tech_ok, "tech_title", "tech_sub", "2 · "
    if not pending and not ok:
        return
    parts.append(_section_title((num if numbered else "") + T(title_key), T(sub_key)))
    text.append("")
    text.append(T(title_key))
    split = bool(pending and ok)
    if pending:
        if split:
            parts.append(_subsection_label(T("to_fix")))
            text.append(T("to_fix"))
        _append_check_table(c, parts, text, pending, pass_detail=group == TOPIC_CREDIBILITY)
    if ok:
        if split or not pending:
            parts.append(_subsection_label(T("reviewed_ok")))
            text.append(T("reviewed_ok"))
        _append_check_table(c, parts, text, ok, pass_detail=group == TOPIC_CREDIBILITY)


def _render_ugc(c: _Ctx, parts: List[str], text: List[str], *, numbered: bool) -> None:
    T = c.T
    if not c.ugc_items:
        return
    parts.append(_section_title(("6 · " if numbered else "") + T("ugc_title"), T("ugc_sub")))
    text.append("")
    text.append(T("ugc_title"))
    for u in c.ugc_items:
        link = _ext_link(u.get("url") or "", "ugc")
        ch_key = (u.get("channel") or "").lower()
        ch = _CHANNEL_LABEL.get(ch_key, u.get("channel") or "")
        title = (u.get("title") or u.get("url") or "")[:110]
        # Por ahora no se incluye el comentario sugerido; solo el lugar y por qué importa.
        why_u = (u.get("why_it_matters") or "").strip()
        icon_html = _channel_badge_html(ch_key, ch)
        head = (
            '<table role="presentation" cellspacing="0" cellpadding="0" style="border-collapse:collapse;"><tr>'
            f'<td style="padding:0 10px 0 0;vertical-align:top;">{icon_html}</td>'
            f'<td style="vertical-align:top;"><div style="font-size:12px;color:{_MUTED};">{escape(ch)}</div>'
            f'<a href="{escape(link, quote=True)}" style="font-size:14px;font-weight:600;color:{_INK};text-decoration:underline;">{escape(title)}</a></td>'
            "</tr></table>"
        )
        block = _card_open() + head
        if why_u:
            block += f'<div style="margin-top:6px;font-size:13px;line-height:1.5;color:{_MUTED};">{escape(why_u[:220])}</div>'
        block += "</div>"
        parts.append(block)
        text.append(f"  • [{ch}] {title}\n    {u.get('url')}")
        if why_u:
            text.append(f"    {why_u[:220]}")


def _render_content(c: _Ctx, parts: List[str], text: List[str], *, numbered: bool) -> None:
    T = c.T
    if not c.content_items:
        return
    parts.append(_section_title(("5 · " if numbered else "") + T("content_title"), T("content_sub")))
    text.append("")
    text.append(T("content_title"))
    for it in c.content_items:
        p = it.get("payload") or {}
        kw = p.get("keyword") or ""
        intent = p.get("intent_label") or p.get("intent") or ""
        vol = p.get("volume")
        # Sin dato → no se menciona (no avisamos lo que no tenemos).
        vol_txt = f" · {int(vol):,} {T('searches')}".replace(",", ".") if isinstance(vol, (int, float)) and vol else ""
        kd = p.get("difficulty")
        kd_txt = (
            f" · {T('difficulty')} {int(kd)}/100" + (f" ({p['difficulty_label']})" if p.get("difficulty_label") else "")
            if isinstance(kd, (int, float))
            else ""
        )
        status = p.get("status")
        status_txt = T("status_gap") if status == "gap" else T("status_weak")
        heads = [h for h in (p.get("headlines") or []) if h][:3]
        action = p.get("action") or ""
        why = p.get("why") or ""
        block = (
            _card_open()
            + f'<div style="font-size:15px;font-weight:700;color:{_INK};">{escape(kw)}</div>'
            + f'<div style="font-size:12px;color:{_MUTED};margin-top:2px;">{escape(intent)}{escape(vol_txt)}{escape(kd_txt)} · '
            + f'<span style="color:{_BAD if status == "gap" else _WARN};font-weight:600;">{escape(status_txt)}</span></div>'
        )
        if action:
            block += (
                f'<div style="font-size:13px;line-height:1.5;color:{_INK};margin-top:8px;background:{_ROW_BG};padding:8px 10px;border-radius:8px;">'
                f'<strong>{escape(T("what_to_do"))}:</strong> {escape(action)}</div>'
            )
        if p.get("recommended_page_type") and status == "gap":
            block += f'<div style="font-size:12px;color:{_MUTED};margin-top:6px;">{escape(T("format"))}: {escape(p["recommended_page_type"])}</div>'
        if heads:
            lis = "".join(f'<li style="margin:0 0 3px 0;{"font-weight:600;" if i == 0 else ""}">{escape(h)}</li>' for i, h in enumerate(heads))
            head_label = T("headlines_weak") if status == "weak" else T("headlines")
            block += f'<div style="font-size:12px;color:{_MUTED};margin-top:8px;">{escape(head_label)}</div><ul style="margin:2px 0 0 18px;padding:0;font-size:14px;line-height:1.45;color:{_INK};">{lis}</ul>'
        if why:
            block += f'<div style="font-size:12px;line-height:1.5;color:{_MUTED};margin-top:8px;">{escape(T("why"))}: {escape(why)}</div>'
        block += "</div>"
        parts.append(block)
        text.append(f"  • {kw} — {intent}{vol_txt}{kd_txt} — {status_txt}")
        if action:
            text.append(f"    {T('what_to_do')}: {action}")
        for i, h in enumerate(heads):
            text.append(f"    {'★' if i == 0 else '-'} {h}")
        if why:
            text.append(f"    {T('why')}: {why}")
    if c.covered_kws:
        parts.append(_p(escape(T("covered").format(kws=", ".join(str(k) for k in c.covered_kws))), muted=True, size=13))
        text.append("  " + T("covered").format(kws=", ".join(str(k) for k in c.covered_kws)))


def _render_directories(c: _Ctx, parts: List[str], text: List[str], *, numbered: bool) -> None:
    T = c.T
    if not c.dir_items:
        return
    parts.append(_section_title(("7 · " if numbered else "") + T("dir_title"), T("dir_sub")))
    text.append("")
    text.append(T("dir_title"))
    for it in c.dir_items:
        p = it.get("payload") or {}
        name = p.get("name") or p.get("host") or ""
        how_url, how_label = _directory_how_to(p, T)
        email = p.get("contact_email") or ""
        link = _ext_link(how_url, "directory") if how_url else f"https://{p.get('host', '')}/"
        why = p.get("why") or ""
        block = (
            _card_open()
            + f'<a href="{escape(link, quote=True)}" style="font-size:15px;font-weight:700;color:{_INK};text-decoration:underline;">{escape(name)}</a>'
            + f'<div style="font-size:13px;line-height:1.5;color:{_INK};margin-top:4px;">{escape(why)}</div>'
        )
        if how_url:
            block += f'<div style="font-size:12px;color:{_MUTED};margin-top:4px;">{escape(how_label)}: <a href="{escape(link, quote=True)}" style="color:{_INK};">{escape(how_url)}</a></div>'
        if email:
            block += f'<div style="font-size:12px;color:{_MUTED};margin-top:2px;">{escape(T("dir_email"))}: <a href="mailto:{escape(email, quote=True)}" style="color:{_INK};">{escape(email)}</a></div>'
        if not how_url and not email:
            block += f'<div style="font-size:12px;color:{_MUTED};margin-top:4px;">{escape(T("dir_no_contact"))}</div>'
        block += "</div>"
        parts.append(block)
        line = f"  • {name} — {why}"
        if how_url:
            line += f"\n    {how_label}: {how_url}"
        if email:
            line += f"\n    {T('dir_email')}: {email}"
        text.append(line)
    top_listed = _top_listed(c.dir_listed, limit=3)
    if top_listed:
        parts.append(f'<div style="margin:16px 0 6px 0;font-size:14px;font-weight:600;color:{_INK};text-align:left;">{escape(T("dir_already_title"))}</div>')
        chips = "".join(
            f'<td style="padding:0 8px 8px 0;"><div style="background:{_GREEN_BG};border:1px solid {_GREEN_BORDER};border-radius:8px;padding:8px 12px;font-size:13px;line-height:1.3;color:{_OK};font-weight:600;white-space:nowrap;">'
            f'✓ {escape(str(p.get("name") or p.get("host") or ""))}</div></td>'
            for p in top_listed
        )
        parts.append(f'<table role="presentation" cellspacing="0" cellpadding="0" style="border-collapse:collapse;text-align:left;"><tr>{chips}</tr></table>')
        text.append("")
        text.append(T("dir_already_title"))
        text.extend(f"  ✓ {p.get('name') or p.get('host')}" for p in top_listed)
    method = c.dir_meta.get("backlinks_provider")
    if method:
        label = _PROVIDER_LABEL.get(str(method), str(method))
        parts.append(_p(escape(T("dir_method").format(provider=label)), muted=True, size=12))
        text.append("  " + T("dir_method").format(provider=label))


_COMP_METRIC_ROWS: Tuple[str, ...] = ("domain_rating", "referring_domains", "backlinks", "organic_traffic", "organic_keywords", "pages", "technical_ok", "social_platforms", "pagespeed")


def _comp_fmt(metric: str, metrics: Dict[str, Any], english: bool) -> str:
    from app.dashboard.geo_digest_competitors import format_metric

    v = metrics.get(metric)
    try:
        v = float(v) if v is not None else None
    except (TypeError, ValueError):
        v = None
    return format_metric(metric, v, english=english, total=metrics.get("technical_total"))


def _render_competitors(c: _Ctx, parts: List[str], text: List[str], *, numbered: bool) -> None:
    T = c.T
    if not c.comp_items:
        parts.append(_p(escape(T("comp_none")), muted=True))
        text.append(T("comp_none"))
        return
    brand_vis = c.vis
    lead = c.brand_leads
    parts.append(_section_title(("1 · " if numbered else "") + T("comp_title_lead" if lead else "comp_title"), T("comp_sub_lead" if lead else "comp_sub")))
    text.append("")
    text.append(T("comp_title_lead" if lead else "comp_title"))
    for it in c.comp_items:
        p = it.get("payload") or {}
        name = p.get("name") or p.get("domain") or ""
        vis = p.get("visibility_pct")
        head_key = "comp_head_lead" if lead else "comp_head"
        head = T(head_key).format(name=name, vis=f"{float(vis):.0f}" if vis is not None else "—", brand=c.brand_name, brand_vis=f"{float(brand_vis):.0f}" if brand_vis is not None else "—")
        reasons = p.get("reasons") or []
        lis = "".join(
            f'<li style="margin:0 0 6px 0;"><span style="color:{_INK};">{escape(r.get("text") or "")}</span></li>'
            for r in reasons
        )
        block = (
            _card_open()
            + f'<div style="font-size:15px;font-weight:700;color:{_INK};">{escape(name)} <span style="font-weight:400;color:{_MUTED};font-size:13px;">· {escape(p.get("domain") or "")}</span></div>'
            + f'<div style="font-size:13px;line-height:1.5;color:{_INK};margin-top:2px;">{escape(head)}</div>'
        )
        if reasons:
            block += f'<div style="font-size:13px;font-weight:600;color:{_INK};margin-top:8px;">{escape(T("comp_why_lead" if lead else "comp_why"))}</div>'
            block += f'<ul style="margin:4px 0 0 18px;padding:0;font-size:13px;line-height:1.45;text-align:left;">{lis}</ul>'
        else:
            block += f'<div style="font-size:13px;color:{_MUTED};margin-top:6px;">{escape(T("comp_no_reasons"))}</div>'
        block += "</div>"
        parts.append(block)
        text.append(f"  • {name} ({p.get('domain') or ''}) — {head}")
        for r in reasons:
            text.append(f"    ✗ {r.get('text')}")
    # Tabla comparativa: marca vs. competidores.
    bm = c.comp_brand.get("metrics") or {}
    cols = [(c.brand_name, bm)] + [((i.get("payload") or {}).get("name") or "", (i.get("payload") or {}).get("metrics") or {}) for i in c.comp_items]
    th = "".join(f'<th style="padding:6px 8px;font-size:12px;color:{_MUTED};text-align:right;font-weight:600;white-space:nowrap;">{escape(str(n))}</th>' for n, _m in cols)
    rows_html = []
    text_rows = []
    for metric in _COMP_METRIC_ROWS:
        vals = [_comp_fmt(metric, m, c.english) for _n, m in cols]
        if all(v == "—" for v in vals):
            continue
        label = T(f"metric_{metric}")
        tds = "".join(f'<td style="padding:6px 8px;font-size:13px;color:{_INK};text-align:right;white-space:nowrap;{"font-weight:700;" if j == 0 else ""}">{escape(v)}</td>' for j, v in enumerate(vals))
        rows_html.append(f'<tr style="border-top:1px solid #f1f5f9;"><td style="padding:6px 8px;font-size:13px;color:{_INK};text-align:left;">{escape(label)}</td>{tds}</tr>')
        text_rows.append(f"  {label}: " + " | ".join(f"{n}: {v}" for (n, _m), v in zip(cols, vals)))
    if rows_html:
        parts.append(f'<div style="margin:14px 0 6px 0;font-size:14px;font-weight:600;color:{_INK};text-align:left;">{escape(T("comp_table_title"))}</div>')
        parts.append(
            f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;">'
            f'<tr style="background:{_ROW_BG};"><th style="padding:6px 8px;font-size:12px;color:{_MUTED};text-align:left;font-weight:600;">{escape(T("metric"))}</th>{th}</tr>'
            + "".join(rows_html)
            + "</table>"
        )
        text.append("")
        text.append(T("comp_table_title"))
        text.extend(text_rows)


def _render_video(c: _Ctx, parts: List[str], text: List[str], *, topic: str) -> None:
    """Bloque reservado para un video de YouTube al pie (thumbnail + link si hay URL configurada)."""
    T = c.T
    url = video_url_for(topic)
    parts.append(_section_title(T("video_title"), T("video_sub")))
    if url:
        vid = youtube_id(url)
        link = _ext_link(url, f"video_{topic}")
        thumb = f"https://img.youtube.com/vi/{vid}/hqdefault.jpg" if vid else ""
        img = (
            f'<img src="{escape(thumb, quote=True)}" width="100%" alt="{escape(T("video_alt"))}" style="display:block;width:100%;max-width:560px;border-radius:10px;border:0;" />'
            if thumb
            else ""
        )
        parts.append(f'<a href="{escape(link, quote=True)}" style="display:block;text-decoration:none;">{img}</a>')
        parts.append(_p(f'<a href="{escape(link, quote=True)}" style="color:{_INK};font-weight:600;">▶ {escape(T("video_cta"))}</a>', size=14))
        text.append("")
        text.append(f"{T('video_title')}: {url}")
    else:
        parts.append(
            f'<div style="border:1px dashed #d1d5db;border-radius:10px;padding:26px 12px;text-align:center;font-size:13px;color:{_MUTED};background:{_ROW_BG};">'
            f'▶ {escape(T("video_placeholder"))}</div>'
        )


def _trial_days_line(c: _Ctx) -> str:
    T = c.T
    n = c.trial_days_left
    if n is None:
        return T("trial_days_unknown")
    if n <= 0:
        return T("trial_days_0")
    if n == 1:
        return T("trial_days_1")
    return T("trial_days_n").format(n=n)


def _render_trial_note(c: _Ctx, parts: List[str], text: List[str]) -> None:
    """Debajo del CTA, solo trial: días restantes + por qué contratar. El botón ya apunta a /pagos."""
    if not c.is_trial:
        return
    T = c.T
    days_line = _trial_days_line(c)
    parts.append(
        f'<p style="margin:14px 0 0 0;font-size:13px;line-height:1.5;color:{_MUTED};text-align:center;">{escape(days_line)}</p>'
    )
    parts.append(
        f'<p style="margin:6px 0 0 0;font-size:13px;line-height:1.5;color:{_INK};text-align:center;">{escape(T("trial_upgrade"))}</p>'
    )
    text.append("")
    text.append(days_line)
    text.append(T("trial_upgrade"))


def _finish(c: _Ctx, parts: List[str], text: List[str], *, subject: str, preheader: str, cta_content: str, topic: str) -> Tuple[str, str, str]:
    T = c.T
    if c.is_trial:
        cta_href = _app_link("/pagos?reason=geo_digest", "cta_pagos")
    else:
        cta_href = _app_link("/accionables-geo", cta_content)
    parts.append(_email_cta_button(cta_href, T("cta")))
    _render_trial_note(c, parts, text)
    parts.append('<div style="height:22px;line-height:22px;font-size:0;">&nbsp;</div>')
    parts.append(_p(escape(T("outro")), muted=True, size=12))
    if DIGEST_VIDEO_ENABLED:
        _render_video(c, parts, text, topic=topic)
    text.append("")
    text.append(f"{T('cta')}: {cta_href}")
    text.append(T("outro"))
    inner = f'<div style="text-align:left;font-family:{_FONT};">' + "".join(parts) + "</div>"
    html = _crece_email_shell(preheader=preheader, inner_html=inner, utm_campaign=UTM_CAMPAIGN)
    return subject, html, "\n".join(text)


# ---------------------------------------------------------------------------
# Builders públicos
# ---------------------------------------------------------------------------


def build_topic_email(payload: Dict[str, Any], topic: str) -> Dict[str, Any]:
    """
    Mail de un solo tema. {topic, subject, html, text, pending}.
    topic: technical | ugc | content | directories (o "all" → combinado).
    """
    if topic == TOPIC_ALL:
        subject, html, text = build_digest_email(payload)
        return {"topic": TOPIC_ALL, "subject": subject, "html": html, "text": text, "pending": _Ctx(payload).pending_all()}
    if topic not in TOPICS:
        raise ValueError(f"Tema desconocido: {topic}")
    c = _Ctx(payload)
    T = c.T
    pending = c.pending_for(topic)
    extra = _subject_extra(c)
    subject = topic_subject(
        topic, english=c.english, brand_name=c.brand_name, pending=pending, fixed=c.fixed_for(topic), **extra
    )
    title_key = f"title_{topic}"
    if topic == TOPIC_COMPETITORS and c.brand_leads:
        title_key = "title_competitors_lead"
    parts: List[str] = [_h1(T(title_key).format(brand=c.brand_name))]
    text: List[str] = [T(title_key).format(brand=c.brand_name)]
    _render_site_line(c, parts, text)
    # Sin línea de visibilidad ni intro genérica: directo a por qué lo recomendamos y al contenido.
    reason = _reason(c, topic)
    paras = [x.strip() for x in reason.split("\n\n") if x.strip()]
    inner = "".join(
        f'<p style="margin:{"0" if i == 0 else "8px"} 0 0 0;">' + (f'<strong>{escape(T("reason_label"))}</strong> ' if i == 0 else "") + f"{escape(x)}</p>"
        for i, x in enumerate(paras)
    )
    parts.append(
        f'<div style="margin:4px 0 8px 0;padding:10px 12px;border-left:3px solid {_GREEN_BORDER};background:{_ROW_BG};border-radius:6px;font-size:13px;line-height:1.5;color:{_INK};text-align:left;">{inner}</div>'
    )
    text.append(f"{T('reason_label')} " + "\n".join(paras))
    if topic == TOPIC_TECHNICAL:
        _render_fixed(c, parts, text, c.fixed_tech)
        _render_technical(c, parts, text, numbered=False)
    elif topic == TOPIC_MEASUREMENT:
        _render_fixed(c, parts, text, c.fixed_measure)
        _render_technical(c, parts, text, numbered=False, group=TOPIC_MEASUREMENT)
    elif topic == TOPIC_CREDIBILITY:
        _render_fixed(c, parts, text, c.fixed_cred)
        _render_technical(c, parts, text, numbered=False, group=TOPIC_CREDIBILITY)
    elif topic == TOPIC_UGC:
        _render_ugc(c, parts, text, numbered=False)
    elif topic == TOPIC_CONTENT:
        _render_content(c, parts, text, numbered=False)
    elif topic == TOPIC_COMPETITORS:
        _render_competitors(c, parts, text, numbered=False)
    else:
        _render_directories(c, parts, text, numbered=False)
    subject, html, text_out = _finish(c, parts, text, subject=subject, preheader=paras[0] if paras else subject, cta_content=f"cta_{topic}", topic=topic)
    return {"topic": topic, "subject": subject, "html": html, "text": text_out, "pending": pending}


def _reason(c: _Ctx, topic: str) -> str:
    T = c.T
    kws = ", ".join(f"“{k}”" for k in c.setup_keywords[:3])
    if topic == TOPIC_CONTENT:
        return (T("reason_content_kws") if kws else T("reason_content")).format(site=c.site, kws=kws)
    if topic == TOPIC_CREDIBILITY:
        return (T("reason_credibility") if c.cred_articles else T("reason_credibility_noblog")).format(site=c.site, brand=c.brand_name, n=c.cred_articles)
    if topic == TOPIC_COMPETITORS:
        names = [str((i.get("payload") or {}).get("name") or "") for i in c.comp_items]
        joined = (" y " if not c.english else " and ").join(n for n in names if n) if names else ""
        if not joined:
            return T("reason_competitors_none").format(site=c.site, brand=c.brand_name, names=joined)
        key = "reason_competitors_lead" if c.brand_leads else "reason_competitors"
        return T(key).format(site=c.site, brand=c.brand_name, names=joined)
    return T(f"reason_{topic}").format(site=c.site, brand=c.brand_name)


def build_all_topic_emails(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{topic: {subject, html, text, pending}} para todos los temas."""
    return {t: build_topic_email(payload, t) for t in TOPICS}


def select_topic_mails(payload: Dict[str, Any], topic: str, *, paid: bool = True) -> List[Dict[str, Any]]:
    """
    Mails a enviar de verdad: solo temas con pendientes (algo que arreglar / comentar / comparar).
    topic: un tema, "all" (uno por tema) o "combined" (un solo mail). Vacío → lista vacía, no se manda nada.
    paid=False: omite contenido / UGC / directorios (solo trial: técnico, medición, credibilidad, competidores).
    """
    topic = (topic or "all").strip().lower()
    allowed = set(TOPICS if paid else TRIAL_TOPICS)
    if topic == "all":
        mails = [build_topic_email(payload, t) for t in TOPICS if t in allowed]
    elif topic == "combined":
        mails = [build_topic_email(payload, TOPIC_ALL)]
    elif topic in TOPICS or topic == TOPIC_ALL:
        if topic in TOPICS and topic not in allowed:
            return []
        mails = [build_topic_email(payload, topic)]
    else:
        raise ValueError(f"Tema desconocido: {topic}")
    return [m for m in mails if int(m.get("pending") or 0) > 0]


def _subject_extra(c: _Ctx) -> Dict[str, Any]:
    names: List[str] = []
    for i in c.comp_items:
        p = i.get("payload") or {}
        n = str(p.get("name") or p.get("domain") or i.get("title") or "").strip()
        if n:
            names.append(n)
    kw = ""
    if c.content_items:
        kw = str((c.content_items[0].get("payload") or {}).get("keyword") or "").strip()
    return {"brand_leads": c.brand_leads, "competitor_names": names, "content_keyword": kw}


def topic_subjects(payload: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Solo asuntos + pendientes por tema (barato; para guardar en el run)."""
    c = _Ctx(payload)
    extra = _subject_extra(c)
    return {
        t: {
            "subject": topic_subject(
                t, english=c.english, brand_name=c.brand_name, pending=c.pending_for(t), fixed=c.fixed_for(t), **extra
            ),
            "pending": c.pending_for(t),
        }
        for t in TOPICS
    }


def build_digest_email(payload: Dict[str, Any]) -> Tuple[str, str, str]:
    """Mail combinado (los 4 temas en uno). (subject, html, text) a partir de serialize_run(run)."""
    c = _Ctx(payload)
    T = c.T
    # El asunto cuenta lo que realmente va en el mail (ya con topes y descartes), no todo lo detectado.
    pending = c.pending_all()
    subject = digest_subject(english=c.english, brand_name=c.brand_name, pending=pending, fixed=len(c.fixed))
    parts: List[str] = [_h1(T("title").format(brand=c.brand_name))]
    text: List[str] = [T("title").format(brand=c.brand_name)]
    _render_site_line(c, parts, text)
    _render_fixed(c, parts, text)
    if c.comp_items:
        _render_competitors(c, parts, text, numbered=True)
    _render_technical(c, parts, text, numbered=True)
    _render_technical(c, parts, text, numbered=True, group=TOPIC_MEASUREMENT)
    if c.cred_items:
        _render_technical(c, parts, text, numbered=True, group=TOPIC_CREDIBILITY)
    if c.paid:
        _render_content(c, parts, text, numbered=True)
        _render_ugc(c, parts, text, numbered=True)
        _render_directories(c, parts, text, numbered=True)
    return _finish(c, parts, text, subject=subject, preheader=subject, cta_content="cta", topic=TOPIC_ALL)


# ---------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------

_ES = {
    "title": "Digest GEO de {brand}",
    "title_technical": "Base técnica de {brand}",
    "title_ugc": "Consigue menciones sobre tu marca",
    "title_content": "Contenido que le falta a {brand}",
    "title_directories": "Directorios donde {brand} debería estar",
    "site_line": "Sitio analizado: {site}",
    "vs_prev": "vs. la semana pasada",
    "title_measurement": "Mejorar las mediciones de {brand}",
    "title_credibility": "Credibilidad de {brand} y su blog",
    "cred_title": "Credibilidad y blog",
    "cred_sub": "Quién está detrás del sitio y cómo están armados los artículos.",
    "fixed_title": "Lo que resolviste desde el último digest",
    "tech_title": "Base técnica",
    "tech_sub": "Lo que ya tienes bien y lo que falta. Sin esto, el resto rinde menos.",
    "measure_title": "Medición",
    "measure_sub": "Analítica y consolas de búsqueda: lo que ya tienes conectado y lo que falta.",
    "to_fix": "Qué hay que arreglar",
    "reviewed_ok": "Lo que CreceRank revisó y está bien",
    "ok": "OK",
    "done_by_you": "Marcado como hecho.",
    "unknown": "No pudimos verificarlo (la home no respondió).",
    "unconfirmed": "No se ve desde afuera (DNS o import). Si ya lo tienes, márcalo como hecho en la app; si no: {action}",
    "ugc_title": "Dónde comentar esta semana",
    "ugc_sub": "Contenido que las IAs ya citan al responder tus prompts. Un comentario útil ahí vale más que diez posts propios.",
    "content_title": "Contenido que te falta",
    "content_sub": "Tus keywords principales sin una página propia que las IAs puedan citar. Respeta la intención de búsqueda.",
    "searches": "búsquedas/mes",
    "no_volume": "sin dato de volumen",
    "difficulty": "dificultad",
    "no_difficulty": "sin dato de dificultad",
    "status_gap": "sin página propia",
    "status_weak": "tienes página pero no rankea",
    "what_to_do": "Qué hacer",
    "why": "Por qué importa",
    "format": "Formato",
    "headlines": "Titulares sugeridos para la página nueva",
    "headlines_weak": "H1/títulos para renovar esa página",
    "covered": "Ya cubres: {kws}.",
    "dir_title": "Directorios donde deberías estar",
    "dir_sub": "Las IAs citan estos sitios al responder tus prompts y tu marca no aparece.",
    "dir_cta": "Alta / reclamar perfil",
    "dir_contact": "Pedir el alta por su página de contacto",
    "dir_email": "Correo",
    "dir_no_contact": "Entra al sitio y busca “Submit”, “Contact” o “Agregar empresa”.",
    "dir_already": "Ya estás en: {names}.",
    "dir_already_title": "Donde ya estás",
    "dir_method": "Verificado por backlinks ({provider}): un directorio cuenta como “ya estás” si enlaza a tu sitio.",
    "cta": "Ver más accionables para mejorar mi GEO",
    "trial_days_n": "Te quedan {n} días de prueba.",
    "trial_days_1": "Te queda 1 día de prueba.",
    "trial_days_0": "Tu prueba termina hoy.",
    "trial_days_unknown": "Estás en el período de prueba.",
    "trial_upgrade": "Si quieres seguir recibiendo estas recomendaciones, súmate a uno de nuestros planes.",
    "outro": "Marca cada accionable como hecho en la app: la semana que viene te mostramos qué cambió en tu visibilidad.",
    "reason_label": "Por qué te lo recomendamos:",
    "reason_technical": "Los bots de ChatGPT, Gemini y Perplexity entran a {site} igual que Google. Si robots.txt los bloquea, falta el sitemap o el contenido solo se ve con JavaScript, no pueden leer ni citar a {brand}.\n\nEsto va primero: sin acceso, el resto del trabajo GEO no se ve.",
    "reason_measurement": "Lo que no se mide, no se puede mejorar. Con todo configurado desde el principio vas a ver si cada mejora se traduce en resultados reales.\n\nLa medición de visitas (conectada a CreceRank) muestra el tráfico que te mandan las IAs; registrar el sitio en Google y en Microsoft muestra cómo te leen esos buscadores (ChatGPT se apoya mucho en el de Microsoft).",
    "reason_credibility": "La IA elige a quién citar como lo haría un lector desconfiado: mira quién está detrás del sitio y quién firma cada artículo.\n\nRevisamos {site} y {n} artículo(s) recientes del blog: sobre nosotros, privacidad, autor, índice, resumen, FAQ, jerarquía de títulos, URL y velocidad.",
    "reason_credibility_noblog": "La IA elige a quién citar como lo haría un lector desconfiado: mira quién está detrás del sitio antes de recomendarlo.\n\nRevisamos en {site} las páginas de “Sobre nosotros” y privacidad. No encontramos artículos de blog en el sitemap, así que esa parte no se evaluó.",
    "reason_ugc": "Hoy la IA usa redes sociales y foros para saber si la gente habla de {brand}. En CreceRank sabemos qué fuentes utiliza y te damos el link directo para comentar ahí mismo.\n\nQue el comentario no sea spam ni venta: tiene que aportar valor sobre el tema del que se está hablando.",
    "reason_content": "Tomamos las keywords que definiste en el setup y buscamos en el sitemap de {site} si hay una página para cada una y si aparece en el Top 10 de Google.\n\nSin página propia, las IAs no tienen nada tuyo que citar.",
    "reason_content_kws": "Tomamos las keywords que definiste en el setup ({kws}) y buscamos en el sitemap de {site} si hay una página para cada una y si aparece en el Top 10 de Google.\n\nSin página propia, las IAs no tienen nada tuyo que citar.",
    "reason_directories": "Miramos qué directorios y comparadores citan las IAs al responder tus prompts y, con datos de backlinks, cuáles ya enlazan al sitio de {brand}.\n\nEstar en los que faltan es la forma más rápida de aparecer en esas respuestas.",
    "video_title": "Cómo hacerlo, en video",
    "video_sub": "Paso a paso para resolver lo de este mail.",
    "video_alt": "Video: cómo hacerlo paso a paso",
    "video_cta": "Ver el video en YouTube",
    "video_placeholder": "Video paso a paso (muy pronto)",
    "title_competitors": "Quién aparece arriba de {brand} en la IA",
    "title_competitors_lead": "Qué hacen mejor tus competidores (aunque {brand} va 1º)",
    "reason_competitors": "Al responder tus prompts, las IAs nombran a {names} más veces que a {brand}. Comparamos sus sitios con el tuyo en autoridad, Google, contenido, técnica y redes.\n\nAbajo: qué tienen ellos que tú todavía no, y qué hacer primero.",
    "reason_competitors_lead": "En el conjunto de prompts {brand} aparece más que nadie. Igual comparamos a {names}: en algunos prompts concretos y en su sitio todavía te sacan ventaja.\n\nAbajo: dónde te ganan y qué copiar primero.",
    "reason_competitors_none": "Miramos qué competidores nombran las IAs al responder tus prompts y los comparamos con {brand}.\n\nEsta semana ninguno aparece más veces que tú: sigue con el resto de los accionables para mantener la ventaja.",
    "comp_title": "Competidores que aparecen arriba",
    "comp_title_lead": "Aunque vas primero, esto hacen mejor",
    "comp_sub": "Estas empresas compiten contigo y la IA las nombra más. Esto es lo que tienen y tú no.",
    "comp_sub_lead": "Nadie te supera en visibilidad total, pero sí en prompts sueltos o en autoridad, Google, contenido, técnica o redes.",
    "comp_head": "{name} aparece en el {vis}% de las respuestas; {brand}, en el {brand_vis}%.",
    "comp_head_lead": "{name} aparece en el {vis}% de las respuestas (tú {brand_vis}%). Te gana en lo de abajo.",
    "comp_why": "Por qué aparece arriba",
    "comp_why_lead": "Dónde te saca ventaja",
    "comp_tip": "Qué hacer",
    "comp_no_reasons": "No encontramos una ventaja clara en los datos: la diferencia viene de menciones y contenido en terceros (reviews, foros, prensa).",
    "comp_none": "Esta semana ningún competidor con dominio conocido aparece más veces que tú en las respuestas de la IA.",
    "comp_table_title": "Comparativa",
    "comp_table_note": "DR: Ahrefs (o estimado con DataForSEO). Dominios/backlinks: DataForSEO. Google: keywords orgánicas y visitas estimadas/mes. PageSpeed: Lighthouse móvil.",
    "metric": "Métrica",
    "metric_domain_rating": "Autoridad (DR)",
    "metric_referring_domains": "Dominios que enlazan",
    "metric_backlinks": "Backlinks",
    "metric_organic_traffic": "Visitas desde Google/mes",
    "metric_organic_keywords": "Keywords en Google",
    "metric_pages": "Páginas (sitemap)",
    "metric_technical_ok": "Checks técnicos OK",
    "metric_social_platforms": "Redes enlazadas",
    "metric_pagespeed": "PageSpeed móvil",
}
_EN = {
    "title": "{brand} GEO digest",
    "title_technical": "{brand} technical basics",
    "title_ugc": "Get mentions of your brand",
    "title_content": "Content {brand} is missing",
    "title_directories": "Directories where {brand} should be listed",
    "site_line": "Site analyzed: {site}",
    "vs_prev": "vs. last week",
    "title_measurement": "Improve {brand}'s measurement",
    "title_credibility": "{brand}'s credibility and blog",
    "cred_title": "Credibility and blog",
    "cred_sub": "Who is behind the site and how the articles are built.",
    "fixed_title": "What you fixed since the last digest",
    "tech_title": "Technical basics",
    "tech_sub": "What you already have right and what is missing. Without this, everything else underperforms.",
    "measure_title": "Measurement",
    "measure_sub": "Analytics and search consoles: what you already have connected and what is missing.",
    "to_fix": "What to fix",
    "reviewed_ok": "What CreceRank reviewed and looks good",
    "ok": "OK",
    "done_by_you": "Marked as done.",
    "unknown": "Could not verify (homepage did not respond).",
    "unconfirmed": "Not visible from outside (DNS or import). If you already have it, mark it done in the app; if not: {action}",
    "ugc_title": "Where to comment this week",
    "ugc_sub": "Content AI assistants already cite when answering your prompts. One useful comment there beats ten posts of your own.",
    "content_title": "Content you are missing",
    "content_sub": "Your main keywords without a page of yours that AI can cite. Match the search intent.",
    "searches": "searches/mo",
    "no_volume": "no volume data",
    "difficulty": "difficulty",
    "no_difficulty": "no difficulty data",
    "status_gap": "no page of yours",
    "status_weak": "you have a page but it does not rank",
    "what_to_do": "What to do",
    "why": "Why it matters",
    "format": "Format",
    "headlines": "Suggested headlines for the new page",
    "headlines_weak": "H1/titles to refresh that page",
    "covered": "Already covered: {kws}.",
    "dir_title": "Directories you should be in",
    "dir_sub": "AI assistants cite these sites when answering your prompts and your brand is not there.",
    "dir_cta": "Sign up / claim profile",
    "dir_contact": "Request a listing via their contact page",
    "dir_email": "Email",
    "dir_no_contact": "Open the site and look for “Submit”, “Contact” or “Add business”.",
    "dir_already": "Already listed in: {names}.",
    "dir_already_title": "Where you are already listed",
    "dir_method": "Verified via backlinks ({provider}): a directory counts as “listed” if it links to your site.",
    "cta": "See more actionables to improve my GEO",
    "trial_days_n": "You have {n} days left on your trial.",
    "trial_days_1": "You have 1 day left on your trial.",
    "trial_days_0": "Your trial ends today.",
    "trial_days_unknown": "You are on a free trial.",
    "trial_upgrade": "If you want to keep getting these recommendations, join one of our plans.",
    "outro": "Mark each actionable as done in the app: next week we show you what changed in your visibility.",
    "reason_label": "Why we recommend this:",
    "reason_technical": "ChatGPT, Gemini and Perplexity bots visit {site} just like Google does. If robots.txt blocks them, the sitemap is missing or content only shows with JavaScript, they cannot read or cite {brand}.\n\nThis comes first: without access, the rest of your GEO work is invisible.",
    "reason_measurement": "What is not measured cannot be improved. With everything set up from the start you will see whether each improvement turns into real results.\n\nVisit tracking (connected to CreceRank) shows the traffic AI sends you; registering the site with Google and Microsoft shows how those search engines read you (ChatGPT leans heavily on Microsoft’s).",
    "reason_credibility": "AI picks whom to cite like a sceptical reader would: it looks at who is behind the site and who signs each article.\n\nWe checked {site} and {n} recent blog article(s): about page, privacy, author, table of contents, summary, FAQ, heading hierarchy, URL and speed.",
    "reason_credibility_noblog": "AI picks whom to cite like a sceptical reader would: it looks at who is behind the site before recommending it.\n\nWe checked the “About us” and privacy pages on {site}. We found no blog articles in the sitemap, so that part was not evaluated.",
    "reason_ugc": "Today AI relies on social networks and forums to find out whether people talk about {brand}. At CreceRank we know which sources it uses and give you the direct link to comment right there.\n\nThe comment must not be spam or a sales pitch: it has to add value on the topic being discussed.",
    "reason_content": "We took the keywords you defined in setup and checked the {site} sitemap for a page on each one and whether it appears in Google's Top 10.\n\nWithout a page of your own, AI has nothing of yours to cite.",
    "reason_content_kws": "We took the keywords you defined in setup ({kws}) and checked the {site} sitemap for a page on each one and whether it appears in Google's Top 10.\n\nWithout a page of your own, AI has nothing of yours to cite.",
    "reason_directories": "We looked at which directories and comparison sites AI cites when answering your prompts and, using backlink data, which ones already link to {brand}'s site.\n\nGetting into the missing ones is the fastest way to show up in those answers.",
    "video_title": "How to do it, on video",
    "video_sub": "Step by step to solve what is in this email.",
    "video_alt": "Video: step-by-step walkthrough",
    "video_cta": "Watch the video on YouTube",
    "video_placeholder": "Step-by-step video (coming soon)",
    "title_competitors": "Who AI ranks above {brand}",
    "title_competitors_lead": "What competitors still do better (even though {brand} is #1)",
    "reason_competitors": "When answering your prompts, AI names {names} more often than {brand}. We compared their sites with yours on authority, Google, content, technical health and social.\n\nBelow: what they have that you do not yet, and what to do first.",
    "reason_competitors_lead": "Across all prompts {brand} is named more than anyone. We still compared {names}: on some individual prompts and on their sites they still beat you.\n\nBelow: where they win and what to copy first.",
    "reason_competitors_none": "We looked at which competitors AI names when answering your prompts and compared them with {brand}.\n\nThis week none of them shows up more often than you: keep working the other actionables to stay ahead.",
    "comp_title": "Competitors ranking above you",
    "comp_title_lead": "You lead overall — here is where they still win",
    "comp_sub": "These companies compete with you and AI names them more. Here is what they have that you do not.",
    "comp_sub_lead": "Nobody outranks you on overall visibility, but they still beat you on specific prompts or on authority, Google, content, technical health or social.",
    "comp_head": "{name} appears in {vis}% of answers; {brand} in {brand_vis}%.",
    "comp_head_lead": "{name} appears in {vis}% of answers (you {brand_vis}%). They still beat you on what follows.",
    "comp_why": "Why it ranks above you",
    "comp_why_lead": "Where they still beat you",
    "comp_tip": "What to do",
    "comp_no_reasons": "No clear edge in the data: the gap comes from third-party mentions and content (reviews, forums, press).",
    "comp_none": "This week no competitor with a known domain appears more often than you in AI answers.",
    "comp_table_title": "Side by side",
    "comp_table_note": "DR: Ahrefs (or estimated with DataForSEO). Domains/backlinks: DataForSEO. Google: organic keywords and estimated visits/month. PageSpeed: Lighthouse mobile.",
    "metric": "Metric",
    "metric_domain_rating": "Authority (DR)",
    "metric_referring_domains": "Linking domains",
    "metric_backlinks": "Backlinks",
    "metric_organic_traffic": "Google visits/month",
    "metric_organic_keywords": "Google keywords",
    "metric_pages": "Pages (sitemap)",
    "metric_technical_ok": "Technical checks OK",
    "metric_social_platforms": "Social profiles linked",
    "metric_pagespeed": "PageSpeed mobile",
}


def _es(key: str) -> str:
    return _ES[key]


def _en(key: str) -> str:
    return _EN[key]
