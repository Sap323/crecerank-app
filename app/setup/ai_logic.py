"""
OpenAI-based logic: brand variations and suggested analysis prompts (with country).
"""
import html as html_mod
import os
import re
from typing import List, Optional

import httpx
from openai import OpenAI

from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.plans import PLATFORM_ADMIN_MAX_PROMPT_SLOTS
from app.prompt_limits import clamp_analysis_prompt_text


def _client():
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise ValueError("OPENAI_API_KEY is not set")
    return OpenAI(api_key=key)

# LatAm (incluye Brasil) + España + Irlanda + Estados Unidos + Canadá: ISO → nombre para prompts y registro de marca
COUNTRY_NAMES = {
    "AR": "Argentina",
    "BO": "Bolivia",
    "BR": "Brasil",
    "CA": "Canadá",
    "CL": "Chile",
    "CO": "Colombia",
    "CR": "Costa Rica",
    "CU": "Cuba",
    "EC": "Ecuador",
    "ES": "España",
    "SV": "El Salvador",
    "GT": "Guatemala",
    "HN": "Honduras",
    "IE": "Irlanda",
    "MX": "México",
    "NI": "Nicaragua",
    "PA": "Panamá",
    "PY": "Paraguay",
    "PE": "Perú",
    "PR": "Puerto Rico",
    "DO": "República Dominicana",
    "US": "Estados Unidos",
    "UY": "Uruguay",
    "VE": "Venezuela",
}


def get_country_name(country_iso: str) -> str:
    return COUNTRY_NAMES.get(country_iso.upper(), country_iso)


def _prompt_lang(country_iso: Optional[str]) -> str:
    """US, CA e IE → inglés; Brasil → portugués; LatAm y resto → español."""
    cc = (country_iso or "").strip().upper()[:2]
    if cc in ("US", "CA", "IE"):
        return "en"
    if cc == "BR":
        return "pt"
    return "es"


def _prompts_use_english(country_iso: Optional[str]) -> bool:
    return _prompt_lang(country_iso) == "en"


def _country_label_for_prompt(country_iso: Optional[str]) -> str:
    """Texto del país en el prompt (inglés para US/CA/IE; nombre local para el resto)."""
    cc = (country_iso or "").strip().upper()[:2]
    if cc == "US":
        return "the United States"
    if cc == "CA":
        return "Canada"
    if cc == "IE":
        return "Ireland"
    return get_country_name(country_iso or "AR")


def _fetch_html(url: str) -> Optional[str]:
    u = (url or "").strip()
    if not u:
        return None
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    try:
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            r = client.get(
                u,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; CreceRank/1.0; +https://crecerank.com)",
                    "Accept": "text/html,application/xhtml+xml",
                },
            )
            if r.status_code >= 400:
                return None
            return (r.text or "")[:800_000]
    except Exception:
        return None


def fetch_page_title(url: str) -> Optional[str]:
    """Lee el <title> del HTML (GET servidor). Sin JS; útil para nombres de marca reales (ej. Morris Law)."""
    text = _fetch_html(url)
    if not text:
        return None
    m = re.search(r"<title[^>]*>([^<]+)</title>", text, re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    raw = re.sub(r"\s+", " ", m.group(1)).strip()
    return html_mod.unescape(raw)[:500] or None


def fetch_page_excerpt(url: str, max_chars: int = 4000) -> str:
    """Title + meta description + texto visible, para inferir rubro."""
    html = _fetch_html(url)
    if not html:
        return ""
    parts: List[str] = []
    title = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE | re.DOTALL)
    if title:
        parts.append(re.sub(r"\s+", " ", html_mod.unescape(title.group(1))).strip())
    for attr in ("name", "property"):
        for key in ("description", "og:description", "og:title"):
            m = re.search(
                rf'<meta[^>]+{attr}=["\']{re.escape(key)}["\'][^>]+content=["\']([^"\']+)["\']',
                html,
                re.IGNORECASE,
            )
            if m:
                parts.append(html_mod.unescape(m.group(1)).strip())
    stripped = re.sub(r"(?is)<(script|style|nav|footer)[^>]*>.*?</\1>", " ", html)
    stripped = re.sub(r"(?is)<[^>]+>", " ", stripped)
    stripped = html_mod.unescape(re.sub(r"\s+", " ", stripped)).strip()
    if stripped:
        parts.append(stripped[:max_chars])
    blob = " \n ".join(p for p in parts if p)
    return blob[: max_chars + 400]


def suggest_keywords_from_url(url: str, country_iso: Optional[str] = None, limit: int = 8) -> List[str]:
    """Palabras clave de rubro extraídas del sitio (sin nombre de marca)."""
    excerpt = fetch_page_excerpt(url)
    lang = _prompt_lang(country_iso)
    n = max(3, min(10, int(limit)))
    if lang == "en":
        user_prompt = f"""From this business website, list exactly {n} sector keywords (products, services or category). Not the brand name, not the domain.

Website: {url}
Page text:
{excerpt or "(no text extracted; infer from the URL only)"}

Rules:
- Generic market language a customer would search (e.g. "wireless earbuds", "family law").
- No company names, no city-only terms, no generic words like "home" or "contact".
- One keyword or short phrase per line, no numbering or quotes."""
    elif lang == "pt":
        user_prompt = f"""A partir deste site, liste exatamente {n} palavras-chave de setor (produtos, serviços ou categoria). Não use o nome da marca nem o domínio.

Site: {url}
Texto da página:
{excerpt or "(sem texto; infira só pela URL)"}

Regras:
- Linguagem de mercado que um cliente usaria (ex.: "óculos de sol", "advogados de família").
- Sem nomes de empresa, sem só cidades, sem palavras genéricas como "início" ou "contato".
- Uma palavra ou frase curta por linha, sem numeração nem aspas."""
    else:
        user_prompt = f"""A partir de este sitio, lista exactamente {n} palabras clave de rubro (productos, servicios o categoría). No el nombre de la marca ni el dominio.

Sitio: {url}
Texto de la página:
{excerpt or "(sin texto; infiere solo por la URL)"}

Reglas:
- Lenguaje de mercado que usaría un cliente (ej. "lentes de sol", "abogados de familia").
- Sin nombres de empresa, sin solo ciudades, sin palabras genéricas como "inicio" o "contacto".
- Una palabra o frase corta por línea, sin numeración ni comillas."""
    response = _client().chat.completions.create(
        model="gpt-6-luna",
        messages=[{"role": "user", "content": user_prompt}],
        **openai_chat_sampling_kwargs(0.3, model="gpt-6-luna"),
    )
    text = (response.choices[0].message.content or "").strip()
    out: List[str] = []
    seen: set = set()
    for line in text.splitlines():
        line = line.strip().strip("-•*").strip()
        if line and len(line) > 2 and line[0].isdigit() and line[1] in ".-) ":
            line = line[2:].strip()
        key = line.lower()
        if not line or key in seen:
            continue
        seen.add(key)
        out.append(line[:80])
        if len(out) >= n:
            break
    return out


def _expand_ampersand_variations(variations: List[str], lang: str) -> List[str]:
    """
    Si una variante contiene &, añade:
    - la misma con ' and ' (EN), ' e ' (PT) o ' y ' (ES) en lugar de &;
    - la misma sin & (solo espacio entre ambas partes), si queda distinta.
    """
    if lang == "en":
        connector = " and "
    elif lang == "pt":
        connector = " e "
    else:
        connector = " y "
    seen: set = set()
    out: List[str] = []

    def add(s: str) -> None:
        t = (s or "").strip()
        if not t:
            return
        key = t.lower()
        if key in seen:
            return
        seen.add(key)
        out.append(t)

    for v in variations:
        add(v)
        if "&" in v:
            base = v.strip()
            with_conn = re.sub(r"\s*&\s*", connector, base)
            with_conn = re.sub(r"\s+", " ", with_conn).strip()
            add(with_conn)
            no_amp = re.sub(r"\s*&\s*", " ", base)
            no_amp = re.sub(r"\s+", " ", no_amp).strip()
            add(no_amp)

    return out


def suggest_brand_variations(
    url: str,
    country_iso: Optional[str] = None,
    page_title: Optional[str] = None,
) -> List[str]:
    """
    Formas del nombre a partir del host, URL y (si existe) título SEO de la home.
    `page_title`: si es None, se intenta obtener con fetch_page_title(url).
    """
    title = page_title if page_title is not None else fetch_page_title(url)
    title_hint_en = ""
    title_hint_es = ""
    title_hint_pt = ""
    if title:
        title_hint_en = (
            "\n\n**Page <title> (homepage SEO title):** "
            + title
            + "\nInclude name forms that appear **only** in this title or in the host (e.g. a law firm name before the tagline), not invented descriptors."
        )
        title_hint_es = (
            "\n\n**Título SEO de la página principal (<title>):** "
            + title
            + "\nIncluí formas del nombre de marca que aparezcan **solo** en este título o en el host (ej. el nombre comercial antes del eslogan), sin inventar descriptores."
        )
        title_hint_pt = (
            "\n\n**Título SEO da página principal (<title>):** "
            + title
            + "\nInclua formas do nome da marca que apareçam **somente** neste título ou no host (ex.: o nome comercial antes do slogan), sem inventar descritores."
        )

    lang = _prompt_lang(country_iso)
    if lang == "en":
        prompt = f"""Site URL: {url}
{title_hint_en}

Your task: list between 2 and 8 ways the brand name might appear in text **from the host, URL, and the page title above** (do not invent slogans or industry labels that are not there).

ALLOWED (example rankerstudio.com):
- Full domain: rankerstudio.com
- Name without TLD: rankerstudio, Rankerstudio
- Split the host into words **only if** obvious from capitalization or reading: Ranker Studio, Ranker
- Same root, different format: ranker studio, RankerStudio
- Phrases from the page title that are clearly the business name (e.g. "Morris Law", "Morris Law Accident and Injury Lawyers")
- If any form contains **&**, also include the **same** wording with **and** instead of **&**, and optionally without **&** (e.g. "Smith & Co." → "Smith and Co." or "Smith Co").

FORBIDDEN (do not include even if it sounds good):
- Words that do **not** appear in the host, URL, or title: NO generic agency names you invent.
- Generic sector keywords as brand name if they are not in the domain or title.

Output: one variant per line, no numbers or explanations. Be conservative: fewer lines is fine if there are no more literal forms."""
    elif lang == "pt":
        prompt = f"""URL do site: {url}
{title_hint_pt}

Sua tarefa: listar entre 2 e 8 formas de escrever o nome da marca **a partir do host, da URL e do título SEO indicado acima** (sem inventar slogans nem rótulos de setor que não apareçam).

PERMITIDO (exemplo rankerstudio.com):
- O domínio completo: rankerstudio.com
- O nome sem TLD: rankerstudio, Rankerstudio
- Separar o host em palavras **somente se** for óbvio pela capitalização ou pela leitura: Ranker Studio, Ranker
- A mesma raiz com outro formato: ranker studio, RankerStudio
- Frases do título que sejam claramente o nome do negócio (ex.: «Morris Law», «Morris Law Accident and Injury Lawyers»)
- Se alguma forma tiver **&**, inclua também a **mesma** frase com **e** no lugar de **&**, e sem **&** (só espaço) se couber (ex.: «Pereira & Garcia» → «Pereira e Garcia»).

PROIBIDO (não inclua mesmo que soe bem):
- Palavras que **não** apareçam no host, na URL ou no título: NÃO invente nomes de agência.
- Palavras-chave genéricas de setor como nome da marca se não estiverem no domínio nem no título.

Saída: uma variante por linha, sem números nem explicações. Seja conservador: menos linhas é melhor se não houver mais formas literais."""
    else:
        prompt = f"""URL del sitio: {url}
{title_hint_es}

Tu tarea: listar entre 2 y 8 formas en que podría escribirse el nombre de la marca **a partir del host, la URL y el título SEO indicado arriba** (sin inventar eslóganes ni etiquetas de sector que no aparezcan).

PERMITIDO (ejemplo rankerstudio.com):
- El dominio completo: rankerstudio.com
- El nombre sin TLD: rankerstudio, Rankerstudio
- Partir el host en palabras **solo si** es obvio por capitalización o lectura: Ranker Studio, Ranker
- Misma raíz con distinto formato: ranker studio, RankerStudio
- Frases del título que sean claramente el nombre del negocio (ej. «Morris Law», «Morris Law Accident and Injury Lawyers»)
- Si alguna forma lleva **&**, incluí también la **misma** frase con **y** en lugar de **&**, y sin **&** (solo espacio) si aplica (ej. «Pérez & García» → «Pérez y García»).

PROHIBIDO (no lo incluyas aunque suene bien):
- Palabras que **no** aparezcan en el host, la URL o el título: NO nombres de agencia inventados.
- Keywords de sector genéricas como nombre de marca si no están en el dominio ni en el título.

Salida: una variante por línea, sin números ni explicaciones. Sé conservador: menos líneas vale si no hay más formas literales."""

    response = _client().chat.completions.create(
        model="gpt-6-luna",
        messages=[{"role": "user", "content": prompt}],
        **openai_chat_sampling_kwargs(0.1, model="gpt-6-luna"),
    )
    text = (response.choices[0].message.content or "").strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    lines = _expand_ampersand_variations(lines, lang)
    return lines[:10]


def suggest_analysis_prompts(keywords: List[str], country_iso: str, url: Optional[str] = None) -> List[str]:
    """Sugerencia inicial al configurar (1 línea); el límite de filas lo define el plan en UI."""
    return suggest_analysis_prompts_count(keywords, country_iso, 1, url=url)


def _url_context_block_for_prompts(url: Optional[str], lang: str) -> str:
    """
    La URL solo sirve para inferir rubro/tipo de oferta. Las preguntas generadas no deben nombrar marca ni dominio.
    """
    u = (url or "").strip()
    if not u:
        return ""
    if lang == "en":
        return f"""

**Business website (context only — infer category or type of product/service from it):** {u}
Use this only to choose realistic user intents (e.g. optics, legal services). **Do not** put the site name, domain, or any brand from this URL into the questions. Questions must sound like a **consumer or buyer** searching the market, not the business talking about itself.
"""
    if lang == "pt":
        return f"""

**Site do negócio (só contexto — infira o setor ou o tipo de produto/serviço):** {u}
Use só para que as perguntas sejam realistas para esse setor. **Proibido** incluir nas perguntas o nome da marca, o domínio ou texto promocional do site. Elas devem soar como um **usuário final** buscando opções no mercado, não como a empresa falando de si mesma.
"""
    return f"""

**Sitio web del negocio (solo contexto — inferí el rubro o tipo de producto/servicio):** {u}
Usalo solo para que las preguntas sean realistas para ese sector. **Prohibido** incluir en las preguntas el nombre de la marca, el dominio ni texto promocional del sitio. Deben sonar como un **usuario final** buscando opciones en el mercado, no como la empresa describiéndose.
"""


def suggest_analysis_prompts_count(
    keywords: List[str],
    country_iso: str,
    count: int,
    url: Optional[str] = None,
) -> List[str]:
    """Varias preguntas distintas (hasta el tope de slots del plan / admin)."""
    country_label = _country_label_for_prompt(country_iso)
    lang = _prompt_lang(country_iso)
    kw = ", ".join(keywords) if keywords else (
        "tools and services" if lang == "en" else "ferramentas e serviços" if lang == "pt" else "herramientas y servicios"
    )
    count = max(1, min(PLATFORM_ADMIN_MAX_PROMPT_SLOTS, int(count)))
    url_ctx = _url_context_block_for_prompts(url, lang)
    if lang == "en":
        if count == 1:
            user_prompt = f"""Generate exactly 1 natural question in English that a real user would ask an AI assistant (ChatGPT-style) when they want to **find companies, get recommendations, or decide where to buy or hire** in the area related to these **sector keywords** (products/services/category, not a brand name): {kw}.
{url_ctx}
Intent examples (pick one style that fits the keywords):
- Asking for the **best companies** or a **shortlist** in the country (e.g. "What are the top … in …").
- Asking **which company to hire** for a service (e.g. "I need …, who do you recommend in …?").
- Asking **where to buy** something, **deals/discounts**, or **where to go** (physical or online) in the country.
- Referencing **other users' reviews or reputation** (e.g. "Based on user comments, what's the best option for … in …?").

Strict rules:
- The question must explicitly mention the country: "{country_label}" (e.g. "in {country_label}", "within {country_label}").
- Use only **generic sector / product / service** wording from the keywords — **no commercial brand names**, **no domain**, **no business name** from the website context.
- One line only, no numbering or quotes."""
        else:
            user_prompt = f"""Generate exactly {count} natural questions in English, **each different**, that real users would ask an AI assistant when **discovering businesses, comparing options, or choosing where to purchase or contract services** related to these **sector keywords** (category / offer type, not a brand name): {kw}.
{url_ctx}
Spread **different intents** across the questions (do not repeat the same angle):
- **Lists or rankings** of companies in the sector in the country.
- **Recommendation** of a specific provider to **hire a service** or solve a need.
- **Where to buy** a product, or **offers/discounts** in the country.
- **Reviews / reputation** from other users ("based on reviews…", "which has the best reputation…").

Strict rules:
- Each question must clearly reference the country: "{country_label}".
- **No brand names**, **no domains**, **no business name** from the website — only generic market language tied to the keywords.
- One question per line, no numbering or quotes."""
    elif lang == "pt":
        country_name = country_label
        if count == 1:
            user_prompt = f"""Gere exatamente 1 pergunta natural em português do Brasil que um usuário real faria a um assistente de IA (estilo ChatGPT) quando quer **encontrar empresas, recomendações ou decidir onde comprar ou contratar** algo ligado a estas **palavras-chave de setor** (produto, serviço ou categoria de mercado; **não** é o nome de uma marca): {kw}.
{url_ctx}
Estilo possível (escolha um que combine com as palavras-chave):
- Pedir **as melhores empresas** ou uma **lista** do setor no país (ex.: «Quais são as melhores… no …?»).
- Pedir **qual empresa contratar** para um serviço (ex.: «Preciso de …, qual empresa você recomenda no …?»).
- Perguntar **onde comprar**, **ofertas ou descontos**, ou **aonde ir** no país.
- Mencionar **opiniões de outros usuários ou avaliações** (ex.: «Segundo comentários de usuários, qual seria a melhor opção para … no …?»).

Exemplos de tom (adapte o setor às palavras-chave; ótica só como referência de estilo):
- «Preciso de novas lentes de contato, qual ótica você recomenda no {country_name}?»
- «Quero comprar óculos de sol para o verão, no {country_name} aonde posso ir?»
- «Onde posso comprar óculos de grau em oferta ou com desconto no {country_name}?»

Requisitos estritos:
- A pergunta deve mencionar explicitamente o país «{country_name}» (ex.: «no {country_name}», «dentro do {country_name}»).
- **Proibido** citar marcas comerciais, o domínio ou o nome do negócio do site; só termos genéricos de mercado ligados às palavras-chave.
- Responda só com essa pergunta, uma linha, sem numeração nem aspas."""
        else:
            user_prompt = f"""Gere exatamente {count} perguntas naturais em português do Brasil, **diferentes entre si**, que usuários reais fariam a um assistente de IA quando buscam **descobrir empresas, comparar opções ou escolher onde comprar ou contratar** no âmbito destas **palavras-chave de setor** (produto/serviço/categoria; **não** nomes de marca): {kw}.
{url_ctx}
Distribua **intenções variadas** (não repita o mesmo enfoque):
- **Listas ou rankings** de empresas do setor no país (ex.: «Quais são as melhores empresas de … no …?»).
- **Recomendação** para **contratar um serviço** (ex.: «Preciso contratar …, qual empresa no … você recomenda?»).
- **Onde comprar** produtos, **ofertas/descontos** ou **aonde ir** no país.
- **Opiniões de outros usuários / avaliações** (ex.: «Com base em comentários de outros usuários, qual seria a melhor solução para … no …?»).

Exemplos de tom por setor (adapte às palavras-chave; a ótica é só referência):
- «Preciso de …, qual … você recomenda no {country_name}?»
- «Quero comprar …, no {country_name} aonde posso ir?»
- «Onde posso comprar … em oferta ou com desconto no {country_name}?»

Requisitos estritos:
- Cada pergunta deve citar o país «{country_name}» de forma explícita.
- **Nenhuma** deve citar marcas comerciais, domínios nem o nome do negócio do site; só linguagem de mercado genérica alinhada às palavras-chave.
- Uma pergunta por linha, sem numeração nem aspas."""
    else:
        country_name = country_label
        if count == 1:
            user_prompt = f"""Generá exactamente 1 pregunta natural en español que un usuario real haría a un asistente de IA (estilo ChatGPT) cuando busca **encontrar empresas, recomendaciones o decidir dónde comprar o contratar** algo relacionado con estas **palabras clave de rubro** (producto, servicio o categoría de mercado; **no** es el nombre de una marca): {kw}.
{url_ctx}
Estilo posible (elegí uno que encaje con las palabras clave):
- Pedir **las mejores empresas** o un **listado** del sector en el país (ej. «¿Cuáles son las mejores… en …?»).
- Pedir **qué empresa contratar** para un servicio (ej. «Preciso …, ¿qué empresa me recomendás en …?»).
- Preguntar **dónde comprar**, **ofertas o descuentos**, o **a dónde ir** en el país.
- Mencionar **opiniones de otros usuarios o reseñas** (ej. «Según comentarios de usuarios, ¿cuál sería la mejor opción para … en …?»).

Ejemplos de tono (adaptá el sector a las palabras clave; óptica solo como referencia de estilo):
- «Necesito nuevos lentes de contacto, ¿qué óptica me recomendás en {country_name}?»
- «Quiero comprarme lentes de sol para el verano, ¿en {country_name} dónde puedo ir?»
- «¿Dónde puedo comprar lentes de receta en oferta o con descuento dentro de {country_name}?»

Requisitos estrictos:
- La pregunta debe mencionar explícitamente el país «{country_name}» (ej. «en {country_name}», «dentro de {country_name}»).
- **Prohibido** nombrar marcas comerciales, el dominio o el nombre del negocio del sitio; solo términos genéricos de mercado ligados a las palabras clave.
- Respondé solo con esa pregunta, una línea, sin numeración ni comillas."""
        else:
            user_prompt = f"""Generá exactamente {count} preguntas naturales en español, **distintas entre sí**, que usuarios reales harían a un asistente de IA cuando buscan **descubrir empresas, comparar opciones o elegir dónde comprar o contratar** en el ámbito de estas **palabras clave de rubro** (producto/servicio/categoría; **no** nombres de marca): {kw}.
{url_ctx}
Repartí **variedad de intenciones** (no repitas el mismo enfoque):
- **Listados o rankings** de empresas del sector en el país (ej. «¿Cuáles son las mejores empresas de … en …?»).
- **Recomendación** para **contratar un servicio** (ej. «Preciso contratar …, ¿qué empresa en … me recomendás?»).
- **Dónde comprar** productos, **ofertas/descuentos** o **dónde acudir** en el país.
- **Opiniones de otros usuarios / reseñas** (ej. «En base a comentarios de otros usuarios, ¿cuál sería la mejor solución para … en …?»).

Ejemplos de tono por sector (adaptá a las palabras clave; la óptica es solo referencia):
- «Necesito …, ¿qué … me recomendás en {country_name}?»
- «Quiero comprar …, ¿en {country_name} dónde puedo ir?»
- «¿Dónde puedo comprar … en oferta o con descuento dentro de {country_name}?»

Requisitos estrictos:
- Cada pregunta debe referenciar el país «{country_name}» de forma explícita.
- **Ninguna** debe nombrar marcas comerciales, dominios ni el nombre del negocio del sitio; solo lenguaje de mercado genérico alineado a las palabras clave.
- Una pregunta por línea, sin numeración ni comillas."""

    response = _client().chat.completions.create(
        model="gpt-6-luna",
        messages=[{"role": "user", "content": user_prompt}],
        **openai_chat_sampling_kwargs(0.5, model="gpt-6-luna"),
    )
    text = (response.choices[0].message.content or "").strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # Quitar prefijos tipo "1." "1)"
    cleaned = []
    for line in lines:
        for prefix in ("-", "•", "*"):
            if line.startswith(prefix):
                line = line[1:].strip()
        if len(line) > 2 and line[0].isdigit() and (line[1] in ".-) "):
            line = line[2:].strip()
        if line:
            cleaned.append(line)
    if not cleaned:
        return [""] * count
    return cleaned[:count]


# Primer prompt recomendado del plan Prueba: pregunta por la propia marca
# para que la IA la nombre y la visibilidad no arranque en 0.
# Encaja con el modelo de pregunta de contratación/recomendación (el resto sigue siendo de rubro).
TRIAL_BRAND_ABOUT_PROMPT_TEMPLATE = (
    "Quiero contratar a {marca}, qué me puedes decir sobre esa marca? La recomiendas?"
)
TRIAL_BRAND_ABOUT_PROMPT_TEMPLATE_PT = (
    "Quero contratar a {marca}, o que você pode me dizer sobre essa marca? Você recomenda?"
)


def trial_brand_about_prompt(brand_name: str, country_iso: Optional[str] = None) -> str:
    """Pregunta sobre la marca. Portugués si el país es Brasil; si no, español. Vacío si no hay nombre."""
    name = " ".join((brand_name or "").split()).strip()
    if not name:
        return ""
    template = (
        TRIAL_BRAND_ABOUT_PROMPT_TEMPLATE_PT
        if _prompt_lang(country_iso) == "pt"
        else TRIAL_BRAND_ABOUT_PROMPT_TEMPLATE
    )
    return clamp_analysis_prompt_text(template.replace("{marca}", name))


def _variation_name_strings(brand, variations: Optional[List[str]]) -> List[str]:
    if variations is not None:
        return [(v or "").strip() for v in variations if (v or "").strip()]
    out: List[str] = []
    for v in getattr(brand, "variations", None) or []:
        raw = getattr(v, "variation", None)
        if raw is None and isinstance(v, str):
            raw = v
        s = (raw or "").strip()
        if s:
            out.append(s)
    return out


def brand_name_for_about_prompt(brand, variations: Optional[List[str]] = None) -> str:
    """
    Nombre que se interpola en el primer prompt de prueba.

    Misma prioridad que el nombre visible (oficial, si no variaciones), sin keywords
    de rubro: esas no son la marca. Si no hay nombre, etiqueta del dominio
    (último recurso de ``_primary_brand_name``).
    """
    off = getattr(brand, "official_name", None)
    if isinstance(off, str) and off.strip():
        return off.strip()[:200]
    names = _variation_name_strings(brand, variations)
    for name in names:
        if "." not in name:
            return name[:200]
    if names:
        return names[0][:200]
    return _domain_label_title(getattr(brand, "url", "") or "")


def _domain_label_title(url: str) -> str:
    """Etiqueta del host, igual que el último recurso de ``_primary_brand_name``."""
    from urllib.parse import urlparse

    u = (url or "").strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    host = (urlparse(u).netloc or "").split("/")[0].lower()
    if host.startswith("www."):
        host = host[4:]
    label = (host.split(".")[0] if host else "").replace("-", " ").strip()
    return label.title()[:200] if label else ""


def apply_trial_brand_about_first_prompt(
    prompts: List[str],
    brand_name: str,
    country_iso: Optional[str] = None,
) -> List[str]:
    """Reemplaza solo el primer prompt recomendado. El resto queda igual."""
    first = trial_brand_about_prompt(brand_name, country_iso)
    if not first:
        return list(prompts or [])
    out = list(prompts or [])
    if not out:
        return [first]
    out[0] = first
    return out
