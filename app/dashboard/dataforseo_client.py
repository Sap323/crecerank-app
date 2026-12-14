"""
DataForSEO: backlinks (Backlinks API) y menciones en LLM (AI Optimization — LLM Mentions).
Credenciales: DATAFORSEO_LOGIN + DATAFORSEO_PASSWORD (https://app.dataforseo.com/api-access).

Citaciones: usamos referring_pages del resumen de backlinks (páginas que enlazan al dominio).

El resumen ``backlinks/summary/live`` se persiste en ``brand.dataforseo_panel_cache`` al completar
un análisis; GET ``/dashboard/panel`` solo lee ese caché (sin llamar a DataForSEO en cada refresh).
GEO sigue usando ``referring_domains/live`` donde corresponda en el flujo de análisis.
"""
from __future__ import annotations

import html as html_lib
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.setup.models import Brand

import httpx

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.scan_api_costs import record_dataforseo_request

logger = logging.getLogger(__name__)

DFS_BASE = "https://api.dataforseo.com/v3"

# Evita duplicar "backlinks/summary/live" dentro del mismo proceso mientras corre un worker.
_BACKLINKS_SUMMARY_LOCK = threading.Lock()
_BACKLINKS_SUMMARY_CACHE: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}

_DEFAULT_CLAUDE_MODEL = "claude-sonnet-4-6"
_CLAUDE_MODELS_CACHE: Tuple[float, List[str]] = (0.0, [])
_CLAUDE_MODELS_CACHE_LOCK = threading.Lock()

# sonar: búsqueda web por defecto, el más barato de la familia y el análogo al monitor de Cloro.
_DEFAULT_PERPLEXITY_MODEL = "sonar"
_PERPLEXITY_MODELS_CACHE: Tuple[float, List[str]] = (0.0, [])
_PERPLEXITY_MODELS_CACHE_LOCK = threading.Lock()
_PERPLEXITY_THINK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)


def _backlinks_summary_cache_ttl_seconds() -> float:
    raw = (os.getenv("DATAFORSEO_BACKLINKS_SUMMARY_CACHE_SECONDS") or "900").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 900.0


def _backlinks_summary_error_cache_seconds() -> float:
    raw = (os.getenv("DATAFORSEO_BACKLINKS_SUMMARY_ERROR_CACHE_SECONDS") or "120").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 120.0


# location_code para LLM Mentions (DataForSEO). US 2840; LatAm hispanohablante → Argentina 2032 como proxy regional.
_COUNTRY_TO_LLM_LOC_LANG: Dict[str, Tuple[int, str]] = {
    "US": (2840, "en"),
    "CA": (2124, "en"),
    "AR": (2032, "es"),
    "BO": (2032, "es"),
    "BR": (2076, "pt"),
    "CL": (2032, "es"),
    "CO": (2032, "es"),
    "CR": (2032, "es"),
    "CU": (2032, "es"),
    "EC": (2032, "es"),
    "SV": (2032, "es"),
    "GT": (2032, "es"),
    "HN": (2032, "es"),
    "IE": (2372, "en"),
    "MX": (2840, "es"),
    "NI": (2032, "es"),
    "PA": (2032, "es"),
    "PY": (2032, "es"),
    "PE": (2032, "es"),
    "PR": (2630, "es"),
    "DO": (2032, "es"),
    "UY": (2032, "es"),
    "VE": (2032, "es"),
    "ES": (2724, "es"),
}

# DataForSEO Claude web_search_country_iso_code (docs: ai_optimization/claude/llm_responses/live).
_CLAUDE_WEB_SEARCH_COUNTRIES: frozenset[str] = frozenset(
    {
        "AR", "AT", "AU", "BE", "BR", "CA", "CH", "CL", "CN", "DE", "DK", "ES", "FI", "FR", "GB",
        "HK", "ID", "IN", "IT", "JP", "KR", "MX", "MY", "NL", "NO", "NZ", "PH", "PL", "PT", "RU",
        "SA", "SE", "TR", "TW", "US", "ZA",
    }
)
# Marcas en países no soportados: proxy regional (misma lógica que LLM Mentions → AR para LatAm hispano).
_COUNTRY_TO_CLAUDE_WEB_SEARCH: Dict[str, str] = {
    "BO": "AR",
    "CO": "AR",
    "CR": "AR",
    "CU": "AR",
    "DO": "AR",
    "EC": "AR",
    "GT": "AR",
    "HN": "AR",
    "IE": "GB",
    "NI": "AR",
    "PA": "AR",
    "PE": "CL",
    "PR": "US",
    "PY": "AR",
    "UY": "AR",
    "VE": "AR",
}


def resolve_claude_web_search_country_iso(country_iso: str) -> str:
    """ISO-2 aceptado por DataForSEO para Claude web search."""
    cc = (country_iso or "US").strip().upper()[:2] or "US"
    if cc in _CLAUDE_WEB_SEARCH_COUNTRIES:
        return cc
    mapped = _COUNTRY_TO_CLAUDE_WEB_SEARCH.get(cc)
    if mapped:
        return mapped
    return "US"


def _credentials() -> Optional[Tuple[str, str]]:
    login = (os.getenv("DATAFORSEO_LOGIN") or os.getenv("DATAFORSEO_USER") or "").strip()
    password = (os.getenv("DATAFORSEO_PASSWORD") or os.getenv("DATAFORSEO_API_PASSWORD") or "").strip()
    if len(login) >= 2 and login[0] == login[-1] and login[0] in ('"', "'"):
        login = login[1:-1].strip()
    if len(password) >= 2 and password[0] == password[-1] and password[0] in ('"', "'"):
        password = password[1:-1].strip()
    if not login or not password:
        return None
    return login, password


def configured() -> bool:
    """True si hay credenciales DataForSEO (usado por geo_recommendations)."""
    return _credentials() is not None


def _llm_location_language(country_iso: str) -> Tuple[int, str]:
    override = os.getenv("DATAFORSEO_LOCATION_CODE", "").strip()
    if override.isdigit():
        lang = (os.getenv("DATAFORSEO_LANGUAGE_CODE") or "en").strip() or "en"
        return int(override), lang[:8]
    cc = (country_iso or "us").strip().upper()[:2]
    return _COUNTRY_TO_LLM_LOC_LANG.get(cc, (2840, "en"))


def _get_json(path: str, timeout: float) -> Optional[dict]:
    cred = _credentials()
    if not cred:
        return None
    login, password = cred
    url = f"{DFS_BASE}/{path.lstrip('/')}"
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.get(
                url,
                auth=(login, password),
                headers={"Content-Type": "application/json"},
            )
            if r.status_code >= 400:
                logger.warning("DataForSEO GET %s HTTP %s: %s", path, r.status_code, r.text[:400])
                return None
            return r.json()
    except Exception as e:
        logger.warning("DataForSEO GET %s failed: %s", path, e)
        return None


def _post_json(path: str, body: List[dict], timeout: float) -> Optional[dict]:
    cred = _credentials()
    if not cred:
        return None
    login, password = cred
    url = f"{DFS_BASE}/{path.lstrip('/')}"
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.post(
                url,
                auth=(login, password),
                headers={"Content-Type": "application/json"},
                json=body,
            )
            if r.status_code >= 400:
                logger.warning("DataForSEO %s HTTP %s: %s", path, r.status_code, r.text[:400])
                return None
            data = r.json()
            record_dataforseo_request(path, data)
            return data
    except Exception as e:
        logger.warning("DataForSEO %s failed: %s", path, e)
        return None


def _task_ok(data: Optional[dict]) -> bool:
    return bool(data and data.get("status_code") == 20000)


def _first_task_result(data: Optional[dict]) -> Optional[dict]:
    if not _task_ok(data):
        return None
    tasks = data.get("tasks") or []
    if not tasks:
        return None
    t = tasks[0]
    if t.get("status_code") != 20000:
        logger.warning(
            "DataForSEO task error: %s %s",
            t.get("status_code"),
            (t.get("status_message") or "")[:200],
        )
        return None
    results = t.get("result") or []
    if not results:
        return None
    return results[0] if isinstance(results[0], dict) else None


def _fetch_backlinks_summary_row_uncached(domain: str, timeout: float) -> Optional[Dict[str, Any]]:
    payload = [
        {
            "target": domain,
            "include_subdomains": True,
            "exclude_internal_backlinks": True,
            "backlinks_status_type": "live",
            "internal_list_limit": 5,
        }
    ]
    data = _post_json("backlinks/summary/live", payload, timeout=timeout)
    row = _first_task_result(data)
    if not row:
        return None
    return {
        "backlinks": row.get("backlinks"),
        "referring_pages": row.get("referring_pages"),
        "referring_domains": row.get("referring_domains"),
        "referring_main_domains": row.get("referring_main_domains"),
    }


def fetch_backlinks_summary_row(domain: str, timeout: float) -> Optional[Dict[str, Any]]:
    """Una fila del summary de backlinks para el dominio (sin www).

    Resultado cacheado en proceso (TTL por dominio) para no facturar un task live en cada
    apertura de panel / polling del dashboard.
    """
    if not domain:
        return None
    key = domain.lower().strip()
    hit_ttl = _backlinks_summary_cache_ttl_seconds()
    err_ttl = _backlinks_summary_error_cache_seconds()
    now = time.monotonic()

    if hit_ttl > 0 or err_ttl > 0:
        with _BACKLINKS_SUMMARY_LOCK:
            ent = _BACKLINKS_SUMMARY_CACHE.get(key)
            if ent:
                expires, cached_row = ent
                if expires > now:
                    return cached_row

    row = _fetch_backlinks_summary_row_uncached(domain, timeout)

    store_ttl = hit_ttl if row is not None else err_ttl
    if store_ttl > 0:
        with _BACKLINKS_SUMMARY_LOCK:
            _BACKLINKS_SUMMARY_CACHE[key] = (now + store_ttl, row)

    return row


def _mentions_from_llm_total(total: Any) -> int:
    if not isinstance(total, dict):
        return 0
    n = 0
    for key in ("platform", "location", "language"):
        arr = total.get(key)
        if not isinstance(arr, list):
            continue
        for el in arr:
            if isinstance(el, dict) and el.get("mentions") is not None:
                try:
                    n = max(n, int(el["mentions"]))
                except (TypeError, ValueError):
                    pass
    return n


def fetch_llm_mentions_for_domain(
    domain: str,
    location_code: int,
    language_code: str,
    platform: str,
    timeout: float,
) -> Optional[int]:
    if not domain:
        return None
    payload = [
        {
            "target": [{"domain": domain, "include_subdomains": True}],
            "location_code": location_code,
            "language_code": language_code,
            "platform": platform,
            "internal_list_limit": 5,
        }
    ]
    data = _post_json("ai_optimization/llm_mentions/aggregated_metrics/live", payload, timeout=timeout)
    row = _first_task_result(data)
    if not row:
        return None
    total = row.get("total")
    m = _mentions_from_llm_total(total)
    return m if m >= 0 else None


def _claude_timeout() -> float:
    raw = (os.getenv("DATAFORSEO_CLAUDE_TIMEOUT") or "120").strip()
    try:
        return max(30.0, float(raw))
    except ValueError:
        return 120.0


def _claude_models_cache_ttl_seconds() -> float:
    raw = (os.getenv("DATAFORSEO_CLAUDE_MODELS_CACHE_SECONDS") or "3600").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 3600.0


def list_claude_llm_models(force_refresh: bool = False) -> List[str]:
    """
    Modelos soportados por DataForSEO Claude LLM Responses.
    GET /v3/ai_optimization/claude/llm_responses/models
    """
    global _CLAUDE_MODELS_CACHE
    ttl = _claude_models_cache_ttl_seconds()
    now = time.monotonic()
    if not force_refresh and ttl > 0:
        with _CLAUDE_MODELS_CACHE_LOCK:
            expires, cached = _CLAUDE_MODELS_CACHE
            if cached and expires > now:
                return list(cached)

    data = _get_json("ai_optimization/claude/llm_responses/models", timeout=15.0)
    models: List[str] = []
    if _task_ok(data):
        tasks = data.get("tasks") or []
        if tasks and isinstance(tasks[0], dict) and tasks[0].get("status_code") == 20000:
            for item in tasks[0].get("result") or []:
                if isinstance(item, dict):
                    name = (item.get("model_name") or "").strip()
                    if name:
                        models.append(name)
    if not models and ttl > 0:
        with _CLAUDE_MODELS_CACHE_LOCK:
            _, cached = _CLAUDE_MODELS_CACHE
            if cached:
                return list(cached)
    if ttl > 0 and models:
        with _CLAUDE_MODELS_CACHE_LOCK:
            _CLAUDE_MODELS_CACHE = (now + ttl, models)
    return models


def _resolve_claude_model_name() -> str:
    requested = (os.getenv("DATAFORSEO_CLAUDE_MODEL") or _DEFAULT_CLAUDE_MODEL).strip()
    if not requested:
        requested = _DEFAULT_CLAUDE_MODEL
    if not configured():
        return requested
    available = list_claude_llm_models()
    if available and requested not in available:
        logger.warning(
            "DATAFORSEO_CLAUDE_MODEL=%s not in DataForSEO models (%s); using %s",
            requested,
            ", ".join(available[:5]) + ("…" if len(available) > 5 else ""),
            _DEFAULT_CLAUDE_MODEL,
        )
        return _DEFAULT_CLAUDE_MODEL if _DEFAULT_CLAUDE_MODEL in available else available[0]
    return requested


def _claude_model_name() -> str:
    return _resolve_claude_model_name()


def _claude_item_sections(item: dict) -> List[dict]:
    """Secciones de un item (directas o bajo message)."""
    sections = item.get("sections")
    if isinstance(sections, list):
        return [s for s in sections if isinstance(s, dict)]
    msg = item.get("message")
    if isinstance(msg, dict):
        nested = msg.get("sections")
        if isinstance(nested, list):
            return [s for s in nested if isinstance(s, dict)]
    return []


def _claude_append_source(sources: List[dict], seen_urls: set[str], ann: dict) -> None:
    if not isinstance(ann, dict):
        return
    url = (ann.get("url") or ann.get("link") or "").strip()
    if not url:
        return
    key = url.lower().rstrip("/")
    if key in seen_urls:
        return
    seen_urls.add(key)
    label = (ann.get("title") or ann.get("label") or ann.get("domain") or url)[:500]
    sources.append({"url": url, "label": label, "title": label})


def parse_claude_llm_response_result(row: Optional[dict]) -> Tuple[str, List[dict]]:
    """Extrae texto y fuentes citadas de result[0] de llm_responses/live."""
    if not isinstance(row, dict):
        return "", []
    text_parts: List[str] = []
    sources: List[dict] = []
    seen_urls: set[str] = set()
    items = row.get("items") if isinstance(row.get("items"), list) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_type = (item.get("type") or "").strip().lower()
        if item_type and item_type not in ("message",):
            continue
        for sec in _claude_item_sections(item):
            if sec.get("type") == "text":
                t = sec.get("text")
                if isinstance(t, str) and t.strip():
                    text_parts.append(t.strip())
            ann_list = sec.get("annotations")
            if isinstance(ann_list, list):
                for ann in ann_list:
                    _claude_append_source(sources, seen_urls, ann)
        for key in ("annotations",):
            ann_list = item.get(key)
            if not isinstance(ann_list, list):
                msg = item.get("message")
                if isinstance(msg, dict):
                    ann_list = msg.get(key)
            if isinstance(ann_list, list):
                for ann in ann_list:
                    _claude_append_source(sources, seen_urls, ann)
    return "\n\n".join(text_parts), sources


def fetch_claude_llm_response_live(prompt: str, country_iso: str) -> Tuple[Optional[dict], Optional[str]]:
    """
    POST ai_optimization/claude/llm_responses/live.
    Devuelve (row, error_message).
    """
    if not configured():
        return None, "DataForSEO no configurado"
    user_prompt = (prompt or "").strip()[:500]
    if not user_prompt:
        return None, "prompt vacío"
    cc = (country_iso or "US").strip().upper()[:2]
    web_cc = resolve_claude_web_search_country_iso(cc)
    if web_cc != cc:
        logger.info(
            "Claude web search country %s -> %s (DataForSEO no admite %s)",
            cc,
            web_cc,
            cc,
        )
    payload = [
        {
            "user_prompt": user_prompt,
            "model_name": _claude_model_name(),
            "web_search": True,
            "web_search_country_iso_code": web_cc,
            "max_output_tokens": 2048,
        }
    ]
    path = "ai_optimization/claude/llm_responses/live"
    data = _post_json(path, payload, timeout=_claude_timeout())
    row = _first_task_result(data)
    if row:
        return row, None
    if not _task_ok(data):
        msg = (data or {}).get("status_message") or "DataForSEO error"
        return None, str(msg)[:500]
    tasks = (data or {}).get("tasks") or []
    if tasks and isinstance(tasks[0], dict):
        tmsg = tasks[0].get("status_message") or "task failed"
        return None, str(tmsg)[:500]
    return None, "sin resultado Claude"


def query_claude_llm_for_scan(prompt: str, country_iso: str) -> dict:
    """Mismo shape que cloro_api._query_one para persistir en ScanResult."""
    row, err = fetch_claude_llm_response_live(prompt, country_iso)
    if err or not row:
        logger.warning(
            "Claude scan failed: %s (model=%s country=%s prompt=%.80s)",
            err or "claude_failed",
            _claude_model_name(),
            (country_iso or "").upper()[:2],
            (prompt or "").strip(),
        )
        return {
            "provider": "claude",
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": [],
            "error": err or "claude_failed",
        }
    text, sources = parse_claude_llm_response_result(row)
    if not (text or "").strip():
        logger.warning(
            "Claude scan empty text (model=%s country=%s prompt=%.80s)",
            _claude_model_name(),
            (country_iso or "").upper()[:2],
            (prompt or "").strip(),
        )
        return {
            "provider": "claude",
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": sources,
            "error": "empty_result_text",
        }
    return {
        "provider": "claude",
        "prompt": prompt,
        "success": True,
        "text": text,
        "sources": sources,
    }


def _perplexity_timeout() -> float:
    raw = (os.getenv("DATAFORSEO_PERPLEXITY_TIMEOUT") or "120").strip()
    try:
        return max(30.0, float(raw))
    except ValueError:
        return 120.0


def _perplexity_models_cache_ttl_seconds() -> float:
    raw = (os.getenv("DATAFORSEO_PERPLEXITY_MODELS_CACHE_SECONDS") or "3600").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 3600.0


def list_perplexity_llm_models(force_refresh: bool = False) -> List[str]:
    """
    Modelos de DataForSEO Perplexity LLM Responses.
    GET /v3/ai_optimization/perplexity/llm_responses/models (sin cargo).
    Live es el único modo: task_post_supported viene en false.
    """
    global _PERPLEXITY_MODELS_CACHE
    ttl = _perplexity_models_cache_ttl_seconds()
    now = time.monotonic()
    if not force_refresh and ttl > 0:
        with _PERPLEXITY_MODELS_CACHE_LOCK:
            expires, cached = _PERPLEXITY_MODELS_CACHE
            if cached and expires > now:
                return list(cached)

    data = _get_json("ai_optimization/perplexity/llm_responses/models", timeout=15.0)
    models: List[str] = []
    if _task_ok(data):
        tasks = data.get("tasks") or []
        if tasks and isinstance(tasks[0], dict) and tasks[0].get("status_code") == 20000:
            for item in tasks[0].get("result") or []:
                if isinstance(item, dict):
                    name = (item.get("model_name") or "").strip()
                    if name:
                        models.append(name)
    if not models and ttl > 0:
        with _PERPLEXITY_MODELS_CACHE_LOCK:
            _, cached = _PERPLEXITY_MODELS_CACHE
            if cached:
                return list(cached)
    if ttl > 0 and models:
        with _PERPLEXITY_MODELS_CACHE_LOCK:
            _PERPLEXITY_MODELS_CACHE = (now + ttl, models)
    return models


def _resolve_perplexity_model_name() -> str:
    requested = (os.getenv("DATAFORSEO_PERPLEXITY_MODEL") or _DEFAULT_PERPLEXITY_MODEL).strip()
    if not requested:
        requested = _DEFAULT_PERPLEXITY_MODEL
    if not configured():
        return requested
    available = list_perplexity_llm_models()
    if available and requested not in available:
        fallback = _DEFAULT_PERPLEXITY_MODEL if _DEFAULT_PERPLEXITY_MODEL in available else available[0]
        logger.warning(
            "DATAFORSEO_PERPLEXITY_MODEL=%s not in DataForSEO models (%s); using %s",
            requested,
            ", ".join(available),
            fallback,
        )
        return fallback
    return requested


def _strip_perplexity_think(text: str) -> str:
    """Quita el bloque <think> de sonar. Si la respuesta queda vacía, conserva el texto interno."""
    raw = (text or "").strip()
    if "<think>" not in raw.lower():
        return raw
    stripped = _PERPLEXITY_THINK_RE.sub("", raw).strip()
    if stripped and "<think>" not in stripped.lower():
        return stripped
    return re.sub(r"</?think>", "", raw, flags=re.IGNORECASE).strip()


def _perplexity_fan_out_queries(row: Optional[dict]) -> List[str]:
    if not isinstance(row, dict):
        return []
    raw = row.get("fan_out_queries")
    if not isinstance(raw, list):
        return []
    out: List[str] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            query = item.strip()
        elif isinstance(item, dict):
            query = str(item.get("query") or item.get("text") or "").strip()
        else:
            query = ""
        if not query:
            continue
        key = query.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(query)
    return out


def parse_perplexity_llm_response_result(row: Optional[dict]) -> Tuple[str, List[dict], List[str]]:
    """Texto, fuentes y fan-out de result[0] de perplexity/llm_responses/live."""
    text, sources = parse_claude_llm_response_result(row)
    return _strip_perplexity_think(text), sources, _perplexity_fan_out_queries(row)


def _first_task_cost_usd(data: Optional[dict]) -> Optional[float]:
    if not isinstance(data, dict):
        return None
    tasks = data.get("tasks") or []
    if tasks and isinstance(tasks[0], dict) and tasks[0].get("cost") is not None:
        try:
            return float(tasks[0]["cost"])
        except (TypeError, ValueError):
            return None
    top = data.get("cost")
    if top is None:
        return None
    try:
        return float(top)
    except (TypeError, ValueError):
        return None


def fetch_perplexity_llm_response_live(
    prompt: str, country_iso: str
) -> Tuple[Optional[dict], Optional[str], Dict[str, Any]]:
    """
    POST ai_optimization/perplexity/llm_responses/live.
    Devuelve (row, error, meta). meta incluye cost_usd del task (tarifa DataForSEO + tokens).
    """
    model_name = _resolve_perplexity_model_name()
    meta: Dict[str, Any] = {"model_name": model_name, "cost_usd": None, "web_search_country": None}
    if not configured():
        return None, "DataForSEO no configurado", meta
    user_prompt = (prompt or "").strip()
    if len(user_prompt) > 500:
        logger.info("Perplexity user_prompt truncado de %s a 500 caracteres", len(user_prompt))
        user_prompt = user_prompt[:500]
    if not user_prompt:
        return None, "prompt vacío", meta
    cc = (country_iso or "US").strip().upper()[:2]
    web_cc = resolve_claude_web_search_country_iso(cc)
    meta["web_search_country"] = web_cc
    if web_cc != cc:
        logger.info(
            "Perplexity web search country %s -> %s (DataForSEO no admite %s)",
            cc,
            web_cc,
            cc,
        )
    payload = [
        {
            "user_prompt": user_prompt,
            "model_name": model_name,
            "max_output_tokens": 2048,
            "web_search_country_iso_code": web_cc,
        }
    ]
    path = "ai_optimization/perplexity/llm_responses/live"
    data = _post_json(path, payload, timeout=_perplexity_timeout())
    meta["cost_usd"] = _first_task_cost_usd(data)
    row = _first_task_result(data)
    if row:
        if row.get("money_spent") is not None:
            try:
                meta["money_spent"] = float(row.get("money_spent"))
            except (TypeError, ValueError):
                pass
        meta["input_tokens"] = row.get("input_tokens")
        meta["output_tokens"] = row.get("output_tokens")
        meta["web_search"] = row.get("web_search")
        if row.get("model_name"):
            meta["model_name"] = row.get("model_name")
        return row, None, meta
    if not _task_ok(data):
        msg = (data or {}).get("status_message") or "DataForSEO error"
        return None, str(msg)[:500], meta
    tasks = (data or {}).get("tasks") or []
    if tasks and isinstance(tasks[0], dict):
        tmsg = tasks[0].get("status_message") or "task failed"
        return None, str(tmsg)[:500], meta
    return None, "sin resultado Perplexity", meta


def query_perplexity_llm_for_scan(prompt: str, country_iso: str) -> dict:
    """Mismo shape que cloro_api._query_one para persistir provider=perplexity."""
    row, err, meta = fetch_perplexity_llm_response_live(prompt, country_iso)
    model_name = str(meta.get("model_name") or _DEFAULT_PERPLEXITY_MODEL)
    if err or not row:
        logger.warning(
            "Perplexity scan failed: %s (model=%s country=%s prompt=%.80s)",
            err or "perplexity_failed",
            model_name,
            (country_iso or "").upper()[:2],
            (prompt or "").strip(),
        )
        return {
            "provider": "perplexity",
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": [],
            "error": err or "perplexity_failed",
            "model": model_name,
            "dfs_cost_usd": meta.get("cost_usd"),
        }
    text, sources, queries = parse_perplexity_llm_response_result(row)
    extracts: Dict[str, Any] = {
        "engine": "dataforseo",
        "model_name": model_name,
        "query_fanout_supported": True,
    }
    if queries:
        extracts["search_queries"] = queries
    if not (text or "").strip():
        logger.warning(
            "Perplexity scan empty text (model=%s country=%s prompt=%.80s)",
            model_name,
            (country_iso or "").upper()[:2],
            (prompt or "").strip(),
        )
        return {
            "provider": "perplexity",
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": sources,
            "cloro_extracts": extracts,
            "error": "empty_result_text",
            "model": model_name,
            "dfs_cost_usd": meta.get("cost_usd"),
        }
    logger.info(
        "Perplexity DataForSEO ok model=%s country=%s tokens=%s/%s cost_usd=%s sources=%s fanout=%s",
        model_name,
        meta.get("web_search_country"),
        meta.get("input_tokens"),
        meta.get("output_tokens"),
        meta.get("cost_usd"),
        len(sources),
        len(queries),
    )
    return {
        "provider": "perplexity",
        "prompt": prompt,
        "success": True,
        "text": text,
        "sources": sources,
        "cloro_extracts": extracts,
        "model": model_name,
        "dfs_cost_usd": meta.get("cost_usd"),
    }


def fetch_dataforseo_bundle_for_brand(url: str, country_iso: str) -> Dict[str, Any]:
    """
    Panel “Visión general”: solo citaciones (referring_pages del resumen de backlinks).
    """
    if not _credentials():
        return {
            "configured": False,
            "message": "Configurá DATAFORSEO_LOGIN y DATAFORSEO_PASSWORD (o DATAFORSEO_USER / DATAFORSEO_API_PASSWORD) para citaciones.",
        }
    target = domain_from_brand_url(url)
    if not target:
        return {"configured": True, "error": "URL de marca inválida"}

    backlinks_timeout = float(os.getenv("DATAFORSEO_BACKLINKS_TIMEOUT", "30"))
    backlinks_row = fetch_backlinks_summary_row(target, timeout=backlinks_timeout)

    out: Dict[str, Any] = {
        "configured": True,
        "target": target,
        "referring_pages": backlinks_row.get("referring_pages") if backlinks_row else None,
        "citations_count": backlinks_row.get("referring_pages") if backlinks_row else None,
        "api_error": None,
    }
    if not backlinks_row:
        out["api_error"] = (
            "No se obtuvo resumen de backlinks (DataForSEO). Revisá saldo, credenciales y plan API."
        )
    return out


def fetch_domain_rank_overview_for_domain(
    domain: str,
    location_code: int,
    language_code: str,
    limit: int = 1,
) -> Dict[str, Any]:
    """
    DataForSEO Labs: domain_rank_overview para comparar con métricas tipo Ahrefs.
    """
    if not domain or not configured():
        return {"items": [], "api_error": "DataForSEO no configurado o dominio inválido."}
    payload = [
        {
            "target": domain,
            "location_code": int(location_code),
            "language_code": (language_code or "en")[:8],
            "limit": max(1, min(int(limit or 1), 1000)),
        }
    ]
    data = _post_json(
        "dataforseo_labs/google/domain_rank_overview/live",
        payload,
        timeout=float(os.getenv("DATAFORSEO_LABS_TIMEOUT", "45")),
    )
    row = _first_task_result(data)
    items = row.get("items") if isinstance(row, dict) else []
    return {
        "items": items if isinstance(items, list) else [],
        "api_error": None if row else "No se pudo obtener domain_rank_overview.",
    }


def _extract_ranked_keyword(item: Dict[str, Any]) -> str:
    if not isinstance(item, dict):
        return ""
    kw = item.get("keyword")
    if isinstance(kw, str) and kw.strip():
        return kw.strip()
    kd = item.get("keyword_data")
    if isinstance(kd, dict):
        raw = kd.get("keyword")
        if isinstance(raw, str):
            return raw.strip()
    return ""


def _extract_ranked_keyword_position(item: Dict[str, Any]) -> Optional[int]:
    if not isinstance(item, dict):
        return None
    ra = item.get("rank_absolute")
    if isinstance(ra, (int, float)):
        return int(ra)
    rse = item.get("ranked_serp_element")
    if isinstance(rse, dict):
        serp_item = rse.get("serp_item")
        if isinstance(serp_item, dict):
            ra2 = serp_item.get("rank_absolute")
            if isinstance(ra2, (int, float)):
                return int(ra2)
    return None


def _extract_ranked_keyword_search_volume(item: Dict[str, Any]) -> Optional[int]:
    if not isinstance(item, dict):
        return None
    ki = item.get("keyword_info")
    if isinstance(ki, dict):
        sv = ki.get("search_volume")
        if isinstance(sv, (int, float)):
            return int(sv)
    sv2 = item.get("search_volume")
    if isinstance(sv2, (int, float)):
        return int(sv2)
    return None


def fetch_ranked_keywords_for_domain(
    domain: str,
    location_code: int,
    language_code: str,
    limit: int = 300,
) -> Dict[str, Any]:
    """
    DataForSEO Labs: ranked_keywords (Google) para comparar keywords no branded.
    """
    if not domain or not configured():
        return {"rows": [], "api_error": "DataForSEO no configurado o dominio inválido."}
    payload = [
        {
            "target": domain,
            "location_code": int(location_code),
            "language_code": (language_code or "en")[:8],
            "limit": max(1, min(int(limit or 300), 1000)),
        }
    ]
    data = _post_json(
        "dataforseo_labs/google/ranked_keywords/live",
        payload,
        timeout=float(os.getenv("DATAFORSEO_LABS_TIMEOUT", "60")),
    )
    row = _first_task_result(data)
    items = row.get("items") if isinstance(row, dict) else []
    if not isinstance(items, list):
        items = []
    rows: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        kw = _extract_ranked_keyword(it)
        if not kw:
            continue
        rows.append(
            {
                "keyword": kw,
                "position": _extract_ranked_keyword_position(it),
                "search_volume": _extract_ranked_keyword_search_volume(it),
            }
        )
    return {
        "rows": rows,
        "api_error": None if row else "No se pudo obtener ranked_keywords.",
    }


def _strip_panel_internal_cache_keys(d: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if not str(k).startswith("_panel_")}


def read_dataforseo_panel_cache_for_display(brand: "Brand") -> Dict[str, Any]:
    """
    Solo lectura: devuelve lo guardado en el último análisis (mismo dominio que la URL actual de la marca).
    No llama a la API de DataForSEO.
    """
    if not _credentials():
        return {
            "configured": False,
            "message": "Configurá DATAFORSEO_LOGIN y DATAFORSEO_PASSWORD (o DATAFORSEO_USER / DATAFORSEO_API_PASSWORD) para citaciones.",
        }
    target = domain_from_brand_url(brand.url or "")
    if not target:
        return {"configured": True, "error": "URL de marca inválida"}
    target_l = target.strip().lower()
    raw = getattr(brand, "dataforseo_panel_cache", None)
    if isinstance(raw, dict) and (raw.get("target") or "").strip().lower() == target_l:
        return _strip_panel_internal_cache_keys(raw)
    return {
        "configured": True,
        "target": target,
        "referring_pages": None,
        "citations_count": None,
        "api_error": None,
        "message": "Los datos de citaciones se actualizan al completar un análisis.",
    }


def refresh_dataforseo_panel_cache_for_brand(db: "Session", brand: "Brand") -> None:
    """Llama a DataForSEO y persiste el bloque del panel en la marca (al completar un análisis)."""
    from sqlalchemy.orm.attributes import flag_modified

    if not _credentials():
        return
    prelim = fetch_dataforseo_bundle_for_brand(brand.url or "", brand.country_iso or "us")
    to_store = {
        **prelim,
        "_panel_fetched_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        brand.dataforseo_panel_cache = to_store
        flag_modified(brand, "dataforseo_panel_cache")
        db.add(brand)
        db.commit()
    except Exception as e:
        logger.warning("No se pudo persistir dataforseo_panel_cache (brand=%s): %s", brand.id, e)
        try:
            db.rollback()
        except Exception:
            pass


def fetch_lighthouse_performance(site_url: str, for_mobile: bool = False) -> Optional[float]:
    """Puntuación performance 0–100 de Lighthouse (OnPage API)."""
    if not site_url or not configured():
        return None
    u = site_url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    payload = [{"url": u, "for_mobile": bool(for_mobile), "categories": ["performance"]}]
    data = _post_json(
        "on_page/lighthouse/live/json",
        payload,
        timeout=float(os.getenv("DATAFORSEO_LIGHTHOUSE_TIMEOUT", "120")),
    )
    row = _first_task_result(data)
    if not row:
        return None
    cats = row.get("categories")
    if not isinstance(cats, dict):
        return None
    perf = cats.get("performance")
    if not isinstance(perf, dict):
        return None
    sc = perf.get("score")
    if sc is None:
        return None
    try:
        f = float(sc)
        return round(f * 100, 1) if f <= 1.0 else round(f, 1)
    except (TypeError, ValueError):
        return None


def fetch_referring_domains(domain: str, limit: int = 400) -> List[Dict[str, Any]]:
    if not domain or not configured():
        return []
    lim = max(1, min(int(limit or 100), 1000))
    payload = [
        {
            "target": domain,
            "limit": lim,
            "include_subdomains": True,
            "exclude_internal_backlinks": True,
            "backlinks_status_type": "live",
            "internal_list_limit": 5,
        }
    ]
    data = _post_json(
        "backlinks/referring_domains/live",
        payload,
        timeout=float(os.getenv("DATAFORSEO_BACKLINKS_TIMEOUT", "45")),
    )
    row = _first_task_result(data)
    if not row:
        return []
    items = row.get("items")
    return items if isinstance(items, list) else []


def fetch_one_backlink_per_domain(domain: str, limit: int = 120) -> Dict[str, Any]:
    """Un backlink vivo por dominio de referencia, con la URL de la página que enlaza."""
    if not domain or not configured():
        return {"items": [], "cost_usd": 0.0}
    lim = max(1, min(int(limit or 100), 1000))
    payload = [
        {
            "target": domain,
            "limit": lim,
            "mode": "one_per_domain",
            "include_subdomains": True,
            "exclude_internal_backlinks": True,
            "backlinks_status_type": "live",
            "order_by": ["domain_from_rank,desc"],
        }
    ]
    data = _post_json(
        "backlinks/backlinks/live",
        payload,
        timeout=float(os.getenv("DATAFORSEO_BACKLINKS_TIMEOUT", "45")),
    )
    row = _first_task_result(data)
    items = row.get("items") if isinstance(row, dict) else None
    return {
        "items": items if isinstance(items, list) else [],
        "cost_usd": _response_cost_usd(data),
    }


def serp_google_organic(
    keyword: str,
    location_code: int,
    language_code: str,
    depth: int,
    timeout_s: Optional[float] = None,
    *,
    load_async_ai_overview: bool = False,
    method: str = "live",
) -> Optional[Dict[str, Any]]:
    """
    Google Organic SERP (advanced).

    ``method``:
      - ``live``: ``serp/google/organic/live/advanced`` (espera síncrona).
      - ``standard``: ``task_post`` + poll ``task_get/advanced/{id}`` hasta ready
        (recomendado con depth alto + ``load_async_ai_overview``; Live a menudo
        corta por timeout y devolvía ``None`` sin detalle).
    """
    if not keyword or not configured():
        return None
    dep = max(1, min(int(depth or 10), 100))
    task: Dict[str, Any] = {
        "keyword": keyword,
        "location_code": int(location_code),
        "language_code": (language_code or "en")[:8],
        "depth": dep,
        "device": "desktop",
    }
    if load_async_ai_overview:
        # Sin esto DFS marca aio_shown/asynchronous pero references/items vienen vacíos.
        task["load_async_ai_overview"] = True

    mode = (method or "live").strip().lower()
    if mode == "standard":
        return _serp_google_organic_standard(task, keyword=keyword, timeout_s=timeout_s)

    live_timeout = float(
        timeout_s
        if timeout_s is not None
        else os.getenv("DATAFORSEO_SERP_TIMEOUT", "180" if load_async_ai_overview else "90")
    )
    data = _post_json("serp/google/organic/live/advanced", [task], timeout=live_timeout)
    result = _serp_result_from_response(data, keyword=keyword, mode="live")
    if result is not None:
        return result
    # Fallback: Live falló (timeout HTTP / carga) → Standard con poll-until-ready.
    logger.info(
        "SERP live vacío/falló; fallback standard keyword=%r depth=%s aio=%s",
        (keyword or "")[:80],
        dep,
        load_async_ai_overview,
    )
    return _serp_google_organic_standard(task, keyword=keyword, timeout_s=timeout_s)


_SERP_TASK_PENDING = frozenset({40601, 40602})


def _serp_result_from_response(
    data: Optional[dict],
    *,
    keyword: str,
    mode: str,
) -> Optional[Dict[str, Any]]:
    if not data:
        logger.warning("SERP %s no response keyword=%r", mode, (keyword or "")[:80])
        return None
    top_sc = data.get("status_code")
    if top_sc != 20000:
        logger.warning(
            "SERP %s top status=%s msg=%s keyword=%r",
            mode,
            top_sc,
            data.get("status_message"),
            (keyword or "")[:80],
        )
        return None
    tasks = data.get("tasks") or []
    if not tasks or not isinstance(tasks[0], dict):
        logger.warning("SERP %s empty tasks keyword=%r", mode, (keyword or "")[:80])
        return None
    task0 = tasks[0]
    sc = task0.get("status_code")
    if sc in _SERP_TASK_PENDING:
        return None  # caller polls
    if sc != 20000:
        logger.warning(
            "SERP %s task status=%s msg=%s keyword=%r",
            mode,
            sc,
            task0.get("status_message"),
            (keyword or "")[:80],
        )
        return None
    results = task0.get("result") or []
    if not results or not isinstance(results[0], dict):
        logger.warning("SERP %s empty result keyword=%r", mode, (keyword or "")[:80])
        return None
    return results[0]


def _serp_google_organic_standard(
    task: Dict[str, Any],
    *,
    keyword: str,
    timeout_s: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """task_post + poll task_get/advanced hasta 20000 (backoff)."""
    post_body = [dict(task)]
    # priority 2 = high (más estable bajo carga; costo extra menor que reintentos fallidos)
    post_body[0].setdefault("priority", 2)
    post_timeout = float(os.getenv("DATAFORSEO_SERP_TASK_POST_TIMEOUT", "60"))
    data = _post_json("serp/google/organic/task_post", post_body, timeout=post_timeout)
    if not data or data.get("status_code") != 20000:
        logger.warning(
            "SERP standard task_post fail status=%s msg=%s keyword=%r",
            (data or {}).get("status_code"),
            (data or {}).get("status_message"),
            (keyword or "")[:80],
        )
        return None
    tasks = data.get("tasks") or []
    if not tasks or not isinstance(tasks[0], dict):
        return None
    task0 = tasks[0]
    if task0.get("status_code") not in (20000, 20100):
        # 20100 = Task Created
        logger.warning(
            "SERP standard task_post task status=%s msg=%s keyword=%r",
            task0.get("status_code"),
            task0.get("status_message"),
            (keyword or "")[:80],
        )
        return None
    task_id = (task0.get("id") or "").strip()
    if not task_id:
        logger.warning("SERP standard task_post sin id keyword=%r", (keyword or "")[:80])
        return None

    deadline = time.monotonic() + float(
        timeout_s
        if timeout_s is not None
        else os.getenv("DATAFORSEO_SERP_STANDARD_TIMEOUT", "300")
    )
    delay = float(os.getenv("DATAFORSEO_SERP_POLL_INITIAL_SEC", "3"))
    max_delay = float(os.getenv("DATAFORSEO_SERP_POLL_MAX_SEC", "20"))
    get_timeout = float(os.getenv("DATAFORSEO_SERP_TASK_GET_TIMEOUT", "60"))
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        if attempt > 1 or delay > 0:
            time.sleep(min(delay, max(0.0, deadline - time.monotonic())))
        got = _get_json(f"serp/google/organic/task_get/advanced/{task_id}", timeout=get_timeout)
        if not got:
            delay = min(max_delay, delay * 1.5 if delay else 3.0)
            continue
        tasks_g = got.get("tasks") or []
        t0 = tasks_g[0] if tasks_g and isinstance(tasks_g[0], dict) else {}
        sc = t0.get("status_code") if t0 else got.get("status_code")
        if sc in _SERP_TASK_PENDING or sc is None:
            logger.info(
                "SERP standard pending id=%s status=%s attempt=%s keyword=%r",
                task_id[:18],
                sc,
                attempt,
                (keyword or "")[:60],
            )
            delay = min(max_delay, (delay or 3.0) * 1.5)
            continue
        result = _serp_result_from_response(got, keyword=keyword, mode="standard")
        if result is not None:
            return result
        # Error definitivo (no pending)
        return None
    logger.warning(
        "SERP standard poll timeout id=%s attempts=%s keyword=%r",
        task_id[:18],
        attempt,
        (keyword or "")[:80],
    )
    return None


def referring_domains_match_domains(
    ref_items: Optional[List[Dict[str, Any]]],
    domain_suffixes: List[str],
) -> Dict[str, bool]:
    """True si algún ítem de referring_domains contiene el sufijo (p. ej. wikipedia.org)."""
    out: Dict[str, bool] = {d: False for d in domain_suffixes}
    for item in ref_items or []:
        if not isinstance(item, dict):
            continue
        dom = (item.get("domain") or "").lower()
        for canonical in domain_suffixes:
            c = canonical.lower().replace("www.", "")
            if not c:
                continue
            if dom == c or dom.endswith("." + c) or c in dom:
                out[canonical] = True
    return out


def count_serp_organic_items(serp: Optional[Dict[str, Any]]) -> int:
    if not serp or not isinstance(serp, dict):
        return 0
    items = serp.get("items")
    if not isinstance(items, list):
        return 0
    n = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        if it.get("type") == "organic":
            n += 1
        elif it.get("rank_group") is not None and (it.get("url") or it.get("domain")):
            n += 1
    return n if n else len(items)


def fetch_page_text_content_parsing_live_detail(
    url: str,
    *,
    timeout_s: Optional[float] = None,
) -> Tuple[str, Optional[str]]:
    """
    Como ``fetch_page_text_content_parsing_live`` pero con motivo de fallo
    (paywall/timeout/DFS error) para logging de cobertura.
    """
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        return "", "invalid_url"
    if not _credentials():
        return "", "dfs_not_configured"
    payload = [{"url": u, "markdown_view": True}]
    timeout = float(
        timeout_s
        if timeout_s is not None
        else os.getenv("DATAFORSEO_CONTENT_PARSING_TIMEOUT", "45")
    )
    try:
        data = _post_json("on_page/content_parsing/live", payload, timeout=timeout)
    except Exception as e:
        err_s = str(e).lower()
        if "timeout" in err_s or "timed out" in err_s:
            return "", f"timeout:{e}"
        return "", f"exception:{e}"
    if not data:
        return "", "dfs_no_response"
    if data.get("status_code") != 20000:
        return "", f"dfs_top:{data.get('status_code')}:{data.get('status_message')}"
    tasks = data.get("tasks") or []
    if not tasks or not isinstance(tasks[0], dict):
        return "", "dfs_empty_tasks"
    t0 = tasks[0]
    if t0.get("status_code") != 20000:
        return "", f"dfs_task:{t0.get('status_code')}:{t0.get('status_message')}"
    results = t0.get("result") or []
    max_chars = int(os.getenv("CITATION_PAGE_MAX_TEXT_CHARS", "16000"))
    for block in results:
        if not isinstance(block, dict):
            continue
        for it in block.get("items") or []:
            if not isinstance(it, dict):
                continue
            md = it.get("page_as_markdown")
            if isinstance(md, str) and md.strip():
                s = md.strip()
                return (s[:max_chars] if len(s) > max_chars else s), None
    # DFS OK pero sin markdown → paywall, JS-only, blocked, etc.
    return "", "empty_content"


def fetch_page_text_content_parsing_live(url: str, *, timeout_s: Optional[float] = None) -> str:
    """
    Texto/markdown del HTML vía OnPage API content_parsing/live (mismo costo aprox. que Instant Pages).
    Usado para verificar menciones de marca en el contenido publicado (crawler DataForSEO).
    """
    text, _err = fetch_page_text_content_parsing_live_detail(url, timeout_s=timeout_s)
    return text


def _instant_pages_html(item: Dict[str, Any]) -> str:
    js = item.get("custom_js_response")
    if isinstance(js, str) and "<" in js:
        return js.strip()
    if isinstance(js, dict):
        for key in ("outerHTML", "html", "result", "value"):
            raw = js.get(key)
            if isinstance(raw, str) and "<" in raw:
                return raw.strip()
    for key in ("page_as_html", "html", "content"):
        raw = item.get(key)
        if isinstance(raw, str) and "<" in raw and len(raw) > 200:
            return raw.strip()
    return ""


def _html_from_instant_pages_meta(item: Dict[str, Any]) -> str:
    """Instant Pages a menudo no devuelve outerHTML; el ítem sí trae title/H1s si el crawl funcionó."""
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    title = str(meta.get("title") or "").strip()
    desc = str(meta.get("description") or "").strip()
    htags = meta.get("htags") if isinstance(meta.get("htags"), dict) else {}
    if not title and not htags:
        return ""
    parts = ["<!DOCTYPE html><html><head>"]
    if title:
        parts.append(f"<title>{html_lib.escape(title)}</title>")
    if desc:
        parts.append(f'<meta name="description" content="{html_lib.escape(desc, quote=True)}">')
    parts.append("</head><body>")
    for tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        vals = htags.get(tag)
        if not isinstance(vals, list):
            continue
        for v in vals:
            if isinstance(v, str) and v.strip():
                parts.append(f"<{tag}>{html_lib.escape(v.strip())}</{tag}>")
    parts.append("</body></html>")
    return "".join(parts)


def fetch_home_html_via_dataforseo(url: str, *, timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """
    Home vía OnPage Instant Pages (navegador remoto + JS). Fallback cuando el fetch directo
    recibe captcha/WAF (HTTP 202 SiteGround, Cloudflare, etc.).
    """
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        return {"html": "", "status_code": 0, "error": "invalid_url", "cost_usd": 0.0}
    if not _credentials():
        return {"html": "", "status_code": 0, "error": "dfs_not_configured", "cost_usd": 0.0}
    timeout = float(
        timeout_s
        if timeout_s is not None
        else os.getenv("DATAFORSEO_INSTANT_PAGES_TIMEOUT", "90")
    )
    payload = [
        {
            "url": u,
            "enable_javascript": True,
            "accept_language": "es-ES,es;q=0.9,en;q=0.8",
            "custom_js": "return document.documentElement.outerHTML;",
        }
    ]
    try:
        data = _post_json("on_page/instant_pages", payload, timeout=timeout)
    except Exception as e:
        err_s = str(e).lower()
        kind = "timeout" if ("timeout" in err_s or "timed out" in err_s) else "exception"
        return {"html": "", "status_code": 0, "error": f"{kind}:{e}", "cost_usd": 0.0}
    if not data:
        return {"html": "", "status_code": 0, "error": "dfs_no_response", "cost_usd": 0.0}
    try:
        cost = float(((data.get("tasks") or [{}])[0] or {}).get("cost") or 0)
    except (TypeError, ValueError):
        cost = 0.0
    if data.get("status_code") != 20000:
        return {
            "html": "",
            "status_code": 0,
            "error": f"dfs_top:{data.get('status_code')}:{data.get('status_message')}",
            "cost_usd": cost,
        }
    row = _first_task_result(data) or {}
    items = row.get("items") if isinstance(row, dict) else None
    item = items[0] if isinstance(items, list) and items and isinstance(items[0], dict) else {}
    html = _instant_pages_html(item) or _html_from_instant_pages_meta(item)
    try:
        status = int(item.get("status_code") or row.get("status_code") or 0)
    except (TypeError, ValueError):
        status = 0
    if not html:
        return {
            "html": "",
            "status_code": status,
            "error": "empty_html",
            "cost_usd": cost,
        }
    cap = int(os.getenv("GEO_FETCH_MAX_HTML_CHARS", "400000") or "400000")
    if len(html) > cap:
        html = html[:cap]
    return {"html": html, "status_code": status or 200, "error": None, "cost_usd": cost}


def count_serp_watch_urls(serp: Optional[Dict[str, Any]]) -> int:
    if not serp or not isinstance(serp, dict):
        return 0
    items = serp.get("items")
    if not isinstance(items, list):
        return 0
    n = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        url = (it.get("url") or "").lower()
        if "youtube.com/watch" in url or "youtu.be/" in url:
            n += 1
    return n


# ISO 3166-1 numeric + 2000 = DataForSEO location_code for the country.
_COUNTRY_TO_ADS_LOC_LANG: Dict[str, Tuple[int, str]] = {
    "US": (2840, "en"),
    "CA": (2124, "en"),
    "ES": (2724, "es"),
    "MX": (2484, "es"),
    "AR": (2032, "es"),
    "CO": (2170, "es"),
    "CL": (2152, "es"),
    "PE": (2604, "es"),
    "UY": (2858, "es"),
    "EC": (2218, "es"),
    "VE": (2862, "es"),
    "BO": (2068, "es"),
    "BR": (2076, "pt"),
    "PY": (2600, "es"),
    "GT": (2320, "es"),
    "CR": (2188, "es"),
    "PA": (2591, "es"),
    "DO": (2214, "es"),
    "HN": (2340, "es"),
    "IE": (2372, "en"),
    "SV": (2222, "es"),
    "NI": (2558, "es"),
    "PR": (2630, "es"),
    "CU": (2192, "es"),
}


def ads_location_language(country_iso: str) -> Tuple[int, str]:
    """Location/language for Google Ads search volume and country-matched SERP."""
    cc = (country_iso or "US").strip().upper()[:2] or "US"
    if cc in _COUNTRY_TO_ADS_LOC_LANG:
        return _COUNTRY_TO_ADS_LOC_LANG[cc]
    return _llm_location_language(cc)


def _response_cost_usd(data: Optional[dict]) -> float:
    from app.dashboard.scan_api_costs import _dataforseo_tasks_cost_sum

    val = _dataforseo_tasks_cost_sum(data)
    return float(val) if val is not None else 0.0


def _parse_search_volume_row(it: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    kw = str(it.get("keyword") or "").strip()
    if not kw:
        return None
    vol = it.get("search_volume")
    try:
        # Google Ads omits search_volume when it has no published estimate.
        # Treat that as 0 so the UI does not look like a failed API call.
        vol_i = int(vol) if vol is not None else 0
    except (TypeError, ValueError):
        vol_i = 0
    cpc = it.get("cpc")
    try:
        cpc_f = float(cpc) if cpc is not None else None
    except (TypeError, ValueError):
        cpc_f = None
    comp = it.get("competition_index")
    if comp is None:
        comp = it.get("competition")
    try:
        comp_f = float(comp) if isinstance(comp, (int, float)) else None
    except (TypeError, ValueError):
        comp_f = None
    return {
        "keyword": kw,
        "search_volume": vol_i,
        "cpc": cpc_f,
        "competition": comp_f,
    }


def search_volume_items_from_response(data: Optional[dict]) -> List[Dict[str, Any]]:
    """
    Google Ads search_volume puts one object per keyword in tasks[0].result.
    Other DFS endpoints nest rows under result[0].items — accept both.
    """
    if not _task_ok(data):
        return []
    tasks = data.get("tasks") or []
    if not tasks or not isinstance(tasks[0], dict):
        return []
    t0 = tasks[0]
    if t0.get("status_code") != 20000:
        logger.warning(
            "DataForSEO search_volume task error: %s %s",
            t0.get("status_code"),
            (t0.get("status_message") or "")[:200],
        )
        return []
    results = t0.get("result") or []
    if not isinstance(results, list):
        return []
    out: List[Dict[str, Any]] = []
    for block in results:
        if not isinstance(block, dict):
            continue
        nested = block.get("items")
        if isinstance(nested, list) and nested:
            for it in nested:
                if isinstance(it, dict):
                    parsed = _parse_search_volume_row(it)
                    if parsed:
                        out.append(parsed)
            continue
        parsed = _parse_search_volume_row(block)
        if parsed:
            out.append(parsed)
    return out


def fetch_google_ads_search_volume(
    keywords: List[str],
    country_iso: str,
    *,
    timeout_s: Optional[float] = None,
) -> Dict[str, Any]:
    """
    DataForSEO keywords_data/google_ads/search_volume/live.
    Returns {items: [{keyword, search_volume, cpc, competition}], cost_usd, error}.
    """
    cleaned: List[str] = []
    seen: set[str] = set()
    for raw in keywords or []:
        k = re.sub(r"\s+", " ", str(raw or "").strip())
        if not k:
            continue
        key = k.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(k[:80])
    if not cleaned:
        return {"items": [], "cost_usd": 0.0, "error": None}
    if not configured():
        return {"items": [], "cost_usd": 0.0, "error": "DataForSEO no configurado"}

    loc, lang = ads_location_language(country_iso)
    timeout = float(timeout_s if timeout_s is not None else os.getenv("DATAFORSEO_ADS_VOLUME_TIMEOUT", "90"))
    items_out: List[Dict[str, Any]] = []
    cost_total = 0.0
    errors: List[str] = []
    # API max 1000 keywords / task.
    chunk_size = max(1, min(int(os.getenv("DATAFORSEO_ADS_VOLUME_CHUNK", "700")), 1000))
    for i in range(0, len(cleaned), chunk_size):
        chunk = cleaned[i : i + chunk_size]
        data = _post_json(
            "keywords_data/google_ads/search_volume/live",
            [{"location_code": loc, "language_code": lang, "keywords": chunk}],
            timeout=timeout,
        )
        cost_total += _response_cost_usd(data)
        parsed = search_volume_items_from_response(data)
        if not parsed:
            msg = None
            if isinstance(data, dict):
                tasks = data.get("tasks") or []
                t0 = tasks[0] if tasks and isinstance(tasks[0], dict) else {}
                msg = t0.get("status_message") or data.get("status_message")
            errors.append(
                f"chunk {i // chunk_size + 1}: sin filas de volumen"
                + (f" ({msg})" if msg else "")
            )
            continue
        items_out.extend(parsed)
    return {
        "items": items_out,
        "cost_usd": round(cost_total, 6),
        "error": "; ".join(errors) if errors else None,
        "location_code": loc,
        "language_code": lang,
    }


def _labs_items(data: Optional[dict]) -> List[Dict[str, Any]]:
    """DataForSEO Labs: tasks[0].result[0].items."""
    if not _task_ok(data):
        return []
    tasks = data.get("tasks") or []
    t0 = tasks[0] if tasks and isinstance(tasks[0], dict) else {}
    if t0.get("status_code") != 20000:
        logger.warning("DataForSEO Labs task error: %s %s", t0.get("status_code"), (t0.get("status_message") or "")[:200])
        return []
    out: List[Dict[str, Any]] = []
    for block in t0.get("result") or []:
        if isinstance(block, dict) and isinstance(block.get("items"), list):
            out.extend(it for it in block["items"] if isinstance(it, dict))
    return out


def fetch_bulk_keyword_difficulty(
    keywords: List[str],
    country_iso: str,
    *,
    timeout_s: Optional[float] = None,
) -> Dict[str, Any]:
    """
    dataforseo_labs/google/bulk_keyword_difficulty/live → {items: [{keyword, difficulty}], cost_usd, error}.
    difficulty: 0–100 (None si DFS no tiene dato).
    """
    cleaned: List[str] = []
    seen: set[str] = set()
    for raw in keywords or []:
        k = re.sub(r"\s+", " ", str(raw or "").strip())
        if k and k.casefold() not in seen:
            seen.add(k.casefold())
            cleaned.append(k[:80])
    if not cleaned:
        return {"items": [], "cost_usd": 0.0, "error": None}
    if not configured():
        return {"items": [], "cost_usd": 0.0, "error": "DataForSEO no configurado"}
    loc, lang = ads_location_language(country_iso)
    timeout = float(timeout_s if timeout_s is not None else os.getenv("DATAFORSEO_LABS_TIMEOUT", "60"))
    data = _post_json(
        "dataforseo_labs/google/bulk_keyword_difficulty/live",
        [{"location_code": loc, "language_code": lang, "keywords": cleaned[:1000]}],
        timeout=timeout,
    )
    items: List[Dict[str, Any]] = []
    for it in _labs_items(data):
        kw = str(it.get("keyword") or "").strip()
        kd = it.get("keyword_difficulty")
        if kw:
            items.append({"keyword": kw, "difficulty": int(kd) if isinstance(kd, (int, float)) else None})
    return {
        "items": items,
        "cost_usd": round(_response_cost_usd(data), 6),
        "error": None if items else "sin filas de dificultad",
    }


def fetch_keyword_suggestions(
    seed: str,
    country_iso: str,
    *,
    limit: int = 20,
    timeout_s: Optional[float] = None,
) -> Dict[str, Any]:
    """
    dataforseo_labs/google/keyword_suggestions/live → keywords que contienen la seed, con volumen, CPC y KD.
    {items: [{keyword, search_volume, cpc, difficulty, intent}], cost_usd, error}
    """
    seed = re.sub(r"\s+", " ", str(seed or "").strip())[:80]
    if not seed:
        return {"items": [], "cost_usd": 0.0, "error": None}
    if not configured():
        return {"items": [], "cost_usd": 0.0, "error": "DataForSEO no configurado"}
    loc, lang = ads_location_language(country_iso)
    timeout = float(timeout_s if timeout_s is not None else os.getenv("DATAFORSEO_LABS_TIMEOUT", "60"))
    data = _post_json(
        "dataforseo_labs/google/keyword_suggestions/live",
        [
            {
                "keyword": seed,
                "location_code": loc,
                "language_code": lang,
                "include_seed_keyword": False,
                "include_serp_info": False,
                "limit": max(1, min(int(limit), 100)),
                "order_by": ["keyword_info.search_volume,desc"],
            }
        ],
        timeout=timeout,
    )
    items: List[Dict[str, Any]] = []
    for it in _labs_items(data):
        kd_ = it.get("keyword_data") if isinstance(it.get("keyword_data"), dict) else it
        kw = str(kd_.get("keyword") or "").strip()
        if not kw:
            continue
        info = kd_.get("keyword_info") if isinstance(kd_.get("keyword_info"), dict) else {}
        props = kd_.get("keyword_properties") if isinstance(kd_.get("keyword_properties"), dict) else {}
        intent = kd_.get("search_intent_info") if isinstance(kd_.get("search_intent_info"), dict) else {}
        vol = info.get("search_volume")
        kd = props.get("keyword_difficulty")
        cpc = info.get("cpc")
        items.append(
            {
                "keyword": kw,
                "search_volume": int(vol) if isinstance(vol, (int, float)) else None,
                "cpc": float(cpc) if isinstance(cpc, (int, float)) else None,
                "difficulty": int(kd) if isinstance(kd, (int, float)) else None,
                "intent": str(intent.get("main_intent") or "") or None,
            }
        )
    return {
        "items": items,
        "cost_usd": round(_response_cost_usd(data), 6),
        "error": None if items else "sin sugerencias",
    }


def fetch_bulk_ranks(
    targets: List[str],
    *,
    rank_scale: str = "one_hundred",
    timeout_s: Optional[float] = None,
) -> Dict[str, Any]:
    """DataForSEO backlinks/bulk_ranks/live. Rank 0–100 when rank_scale=one_hundred."""
    cleaned: List[str] = []
    seen: set[str] = set()
    for raw in targets or []:
        t = str(raw or "").strip()
        if not t:
            continue
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(t)
    if not cleaned:
        return {"ranks": {}, "cost_usd": 0.0, "error": None}
    if not configured():
        return {"ranks": {}, "cost_usd": 0.0, "error": "DataForSEO no configurado"}

    timeout = float(timeout_s if timeout_s is not None else os.getenv("DATAFORSEO_BULK_RANKS_TIMEOUT", "60"))
    ranks: Dict[str, Optional[float]] = {}
    cost_total = 0.0
    errors: List[str] = []
    scale = rank_scale if rank_scale in ("one_hundred", "one_thousand") else "one_hundred"
    for i in range(0, len(cleaned), 1000):
        chunk = cleaned[i : i + 1000]
        data = _post_json(
            "backlinks/bulk_ranks/live",
            [{"targets": chunk, "rank_scale": scale}],
            timeout=timeout,
        )
        cost_total += _response_cost_usd(data)
        row = _first_task_result(data)
        if not row:
            errors.append(f"chunk {i // 1000 + 1}: sin resultado")
            continue
        for it in row.get("items") or []:
            if not isinstance(it, dict):
                continue
            target = str(it.get("target") or "").strip().lower()
            if not target:
                continue
            try:
                ranks[target] = float(it["rank"]) if it.get("rank") is not None else None
            except (TypeError, ValueError):
                ranks[target] = None
    return {
        "ranks": ranks,
        "cost_usd": round(cost_total, 6),
        "error": "; ".join(errors) if errors else None,
    }


def extract_organic_top10(serp: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """First 10 organic URLs from a DataForSEO Google organic result payload."""
    if not serp or not isinstance(serp, dict):
        return []
    items = serp.get("items")
    if not isinstance(items, list):
        return []
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        typ = (it.get("type") or "").strip().lower()
        if typ and typ != "organic":
            continue
        url = str(it.get("url") or "").strip()
        domain = str(it.get("domain") or "").strip().lower()
        if not domain and url:
            domain = domain_from_brand_url(url)
        if domain.startswith("www."):
            domain = domain[4:]
        if not url and not domain:
            continue
        pos = it.get("rank_group") or it.get("rank_absolute") or (len(out) + 1)
        try:
            pos_i = int(pos)
        except (TypeError, ValueError):
            pos_i = len(out) + 1
        out.append(
            {
                "position": pos_i,
                "url": url,
                "domain": domain,
                "title": str(it.get("title") or "")[:240],
            }
        )
        if len(out) >= 10:
            break
    return out


def fetch_youtube_video_info_live(video_id: str, *, country_iso: str = "US") -> Dict[str, str]:
    vid = (video_id or "").strip()
    if not vid:
        return {}
    loc, lang = ads_location_language(country_iso)
    data = _post_json(
        "serp/youtube/video_info/live/advanced",
        [{"video_id": vid, "location_code": loc, "language_code": lang, "device": "desktop"}],
        timeout=40.0,
    )
    task = _first_task_result(data)
    if not isinstance(task, dict):
        return {}
    title = str(task.get("title") or task.get("video_title") or "")[:240]
    desc = str(task.get("description") or task.get("video_description") or "")[:4000]
    # Never use result-level timestamp/datetime: that is the scrape time, not the upload date.
    published = None
    items = task.get("items")
    if isinstance(items, list):
        for it in items:
            if not isinstance(it, dict):
                continue
            title = title or str(it.get("title") or "")[:240]
            desc = desc or str(it.get("description") or "")[:4000]
            published = (
                published
                or it.get("date_published")
                or it.get("published_time")
                or it.get("publish_date")
                or it.get("upload_date")
                or it.get("timestamp")
            )
    return {
        "title": title.strip(),
        "description": desc.strip(),
        "published_at": published,
    }


def fetch_youtube_video_comments_live(
    video_id: str,
    *,
    country_iso: str = "US",
    limit: int = 15,
) -> List[str]:
    vid = (video_id or "").strip()
    if not vid:
        return []
    loc, lang = ads_location_language(country_iso)
    data = _post_json(
        "serp/youtube/video_comments/live/advanced",
        [{"video_id": vid, "location_code": loc, "language_code": lang, "device": "desktop"}],
        timeout=45.0,
    )
    task = _first_task_result(data)
    if not isinstance(task, dict):
        return []
    items = task.get("items")
    if not isinstance(items, list):
        items = task.get("comments") if isinstance(task.get("comments"), list) else []
    out: List[str] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        text = str(it.get("text") or it.get("comment") or it.get("description") or "").strip()
        if not text or text in ("[deleted]", "[removed]"):
            continue
        out.append(text[:500])
        if len(out) >= max(1, int(limit)):
            break
    return out