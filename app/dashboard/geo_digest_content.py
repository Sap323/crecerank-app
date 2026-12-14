"""
Digest GEO · content gaps automáticos para las keywords del setup (máx. 4).

Por keyword:
  1. Intención de búsqueda (heurística + OpenAI): informational | commercial | transactional | navigational.
  2. Volumen: Ahrefs primero; si no hay créditos / falla, DataForSEO (Google Ads).
  3. ¿El sitio ya tiene contenido para esa keyword? Sitemap (slug) + SERP (¿la marca aparece en el Top 10?).
  4. Titulares de blog / página según la intención.
"""
from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from app.dashboard.analytics import openai_chat_sampling_kwargs
from app.dashboard import dataforseo_client as dfs
from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    domain_from_brand_url,
    fetch_keywords_explorer_overview,
)
from app.dashboard.content_gap_extract import content_gap_output_english, fold_keyword
from app.dashboard.geo_recommendations import _fetch_url_text, _origin, _xml_looks_like_sitemap
from app.dashboard.scan_api_costs import pricing_config, record_openai_chat_response

logger = logging.getLogger(__name__)

MAX_KEYWORDS = 4
TARGET_RECOMMENDATIONS = 4
KEYWORD_SOURCE_SETUP = "setup"
KEYWORD_SOURCE_DFS = "dfs_suggestion"
KEYWORD_SOURCE_OPENAI = "openai"
_DEFAULT_MODEL = "gpt-6-luna"

INTENT_INFORMATIONAL = "informational"
INTENT_COMMERCIAL = "commercial"
INTENT_TRANSACTIONAL = "transactional"
INTENT_NAVIGATIONAL = "navigational"
INTENTS = (INTENT_INFORMATIONAL, INTENT_COMMERCIAL, INTENT_TRANSACTIONAL, INTENT_NAVIGATIONAL)

STATUS_COVERED = "covered"
STATUS_WEAK = "weak"
STATUS_GAP = "gap"

_INFO_MARKERS = (
    "que es", "qué es", "como ", "cómo ", "guia", "guía", "tutorial", "ejemplo", "ejemplos", "tips",
    "consejos", "por que", "por qué", "para que sirve", "significado", "definicion", "definición",
    "what is", "how to", "how do", "guide", "examples", "why ", "meaning", "definition", "ideas",
    "beneficios", "benefits", "ventajas", "diferencia", "difference",
)
_TRANS_MARKERS = (
    "comprar", "compra", "precio", "precios", "contratar", "cotizacion", "cotización", "presupuesto",
    "barato", "baratos", "oferta", "ofertas", "descuento", "envio", "envío", "delivery", "reservar",
    "reserva", "turno", "alquilar", "alquiler", "buy", "price", "pricing", "cost", "costo", "hire",
    "quote", "cheap", "discount", "book", "order", "near me", "cerca de mi", "cerca de mí", "online",
    "tienda", "shop", "store", "suscripcion", "suscripción", "subscription", "plan", "planes",
)
_COMMERCIAL_MARKERS = (
    "mejor", "mejores", "top", " vs", "versus", "comparativa", "comparacion", "comparación",
    "alternativa", "alternativas", "opiniones", "opinion", "reseña", "reseñas", "review", "reviews",
    "best", "alternatives", "comparison", "ranking", "recomendad", "recommended", "cual elegir",
    "cuál elegir", "which", "agencia", "agencias", "empresa", "empresas", "proveedor", "proveedores",
    "servicio", "servicios", "software", "herramienta", "herramientas", "tool", "tools", "consultor",
    "consultora", "abogado", "clinica", "clínica", "estudio", "agency", "company", "companies",
)
_STOP = frozenset(
    {
        "the", "and", "for", "of", "to", "in", "a", "an", "or", "on", "with", "de", "la", "el", "en",
        "y", "o", "para", "con", "los", "las", "un", "una", "del", "por", "al", "es", "que", "mi",
    }
)


def _model() -> str:
    return (os.getenv("OPENAI_GEO_DIGEST_MODEL") or os.getenv("OPENAI_CONTENT_GAP_MODEL") or _DEFAULT_MODEL).strip()


def _strip_fence(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("```"):
        lines = s.split("\n")[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    return s


# ---------------------------------------------------------------------------
# Keywords del setup
# ---------------------------------------------------------------------------


def select_setup_keywords(brand: Any, *, limit: int = MAX_KEYWORDS) -> List[str]:
    """Keywords del setup de la marca, en el orden guardado, sin duplicados (máx. `limit`)."""
    out: List[str] = []
    seen: set[str] = set()
    for row in getattr(brand, "keywords", None) or []:
        raw = getattr(row, "keyword", row)
        kw = re.sub(r"\s+", " ", str(raw or "").strip())
        if not kw:
            continue
        key = fold_keyword(kw)
        if key in seen:
            continue
        seen.add(key)
        out.append(kw)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Intención
# ---------------------------------------------------------------------------


def classify_intent_heuristic(keyword: str, brand_names: Sequence[str] = ()) -> str:
    k = f" {fold_keyword(keyword)} "
    for name in brand_names or []:
        n = fold_keyword(str(name or ""))
        if len(n) >= 3 and n in k:
            return INTENT_NAVIGATIONAL
    if any(m in k for m in _TRANS_MARKERS):
        return INTENT_TRANSACTIONAL
    if any(m in k for m in _INFO_MARKERS):
        return INTENT_INFORMATIONAL
    if any(m in k for m in _COMMERCIAL_MARKERS):
        return INTENT_COMMERCIAL
    # Frases nominales de sector (“crm para pymes”, “ropa deportiva”) → alguien comparando opciones.
    return INTENT_COMMERCIAL


def resolve_intent(keyword: str, ai_intent: Optional[str], brand_names: Sequence[str] = ()) -> str:
    """OpenAI manda, salvo que diga “navigational” para una keyword que no contiene la marca (falso positivo típico)."""
    heur = classify_intent_heuristic(keyword, brand_names)
    if ai_intent not in INTENTS:
        return heur
    if ai_intent == INTENT_NAVIGATIONAL and heur != INTENT_NAVIGATIONAL:
        return heur
    return ai_intent


def intent_label(intent: str, english: bool) -> str:
    es = {
        INTENT_INFORMATIONAL: "Informacional (quiere aprender)",
        INTENT_COMMERCIAL: "Comercial (compara opciones)",
        INTENT_TRANSACTIONAL: "Transaccional (quiere comprar/contratar)",
        INTENT_NAVIGATIONAL: "Navegacional (busca una marca)",
    }
    en = {
        INTENT_INFORMATIONAL: "Informational (wants to learn)",
        INTENT_COMMERCIAL: "Commercial (comparing options)",
        INTENT_TRANSACTIONAL: "Transactional (ready to buy/hire)",
        INTENT_NAVIGATIONAL: "Navigational (looking for a brand)",
    }
    return (en if english else es).get(intent, intent)


def recommended_page_type(intent: str, english: bool) -> str:
    es = {
        INTENT_INFORMATIONAL: "Artículo de blog / guía",
        INTENT_COMMERCIAL: "Comparativa o listado + página de servicio",
        INTENT_TRANSACTIONAL: "Página de servicio/producto con precios y CTA",
        INTENT_NAVIGATIONAL: "Página de marca clara (home / sobre nosotros)",
    }
    en = {
        INTENT_INFORMATIONAL: "Blog article / guide",
        INTENT_COMMERCIAL: "Comparison or listicle + service page",
        INTENT_TRANSACTIONAL: "Service/product page with pricing and CTA",
        INTENT_NAVIGATIONAL: "Clear brand page (home / about)",
    }
    return (en if english else es).get(intent, "")


def classify_intents_openai(
    keywords: Sequence[str],
    *,
    brand_name: str,
    country_iso: str,
) -> Tuple[Dict[str, str], Optional[str]]:
    """{keyword_fold: intent}. Devuelve ({}, None) si OpenAI no está disponible."""
    kws = [k for k in keywords if str(k or "").strip()]
    if not kws:
        return {}, None
    try:
        from app.setup.ai_logic import _client

        client = _client()
    except Exception as e:
        logger.warning("geo-digest intents: OpenAI unavailable: %s", e)
        return {}, None
    system = (
        "You classify Google search intent. Reply only with valid JSON: "
        '{"intents":[{"keyword":"...","intent":"informational|commercial|transactional|navigational"}]}. '
        "informational = wants to learn; commercial = comparing providers/products before buying; "
        "transactional = ready to buy/hire/book now; navigational = looking for a specific brand."
    )
    user = json.dumps(
        {"brand": brand_name, "country": country_iso, "keywords": kws},
        ensure_ascii=False,
    )
    model = _model()
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            **openai_chat_sampling_kwargs(0, model=model),
        )
        record_openai_chat_response(resp)
        text = (resp.choices[0].message.content or "") if resp.choices else ""
        parsed = json.loads(_strip_fence(text))
        rows = parsed.get("intents") if isinstance(parsed, dict) else parsed
        out: Dict[str, str] = {}
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            kw = fold_keyword(str(row.get("keyword") or ""))
            intent = str(row.get("intent") or "").strip().lower()
            if kw and intent in INTENTS:
                out[kw] = intent
        return out, model
    except Exception:
        logger.exception("geo-digest intents OpenAI failed")
        return {}, None


# ---------------------------------------------------------------------------
# Volumen: Ahrefs → DataForSEO
# ---------------------------------------------------------------------------


def fetch_volumes(keywords: Sequence[str], country_iso: str) -> Dict[str, Any]:
    """
    {by_keyword: {fold: {volume, cpc, provider}}, cost: {...}, warnings: [...]}.
    Ahrefs primero; las keywords sin dato (o si Ahrefs falla / sin créditos) se piden a DataForSEO.
    """
    kws = [k for k in keywords if str(k or "").strip()]
    by_kw: Dict[str, Dict[str, Any]] = {}
    warnings: List[str] = []
    cost = {"ahrefs_units": 0.0, "dfseo_usd": 0.0}
    if not kws:
        return {"by_keyword": by_kw, "cost": cost, "warnings": warnings}

    if ahrefs_api_configured():
        ah = fetch_keywords_explorer_overview(list(kws), country_iso, select="keyword,volume,cpc,difficulty")
        cost["ahrefs_units"] = float(ah.get("units") or 0)
        err = str(ah.get("error") or "")
        if err and not ah.get("items"):
            if "403" in err or "units" in err.lower() or "limit" in err.lower():
                warnings.append("Ahrefs sin créditos (403): volumen tomado de DataForSEO.")
            else:
                warnings.append(f"Ahrefs falló ({err}); volumen tomado de DataForSEO.")
        elif err:
            warnings.append(f"Ahrefs: {err}")
        for it in ah.get("items") or []:
            key = fold_keyword(str(it.get("keyword") or ""))
            if key and it.get("volume") is not None:
                by_kw[key] = {"volume": int(it["volume"]), "cpc": it.get("cpc"), "provider": "ahrefs"}
                if it.get("difficulty") is not None:
                    by_kw[key]["difficulty"] = int(it["difficulty"])
                    by_kw[key]["difficulty_provider"] = "ahrefs"
    else:
        warnings.append("Ahrefs no configurado; se usa DataForSEO.")

    missing = [k for k in kws if fold_keyword(k) not in by_kw]
    if missing and dfs.configured():
        d = dfs.fetch_google_ads_search_volume(missing, country_iso)
        cost["dfseo_usd"] = float(d.get("cost_usd") or 0)
        if d.get("error"):
            warnings.append(f"DataForSEO: {d['error']}")
        for it in d.get("items") or []:
            key = fold_keyword(str(it.get("keyword") or ""))
            if key and key not in by_kw:
                by_kw[key] = {
                    "volume": int(it.get("search_volume") or 0),
                    "cpc": it.get("cpc"),
                    "provider": "dataforseo",
                }
    elif missing and not dfs.configured():
        warnings.append("DataForSEO no configurado; sin volumen para algunas keywords.")
    return {"by_keyword": by_kw, "cost": cost, "warnings": warnings}


def fetch_difficulty(keywords: Sequence[str], country_iso: str, by_kw: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Completa `difficulty` (0–100) en by_kw para las keywords que Ahrefs no trajo, vía DataForSEO Labs."""
    cost = {"dfseo_usd": 0.0}
    warnings: List[str] = []
    missing = [k for k in keywords if (by_kw.get(fold_keyword(k)) or {}).get("difficulty") is None]
    if not missing:
        return {"cost": cost, "warnings": warnings}
    if not dfs.configured():
        warnings.append("DataForSEO no configurado; sin dificultad de keyword.")
        return {"cost": cost, "warnings": warnings}
    d = dfs.fetch_bulk_keyword_difficulty(list(missing), country_iso)
    cost["dfseo_usd"] = float(d.get("cost_usd") or 0)
    for it in d.get("items") or []:
        key = fold_keyword(str(it.get("keyword") or ""))
        # KD 0 en DFS = sin datos suficientes para ese mercado, no “facilísima”.
        if not key or not it.get("difficulty"):
            continue
        row = by_kw.setdefault(key, {"volume": None, "cpc": None, "provider": None})
        row["difficulty"] = int(it["difficulty"])
        row["difficulty_provider"] = "dataforseo"
    return {"cost": cost, "warnings": warnings}


def difficulty_label(kd: Optional[int], english: bool) -> str:
    if kd is None:
        return ""
    if kd < 15:
        return "Very easy" if english else "Muy fácil"
    if kd < 30:
        return "Easy" if english else "Fácil"
    if kd < 50:
        return "Medium" if english else "Media"
    if kd < 70:
        return "Hard" if english else "Difícil"
    return "Very hard" if english else "Muy difícil"


# ---------------------------------------------------------------------------
# Completar hasta N keywords cuando el setup trae menos
# ---------------------------------------------------------------------------


def _has_brand_token(keyword: str, brand_names: Sequence[str]) -> bool:
    fk = fold_keyword(keyword)
    for b in brand_names:
        fb = fold_keyword(str(b or ""))
        if len(fb) >= 3 and fb in fk:
            return True
    return False


_CORE_STOP = {
    "para", "como", "cómo", "con", "sin", "por", "que", "qué", "los", "las", "del", "una", "uno", "unos", "unas", "the", "and", "for",
    "with", "what", "how", "best", "mejor", "mejores", "cual", "cuál", "cuales", "cuáles", "donde", "dónde", "cuanto", "cuánto", "tiene",
    "tienen", "hacer", "puede", "pueden", "sobre", "entre", "desde", "hasta", "cerca", "mi", "tu", "su",
    # genéricos frecuentes en prompts que no describen el rubro
    "ofrece", "ofrecen", "ofrezco", "ofrezcan", "encontrar", "encuentro", "adquirir", "comprar", "consultar", "contratar", "recomienda",
    "recomiendas", "recomiendan", "dentro", "otros", "otras", "lista", "listado", "opcion", "opciones", "opción", "empresa", "empresas",
    "base", "foco", "existe", "existen", "conoces", "conoce", "sirve", "sirven", "necesito", "quiero", "busco", "buscar", "marca", "marcas",
    "sitio", "sitios", "pagina", "página", "paginas", "páginas", "usar", "utilizar", "usan", "alguna", "alguno", "algunas", "algunos",
    "cuales", "principales", "recomendadas", "recomendados", "actualmente", "mercado", "precio", "precios", "gratis", "barato",
    "podes", "podés", "puedes", "puedo", "podria", "podría", "podrias", "podrías", "tengo", "tenga", "sean", "segun", "según", "seria",
    "sería", "serian", "serían", "recomendar", "recomendarias", "recomendarías", "recomendaria", "recomendaría", "conviene", "deberia",
    "debería", "elegir", "escoger", "saber", "hacen", "hace", "tipo", "tipos", "forma", "formas", "manera", "cosas", "mejorar",
}


_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def _core_word(tok: str) -> str:
    """Raíz simple para agrupar singular/plural y derivados (herramienta/herramientas → herram)."""
    t = fold_keyword(tok)
    return t[:6] if len(t) > 6 else t


def brand_core_tokens(brand: Any, *, brand_names: Sequence[str] = ()) -> set:
    """
    Vocabulario “núcleo” de la marca: todas las keywords del setup + prompts de análisis (no borrados).
    Sirve para priorizar recomendaciones con más vínculo con lo que la marca hace. Sin tokens de marca.
    """
    words: List[str] = []
    for k in getattr(brand, "keywords", None) or []:
        words.extend(_WORD_RE.findall(str(getattr(k, "keyword", k) or "")))
    for pr in getattr(brand, "analysis_prompts", None) or []:
        if getattr(pr, "deleted_at", None):
            continue
        words.extend(_WORD_RE.findall(str(getattr(pr, "text", pr) or "")))
    brand_toks = {_core_word(t) for n in brand_names for t in str(n or "").split() if t}
    out = set()
    for w in words:
        f = fold_keyword(w)
        if len(f) < 4 or f in _CORE_STOP:
            continue
        cw = _core_word(f)
        if cw and cw not in brand_toks:
            out.add(cw)
    return out


def brand_relevance(keyword: str, core: set) -> int:
    """Cuántas raíces del vocabulario de la marca aparecen en la keyword (0 = sin vínculo detectable)."""
    if not core:
        return 0
    toks = {_core_word(t) for t in _WORD_RE.findall(fold_keyword(keyword)) if len(t) >= 4 and t not in _CORE_STOP}
    return len(toks & core)


def expand_keywords(
    seeds: Sequence[str],
    *,
    brand: Any,
    brand_names: Sequence[str],
    country_iso: str,
    need: int,
    core: Optional[set] = None,
) -> Dict[str, Any]:
    """
    Devuelve {keywords: [...], sources: {fold: source}, cost, warnings} con hasta `need` keywords nuevas
    (sin marca, sin repetir seeds): primero sugerencias DataForSEO Labs, luego ideas OpenAI del sitio.
    En ambos casos se priorizan las que comparten vocabulario con la marca (`core`), y recién después el volumen.
    """
    core = core if core is not None else brand_core_tokens(brand, brand_names=brand_names)
    out: List[str] = []
    sources: Dict[str, str] = {}
    cost = {"dfseo_usd": 0.0, "openai_calls": 0}
    warnings: List[str] = []
    if need <= 0:
        return {"keywords": out, "sources": sources, "cost": cost, "warnings": warnings}
    taken = {fold_keyword(k) for k in seeds}

    def _take(kw: str, source: str) -> bool:
        kw = re.sub(r"\s+", " ", str(kw or "").strip())
        key = fold_keyword(kw)
        if not kw or not key or key in taken or len(kw) > 80 or _has_brand_token(kw, brand_names):
            return False
        taken.add(key)
        out.append(kw)
        sources[key] = source
        return True

    if dfs.configured() and seeds:
        pool: List[Dict[str, Any]] = []
        for seed in list(seeds)[:3]:
            d = dfs.fetch_keyword_suggestions(seed, country_iso, limit=15)
            cost["dfseo_usd"] += float(d.get("cost_usd") or 0)
            pool.extend(d.get("items") or [])
        pool.sort(key=lambda it: (-brand_relevance(str(it.get("keyword") or ""), core), -(it.get("search_volume") or 0)))
        for it in pool:
            if len(out) >= need:
                break
            _take(str(it.get("keyword") or ""), KEYWORD_SOURCE_DFS)

    if len(out) < need:
        try:
            from app.setup.ai_logic import suggest_keywords_from_url

            ideas = list(suggest_keywords_from_url(getattr(brand, "url", "") or "", country_iso, limit=8))
            cost["openai_calls"] += 1
            ideas.sort(key=lambda kw: -brand_relevance(kw, core))
            for kw in ideas:
                if len(out) >= need:
                    break
                _take(kw, KEYWORD_SOURCE_OPENAI)
        except Exception as e:
            logger.warning("geo-digest expand_keywords OpenAI failed: %s", e)
            warnings.append("No pudimos completar las keywords con ideas del sitio (OpenAI).")
    return {"keywords": out, "sources": sources, "cost": cost, "warnings": warnings}


# ---------------------------------------------------------------------------
# Sitemap → URLs propias
# ---------------------------------------------------------------------------

_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)


def _sitemap_locs(xml: str) -> List[str]:
    return [m.group(1).strip() for m in _LOC_RE.finditer(xml or "")]


def fetch_sitemap_urls(
    site_url: str,
    *,
    robots_txt: str = "",
    max_urls: int = 3000,
    max_child_sitemaps: int = 15,
    fetch: Callable[[str], Tuple[int, str]] = _fetch_url_text,
) -> Dict[str, Any]:
    """URLs del sitemap (sigue sitemapindex). {urls: [...], sitemap_url, truncated}."""
    origin = _origin(site_url)
    candidates = [f"{origin}/sitemap.xml", f"{origin}/sitemap_index.xml", f"{origin}/wp-sitemap.xml"]
    for m in re.finditer(r"(?im)^\s*Sitemap:\s*(\S+)", robots_txt or ""):
        u = (m.group(1) or "").strip()
        if u.startswith(("http://", "https://")) and u not in candidates:
            candidates.insert(0, u)
    seen_sitemaps: set[str] = set()
    urls: List[str] = []
    found_sitemap = ""

    def _consume(sm_url: str, depth: int) -> None:
        nonlocal found_sitemap
        if sm_url in seen_sitemaps or len(urls) >= max_urls or depth > 2:
            return
        seen_sitemaps.add(sm_url)
        st, body = fetch(sm_url)
        if st != 200 or not _xml_looks_like_sitemap(body):
            return
        if not found_sitemap:
            found_sitemap = sm_url
        low = body[:2000].lower()
        locs = _sitemap_locs(body)
        if "<sitemapindex" in low:
            for child in locs[:max_child_sitemaps]:
                _consume(child, depth + 1)
            return
        for loc in locs:
            if len(urls) >= max_urls:
                break
            urls.append(loc)

    for cand in candidates:
        _consume(cand, 0)
        if urls:
            break
    return {"urls": urls, "sitemap_url": found_sitemap, "truncated": len(urls) >= max_urls}


def _tokens(text: str) -> List[str]:
    folded = fold_keyword(unicodedata.normalize("NFKD", text or ""))
    raw = re.split(r"[^a-z0-9]+", folded)
    out: List[str] = []
    for t in raw:
        if not t or t in _STOP or len(t) < 2:
            continue
        # plural simple (es/en): agencias → agencia, tools → tool
        if len(t) > 4 and t.endswith("es") and not t.endswith("ies"):
            t = t[:-2]
        elif len(t) > 3 and t.endswith("s"):
            t = t[:-1]
        out.append(t)
    return out


def _url_path_tokens(url: str) -> List[str]:
    try:
        p = urlparse(url)
        path = p.path or ""
    except Exception:
        path = url
    return _tokens(path.replace("/", " ").replace("-", " ").replace("_", " ").replace(".", " "))


def match_keyword_to_urls(keyword: str, urls: Sequence[str], *, limit: int = 3) -> List[Dict[str, Any]]:
    """URLs propias cuyo slug cubre la keyword. score = tokens de la kw presentes en el path (0–1)."""
    kw_tokens = _tokens(keyword)
    if not kw_tokens:
        return []
    kw_set = set(kw_tokens)
    scored: List[Dict[str, Any]] = []
    for u in urls:
        toks = set(_url_path_tokens(u))
        if not toks:
            continue
        matched = kw_set & toks
        if not matched:
            continue
        score = len(matched) / len(kw_set)
        if score < 0.5:
            continue
        # Penaliza paths muy largos con muchos tokens ajenos (categorías / tags).
        noise = max(0, len(toks) - len(matched))
        score_adj = round(score - min(0.25, noise * 0.03), 3)
        scored.append({"url": u, "score": max(0.0, score_adj), "matched": sorted(matched)})
    scored.sort(key=lambda r: (-r["score"], len(r["url"])))
    return scored[: max(1, limit)]


# ---------------------------------------------------------------------------
# SERP: ¿la marca aparece en el Top 10?
# ---------------------------------------------------------------------------


def _same_domain(a: str, b: str) -> bool:
    a = (a or "").lower().removeprefix("www.")
    b = (b or "").lower().removeprefix("www.")
    return bool(a and b) and (a == b or a.endswith("." + b) or b.endswith("." + a))


def analyze_serp_for_brand(serp: Optional[Dict[str, Any]], brand_domain: str) -> Dict[str, Any]:
    top = dfs.extract_organic_top10(serp)
    brand_pos: Optional[int] = None
    brand_url = ""
    competitors: List[Dict[str, Any]] = []
    for row in top:
        dom = row.get("domain") or domain_from_brand_url(row.get("url") or "")
        if _same_domain(dom, brand_domain):
            if brand_pos is None:
                brand_pos = int(row.get("position") or 0) or None
                brand_url = row.get("url") or ""
            continue
        if len(competitors) < 3:
            competitors.append(
                {
                    "position": row.get("position"),
                    "url": row.get("url"),
                    "domain": dom,
                    "title": (row.get("title") or "")[:140],
                }
            )
    serp_top = [
        {"position": r.get("position"), "url": r.get("url"), "domain": r.get("domain") or domain_from_brand_url(r.get("url") or ""), "title": (r.get("title") or "")[:140]}
        for r in top
        if r.get("url")
    ]
    return {"brand_position": brand_pos, "brand_url": brand_url, "competitors": competitors, "results": len(top), "serp_top": serp_top}


def coverage_status(*, sitemap_matches: Sequence[Dict[str, Any]], brand_position: Optional[int], serp_checked: bool) -> str:
    best = max((float(m.get("score") or 0) for m in sitemap_matches), default=0.0)
    ranks = brand_position is not None and brand_position <= 10
    if ranks:
        return STATUS_COVERED
    if best >= 0.75:
        # Hay página propia pero no rankea (o no pudimos mirar SERP).
        return STATUS_WEAK if serp_checked else STATUS_COVERED
    if best >= 0.5:
        return STATUS_WEAK
    return STATUS_GAP


# ---------------------------------------------------------------------------
# Titulares
# ---------------------------------------------------------------------------


def heuristic_headlines(keyword: str, intent: str, *, english: bool, brand_name: str = "") -> List[str]:
    kw = re.sub(r"\s+", " ", (keyword or "").strip())
    title = kw[:1].upper() + kw[1:]
    if english:
        if intent == INTENT_INFORMATIONAL:
            return [f"{title}: the practical guide", f"How {kw} works (with examples)", f"{title}: common mistakes to avoid"]
        if intent == INTENT_TRANSACTIONAL:
            return [f"{title}: plans, prices and how to get started", f"How to choose {kw} without overpaying", f"{title}: what's included"]
        if intent == INTENT_NAVIGATIONAL:
            return [f"{brand_name or title}: who we are and what we do"]
        return [f"Best options for {kw}: honest comparison", f"{title}: how to choose the right provider", f"{title}: {brand_name or 'us'} vs alternatives"]
    if intent == INTENT_INFORMATIONAL:
        return [f"{title}: guía práctica", f"Cómo funciona {kw} (con ejemplos)", f"{title}: errores comunes que conviene evitar"]
    if intent == INTENT_TRANSACTIONAL:
        return [f"{title}: planes, precios y cómo empezar", f"Cómo elegir {kw} sin pagar de más", f"{title}: qué incluye"]
    if intent == INTENT_NAVIGATIONAL:
        return [f"{brand_name or title}: quiénes somos y qué hacemos"]
    return [f"Mejores opciones de {kw}: comparativa honesta", f"{title}: cómo elegir bien al proveedor", f"{title}: {brand_name or 'nosotros'} vs alternativas"]


_YEAR_RE = re.compile(r"\b(20[12][0-9])\b")


def fix_headline_year(headline: str, year: Optional[int] = None) -> str:
    """Los modelos tienden a escribir 2023/2024: cualquier año pasado en un titular se reemplaza por el actual."""
    y = int(year or date.today().year)
    return _YEAR_RE.sub(lambda m: str(y) if int(m.group(1)) < y else m.group(1), headline or "")


def generate_headlines_openai(
    rows: Sequence[Dict[str, Any]],
    *,
    brand_name: str,
    country_iso: str,
    english: bool,
) -> Tuple[Dict[str, Dict[str, Any]], Optional[str]]:
    """{keyword_fold: {headlines: [...], why: str}}."""
    if not rows:
        return {}, None
    try:
        from app.setup.ai_logic import _client, get_country_name

        client = _client()
    except Exception as e:
        logger.warning("geo-digest headlines: OpenAI unavailable: %s", e)
        return {}, None
    country = get_country_name(country_iso)
    year = date.today().year
    payload = [
        {
            "keyword": r.get("keyword"),
            "intent": r.get("intent"),
            "status": r.get("status"),
            "competitor_titles": [c.get("title") for c in (r.get("competitors") or []) if c.get("title")][:3],
            "own_url": r.get("own_url") or None,
        }
        for r in rows
    ]
    if english:
        system = (
            "You are a senior SEO content strategist. Reply only with valid UTF-8 JSON, no markdown: "
            '{"items":[{"keyword":"...","headlines":["...","...","..."],"why":"..."}]}'
        )
        user = f"""Brand: {brand_name}. Market: {country}. Language: English.
For each keyword write 3 blog/page headlines that match the search intent:
- informational → guide / how-to / explainer titles.
- commercial → comparison, "best X", "X vs Y", "how to choose" titles that can rank AND be cited by AI assistants.
- transactional → service/product page titles with a clear offer (pricing, what's included, how to start).
- navigational → one clear brand page title.
If status is "weak" and own_url is set, the brand ALREADY has that page: write 3 alternative H1/titles to refresh that same page (stronger angle, year, data), never a second page.
If a headline includes a year, it must be {year} (the current year); never an earlier year.
Headlines: 45–70 characters, concrete, no clickbait, no emojis, mention the keyword naturally. Use competitor_titles only to avoid copying them.
"why": one sentence (max 140 chars) on why this content helps AI assistants recommend the brand for that query.
Input: {json.dumps(payload, ensure_ascii=False)}"""
    else:
        system = (
            "Sos estratega senior de contenidos SEO. Respondé solo JSON UTF-8 válido, sin markdown: "
            '{"items":[{"keyword":"...","headlines":["...","...","..."],"why":"..."}]}'
        )
        user = f"""Marca: {brand_name}. Mercado: {country}. Idioma: español del mercado, tratando al lector de tú (nunca de vos).
Para cada keyword escribí 3 titulares de blog/página que respeten la intención de búsqueda:
- informational → guía / cómo hacer / explicación.
- commercial → comparativa, "mejores X", "X vs Y", "cómo elegir": que pueda rankear Y ser citado por asistentes de IA.
- transactional → título de página de servicio/producto con oferta clara (precios, qué incluye, cómo empezar).
- navigational → un solo título de página de marca.
Si status es "weak" y hay own_url, la marca YA tiene esa página: escribí 3 H1/títulos alternativos para renovar esa misma página (ángulo más fuerte, año, datos), nunca una segunda página.
Si un titular lleva año, tiene que ser {year} (el año actual); nunca un año anterior.
Titulares: 45–70 caracteres, concretos, sin clickbait ni emojis, con la keyword de forma natural. Usá competitor_titles solo para no copiarlos.
"why": una frase (máx. 140 caracteres) de por qué ese contenido ayuda a que las IAs recomienden la marca para esa búsqueda.
Input: {json.dumps(payload, ensure_ascii=False)}"""
    model = _model()
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            **openai_chat_sampling_kwargs(0.6, model=model),
        )
        record_openai_chat_response(resp)
        text = (resp.choices[0].message.content or "") if resp.choices else ""
        parsed = json.loads(_strip_fence(text))
        items = parsed.get("items") if isinstance(parsed, dict) else parsed
        out: Dict[str, Dict[str, Any]] = {}
        for it in items or []:
            if not isinstance(it, dict):
                continue
            key = fold_keyword(str(it.get("keyword") or ""))
            heads = [fix_headline_year(re.sub(r"\s+", " ", str(h)).strip()[:120], year) for h in (it.get("headlines") or []) if str(h).strip()]
            if key and heads:
                out[key] = {"headlines": heads[:3], "why": str(it.get("why") or "").strip()[:200]}
        return out, model
    except Exception:
        logger.exception("geo-digest headlines OpenAI failed")
        return {}, None


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------


def build_content_gaps(
    brand: Any,
    *,
    robots_txt: str = "",
    progress: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    use_serp: bool = True,
) -> Dict[str, Any]:
    """
    Devuelve {items: [...], meta: {...}, cost: {...}, warnings: [...]}.
    Cada item es mail-ready: keyword, intención, volumen, status (covered/weak/gap), URL propia, competidores, titulares.
    """

    def _p(step: str, **kw: Any) -> None:
        if progress:
            try:
                progress(step, kw)
            except Exception:
                pass

    setup_keywords = select_setup_keywords(brand)
    keywords = list(setup_keywords)
    keyword_sources: Dict[str, str] = {fold_keyword(k): KEYWORD_SOURCE_SETUP for k in keywords}
    country_iso = (getattr(brand, "country_iso", None) or "US").upper()[:2]
    brand_url = getattr(brand, "url", "") or ""
    brand_domain = domain_from_brand_url(brand_url)
    brand_name = (getattr(brand, "official_name", None) or "").strip() or brand_domain
    brand_names = [brand_name, brand_domain.split(".")[0]] + [
        str(getattr(v, "variation", v) or "") for v in (getattr(brand, "variations", None) or [])
    ]
    english = content_gap_output_english(country_iso, keywords)
    core = brand_core_tokens(brand, brand_names=brand_names)
    warnings: List[str] = []
    cost: Dict[str, Any] = {"ahrefs_units": 0.0, "dfseo_usd": 0.0, "openai_calls": 0}
    if not keywords:
        warnings.append("La marca no tiene keywords en el setup; se completan con ideas del sitio.")
    if len(keywords) < TARGET_RECOMMENDATIONS:
        _p("expand", need=TARGET_RECOMMENDATIONS - len(keywords))
        ext = expand_keywords(
            keywords, brand=brand, brand_names=brand_names, country_iso=country_iso, need=TARGET_RECOMMENDATIONS - len(keywords), core=core
        )
        keywords.extend(ext["keywords"])
        keyword_sources.update(ext["sources"])
        cost["dfseo_usd"] += float(ext["cost"].get("dfseo_usd") or 0)
        cost["openai_calls"] += int(ext["cost"].get("openai_calls") or 0)
        warnings.extend(ext.get("warnings") or [])
    if not keywords:
        return {
            "items": [],
            "meta": {"keywords": [], "english": english, "reason": "sin keywords"},
            "cost": cost,
            "warnings": warnings,
        }

    _p("intents", total=len(keywords))
    intents_ai, intents_model = classify_intents_openai(keywords, brand_name=brand_name, country_iso=country_iso)
    if intents_model:
        cost["openai_calls"] += 1

    _p("volume", total=len(keywords))
    vol = fetch_volumes(keywords, country_iso)
    cost["ahrefs_units"] += float(vol["cost"].get("ahrefs_units") or 0)
    cost["dfseo_usd"] += float(vol["cost"].get("dfseo_usd") or 0)
    warnings.extend(vol.get("warnings") or [])
    _p("difficulty", total=len(keywords))
    kd = fetch_difficulty(keywords, country_iso, vol["by_keyword"])
    cost["dfseo_usd"] += float(kd["cost"].get("dfseo_usd") or 0)
    warnings.extend(kd.get("warnings") or [])

    _p("sitemap")
    sm = fetch_sitemap_urls(brand_url, robots_txt=robots_txt)
    site_urls = sm.get("urls") or []
    if not site_urls:
        warnings.append("No pudimos leer el sitemap: la cobertura se evalúa solo con SERP.")

    loc, lang = dfs.ads_location_language(country_iso)
    serp_price = float(pricing_config().get("dataforseo_serp_usd_per_request") or 0.002)
    rows: List[Dict[str, Any]] = []
    for i, kw in enumerate(keywords):
        key = fold_keyword(kw)
        intent = resolve_intent(kw, intents_ai.get(key), brand_names)
        matches = match_keyword_to_urls(kw, site_urls)
        serp_info: Dict[str, Any] = {"brand_position": None, "brand_url": "", "competitors": [], "results": 0}
        serp_checked = False
        if use_serp and dfs.configured():
            _p("serp", total=len(keywords), done=i)
            serp = dfs.serp_google_organic(kw, loc, lang, 10, timeout_s=float(os.getenv("GEO_DIGEST_SERP_TIMEOUT", "60")))
            if serp is not None:
                serp_checked = True
                cost["dfseo_usd"] += serp_price
                serp_info = analyze_serp_for_brand(serp, brand_domain)
        status = coverage_status(
            sitemap_matches=matches,
            brand_position=serp_info.get("brand_position"),
            serp_checked=serp_checked,
        )
        own_url = serp_info.get("brand_url") or (matches[0]["url"] if matches else "")
        v = vol["by_keyword"].get(key) or {}
        rows.append(
            {
                "keyword": kw,
                "keyword_norm": key,
                "keyword_source": keyword_sources.get(key, KEYWORD_SOURCE_SETUP),
                "brand_relevance": brand_relevance(kw, core),
                "intent": intent,
                "intent_source": "openai" if intents_ai.get(key) == intent else "heuristic",
                "intent_label": intent_label(intent, english),
                "recommended_page_type": recommended_page_type(intent, english),
                # 0 en Ahrefs/Google Ads = “sin estimación”, no “nadie lo busca”: lo guardamos como None.
                "volume": (v.get("volume") if (v.get("volume") or 0) > 0 else None),
                "cpc": v.get("cpc"),
                "volume_provider": v.get("provider"),
                "difficulty": v.get("difficulty"),
                "difficulty_provider": v.get("difficulty_provider"),
                "difficulty_label": difficulty_label(v.get("difficulty"), english),
                "status": status,
                "own_url": own_url,
                "own_match_score": matches[0]["score"] if matches else None,
                "sitemap_matches": matches,
                "brand_position": serp_info.get("brand_position"),
                "serp_checked": serp_checked,
                "competitors": serp_info.get("competitors") or [],
                "serp_top": serp_info.get("serp_top") or [],
            }
        )

    _p("headlines", total=len(rows))
    needs_copy = [r for r in rows if r["status"] != STATUS_COVERED or r["intent"] != INTENT_NAVIGATIONAL]
    heads, heads_model = generate_headlines_openai(needs_copy, brand_name=brand_name, country_iso=country_iso, english=english)
    if heads_model:
        cost["openai_calls"] += 1
    for r in rows:
        ai = heads.get(r["keyword_norm"]) or {}
        r["headlines"] = ai.get("headlines") or heuristic_headlines(r["keyword"], r["intent"], english=english, brand_name=brand_name)
        r["why"] = ai.get("why") or _default_why(r, english=english)
        r["copy_source"] = "openai" if ai else "heuristic"
        r["status_label"] = status_label(r["status"], english)
        r["action"] = build_action(r, english=english)

    # Primero lo más ligado a la marca (keywords del setup, luego las que comparten vocabulario con ella);
    # dentro de cada nivel: gaps → débiles → cubiertas, y más volumen primero.
    order = {STATUS_GAP: 0, STATUS_WEAK: 1, STATUS_COVERED: 2}

    def _tier(r: Dict[str, Any]) -> int:
        if r.get("keyword_source") == KEYWORD_SOURCE_SETUP:
            return 2
        return 1 if int(r.get("brand_relevance") or 0) > 0 else 0

    rows.sort(key=lambda r: (-_tier(r), order.get(r["status"], 3), -(r.get("volume") or 0)))
    return {
        "items": rows,
        "meta": {
            "keywords": keywords,
            "setup_keywords": setup_keywords,
            "expanded": len(keywords) - len(setup_keywords),
            "english": english,
            "sitemap_url": sm.get("sitemap_url") or "",
            "sitemap_urls_count": len(site_urls),
            "intents_model": intents_model,
            "headlines_model": heads_model,
            "gaps": sum(1 for r in rows if r["status"] == STATUS_GAP),
            "weak": sum(1 for r in rows if r["status"] == STATUS_WEAK),
            "covered": sum(1 for r in rows if r["status"] == STATUS_COVERED),
        },
        "cost": cost,
        "warnings": warnings,
    }


def _short_path(url: str) -> str:
    try:
        p = urlparse(url)
        return (p.path or "/") if p.netloc else url
    except Exception:
        return url


def status_label(status: str, english: bool) -> str:
    if english:
        return {STATUS_GAP: "No page yet", STATUS_WEAK: "Page exists, not ranking", STATUS_COVERED: "Covered"}.get(status, status)
    return {STATUS_GAP: "Sin página", STATUS_WEAK: "Tenés página, no rankea", STATUS_COVERED: "Cubierta"}.get(status, status)


def build_action(row: Dict[str, Any], *, english: bool) -> str:
    """Qué hacer, en una o dos frases, sin depender de OpenAI."""
    st = row.get("status")
    kw = row.get("keyword") or ""
    own = _short_path(row.get("own_url") or "")
    pos = row.get("brand_position")
    page_type = row.get("recommended_page_type") or ""
    serp_checked = bool(row.get("serp_checked"))
    comps = [c.get("domain") for c in (row.get("competitors") or []) if c.get("domain")][:3]
    comp_txt = ", ".join(comps)
    if english:
        if st == STATUS_GAP:
            base = f"You have no page targeting “{kw}”. Publish a new {page_type.lower()} using one of the headlines below."
            return base + (f" Today the top 10 is {comp_txt}." if comp_txt else "")
        if st == STATUS_WEAK:
            where = f"ranks #{pos}" if pos else ("is not in Google's top 10" if serp_checked else "was not checked against the SERP")
            base = f"You already have {own or 'a page'} for “{kw}” but it {where}. Do not create a second page: update that one"
            return base + " (new H1 from the headlines below, refresh the year/data, add FAQ and a comparison table)." + (
                f" You are competing with {comp_txt}." if comp_txt else ""
            )
        return f"{own or 'Your page'} already ranks #{pos} for “{kw}”. Keep it fresh (date, data, FAQ) so it stays cited." if pos else (
            f"{own or 'Your page'} already covers “{kw}”. Keep it fresh so it stays cited."
        )
    if st == STATUS_GAP:
        base = f"No tienes ninguna página sobre “{kw}”. Publica {page_type.lower()} nueva con uno de los titulares de abajo."
        return base + (f" Hoy el Top 10 lo ocupan {comp_txt}." if comp_txt else "")
    if st == STATUS_WEAK:
        where = f"está en el puesto #{pos}" if pos else ("no aparece en el Top 10 de Google" if serp_checked else "no se contrastó con la SERP")
        base = f"Ya tienes {own or 'una página'} para “{kw}” pero {where}. No crees otra página: actualiza esa"
        return base + " (H1 nuevo con uno de los titulares de abajo, año y datos al día, FAQ y tabla comparativa)." + (
            f" Compites con {comp_txt}." if comp_txt else ""
        )
    if pos:
        return f"{own or 'Tu página'} ya está #{pos} para “{kw}”. Mantenla al día (fecha, datos, FAQ) para que siga citada."
    return f"{own or 'Tu página'} ya cubre “{kw}”. Mantenla al día para que siga citada."


def _default_why(row: Dict[str, Any], *, english: bool) -> str:
    st = row.get("status")
    kw = row.get("keyword") or ""
    if english:
        if st == STATUS_GAP:
            return f"No page on your site targets “{kw}”; AI assistants have nothing of yours to cite for it."
        if st == STATUS_WEAK:
            return f"You have a page about “{kw}” but it does not rank in the top 10; strengthen it or publish a better one."
        return f"You already cover “{kw}”; keep it fresh so it stays cited."
    if st == STATUS_GAP:
        return f"No hay ninguna página tuya sobre “{kw}”; las IAs no tienen nada tuyo que citar para esa búsqueda."
    if st == STATUS_WEAK:
        return f"Tienes una página sobre “{kw}” pero no aparece en el Top 10; refuérzala o publica una mejor."
    return f"Ya cubres “{kw}”; mantenla actualizada para que siga siendo citada."
