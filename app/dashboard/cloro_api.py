"""
cloro.dev API client: ChatGPT, Google AI Overview, Gemini, Bing AI Mode, AI Mode.
Copilot (/monitor/copilot) quedó discontinuado; el sustituto es Bing AI Mode.
Perplexity y Claude van por DataForSEO live (query_perplexity_llm_for_scan / query_claude_llm_for_scan).
PERPLEXITY_ENGINE=cloro devuelve Perplexity al monitor de Cloro.

Transporte por defecto: async (batch + polling) si hay CLORO_API_KEY; sync legacy con CLORO_USE_ASYNC=0.

Google AI Overview: Cloro unificó el producto en POST /v1/monitor/google con
`include.aioverview` (el endpoint dedicado /monitor/aioverview ya no es el
documentado y en el panel de actividad suele aparecer como peticiones "Google",
no como un modelo separado).

ChatGPT: `include.shopping` + `include.searchQueries` + `include.ads` en
monitor/chatgpt (+2 créditos compartidos entre shopping/searchQueries/ads/rawResponse).
Map entra en `result.map` cuando la respuesta lo trae; ads en `result.ads`.
Un `prompt` string devuelve un objeto. En ChatGPT, las marcas Inicial, Profesional,
Admin y Equipo interno mandan un array de dos turnos (el prompt y un follow-up)
con `legacy: true` en la raíz: sin eso ChatGPT responde en mobile-web y el
follow-up nunca trae anuncios. El texto, las fuentes y el mapa se leen del primer
turno; los anuncios, del follow-up. El segundo turno suma +1 crédito. El resto de
los planes y el resto de los modelos siguen con un solo prompt.
Perplexity: shopping_cards, hotels y places vienen en el mismo JSON de monitor/perplexity.
"""
import logging
import os
import re
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Any, Callable, Dict, List, Optional, Tuple, TYPE_CHECKING
import httpx

from app.dashboard.cloro_query_fanout import merge_search_queries_into_extracts
from app.dashboard.cloro_trace import cloro_header_request_id
from app.dashboard.scan_api_costs import (
    accumulator_thread_scope,
    current_accumulator,
    record_cloro_monitor_response,
)

if TYPE_CHECKING:
    from app.dashboard.scan_api_costs import ScanCostAccumulator

logger = logging.getLogger(__name__)


class CloroPoolTimeout(RuntimeError):
    """Se superó el tiempo máximo de ejecución del pool de consultas a Cloro."""


def _executor_shutdown_no_wait(executor: ThreadPoolExecutor) -> None:
    kw = {"wait": False}
    if sys.version_info >= (3, 9):
        kw["cancel_futures"] = True
    try:
        executor.shutdown(**kw)
    except Exception:
        logger.exception("shutdown del ThreadPoolExecutor tras timeout")

CLORO_BASE = "https://api.cloro.dev/v1"


def cloro_monitor_endpoint(provider: str) -> str:
    """Path bajo /v1/monitor/ para un proveedor de scan."""
    p = (provider or "").strip().lower()
    if p == "aioverview":
        return "google"
    if p == "bingaimode":
        return "bing/aimode"
    return p or "chatgpt"
CLORO_API_KEY = os.getenv("CLORO_API_KEY")

# ~100s por request; menos concurrencia reduce 499 (cliente cierra antes de que cloro responda)
CLORO_TIMEOUT = 100.0
# Segundos de espera entre reintentos cuando hay 499 (dar tiempo a Cloro)
CLORO_RETRY_BACKOFF = 5.0
# Pequeño delay al iniciar cada tarea para no abrir todas las conexiones al mismo tiempo
CLORO_STAGGER_SEC = 0.4

# Sin keepalive entre peticiones: cada worker usa su propio Client corto; evita acumular conexiones en RAM.
_CLORO_HTTP_LIMITS = httpx.Limits(max_keepalive_connections=0, max_connections=4)

# Tope duro de hilos concurrentes hacia Cloro (no ampliable por env por encima de esto).
# Más allá de ~5 suele disparar 429 y respuestas vacías / inestables según plan y carga.
CLORO_MAX_CONCURRENT_CAP = 5

_AIMODE_SOURCES_SIDEBAR_PATTERNS = (
    re.compile(r"\n+\s*\d{1,3}\s+sitios(?:\s+web)?\b[\s\S]*$", re.IGNORECASE | re.UNICODE),
    re.compile(r"\n+\s*\d{1,3}\s+sites(?:\s+web)?\b[\s\S]*$", re.IGNORECASE | re.UNICODE),
    re.compile(r"([.!?…])\s*\d{1,3}\s+sitios(?:\s+web)?\b[\s\S]*$", re.IGNORECASE | re.UNICODE),
    re.compile(r"([.!?…])\s*\d{1,3}\s+sites(?:\s+web)?\b[\s\S]*$", re.IGNORECASE | re.UNICODE),
)


def strip_google_ai_mode_sources_sidebar(text: str, provider: str) -> str:
    """Quita el panel lateral de fuentes que Cloro a veces concatena al markdown de AI Mode."""
    if not text or provider not in ("aimode", "aioverview"):
        return text or ""
    s = text
    for pat in _AIMODE_SOURCES_SIDEBAR_PATTERNS:
        if not pat.search(s):
            continue
        s = pat.sub(lambda m: m.group(1) if m.lastindex else "", s).rstrip()
        break
    return s


def extract_text_from_cloro_result(res: dict) -> str:
    """
    Cloro monitor/* puede devolver el texto en result.text, result.aioverview.text,
    result.answer, listas de bloques, etc.
    """
    if not isinstance(res, dict):
        return ""

    def _from_obj(obj: dict) -> str:
        if not isinstance(obj, dict):
            return ""
        # Preferir markdown si trae tablas (|); el `text` plano a veces pega celdas.
        text_plain = ""
        text_md = ""
        for key in ("text", "answer", "content", "snippet", "summary", "body"):
            v = obj.get(key)
            if isinstance(v, str) and v.strip():
                cand = v.strip()
                if len(cand) > len(text_plain):
                    text_plain = cand
        md = obj.get("markdown")
        if isinstance(md, str) and md.strip():
            text_md = md.strip()
        if text_md and ("|" in text_md) and (text_md.count("|") >= 2):
            return text_md
        # Si no hay tablas, quedarse con el más largo (markdown o text).
        if len(text_md) > len(text_plain):
            return text_md
        return text_plain

    t = _from_obj(res)
    if t:
        return t

    aio = res.get("aioverview")
    if isinstance(aio, dict):
        t = _from_obj(aio)
        if t:
            return t

    # monitor/google a veces anida bajo "google", "aiOverview", etc.
    for alt_key in ("google", "aiOverview", "ai_overview", "organic"):
        sub = res.get(alt_key)
        if isinstance(sub, dict):
            t = extract_text_from_cloro_result(sub)
            if t:
                return t

    inner = res.get("result")
    if isinstance(inner, dict):
        t = extract_text_from_cloro_result(inner)
        if t:
            return t

    for key in ("chatgpt", "gemini", "aioverview", "perplexity", "copilot", "aimode", "bingaimode"):
        sub = res.get(key)
        if isinstance(sub, dict):
            t = _from_obj(sub)
            if t:
                return t

    md = res.get("markdown")
    if isinstance(md, str) and md.strip():
        return md.strip()

    for key in ("output", "response", "assistant_message", "message"):
        v = res.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict):
            t = _from_obj(v)
            if t:
                return t

    for key in ("blocks", "sections", "items", "answers"):
        blocks = res.get(key)
        if isinstance(blocks, list):
            parts = []
            for b in blocks:
                if isinstance(b, dict):
                    p = _from_obj(b)
                    if p:
                        parts.append(p)
                elif isinstance(b, str) and b.strip():
                    parts.append(b.strip())
            if parts:
                return "\n\n".join(parts)

    return ""


def _utcnow_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def aioverview_block_shown(res: Optional[dict]) -> bool:
    """True si Google devolvió bloque AI Overview con texto y/o fuentes."""
    if not isinstance(res, dict):
        return False
    aio = res.get("aioverview")
    if not isinstance(aio, dict):
        return False
    for key in ("text", "markdown", "answer", "content", "summary"):
        v = aio.get(key)
        if isinstance(v, str) and v.strip():
            return True
    sources = aio.get("sources") or aio.get("links") or []
    if isinstance(sources, dict):
        sources = list(sources.values()) if sources else []
    return bool(sources)


def normalize_monitor_result(
    provider: str,
    prompt: str,
    res: dict,
    *,
    completed_at: Optional[str] = None,
    cloro_task_id: Optional[str] = None,
    cloro_request_id: Optional[str] = None,
) -> dict:
    """
    Normaliza result de monitor/* (sync o async) al dict usado por scans / admin testing.
    Adjunta completed_at (momento de terminalización en nuestro lado).
    """
    p = (provider or "").strip().lower()
    raw = res if isinstance(res, dict) else {}
    stamp = completed_at or _utcnow_iso()
    extracts = cloro_monitor_extracts(p, raw)

    if p == "aioverview":
        aio = raw.get("aioverview") if isinstance(raw.get("aioverview"), dict) else {}
        if not aioverview_block_shown(raw):
            # SERP ok sin overview: no reintentar; no es fallo de red.
            return {
                "provider": p,
                "prompt": prompt,
                "success": False,
                "text": "",
                "sources": [],
                "cloro_extracts": extracts,
                "error": "aio_not_shown",
                "aioverview_shown": False,
                "completed_at": stamp,
                "cloro_task_id": cloro_task_id,
                "cloro_request_id": cloro_request_id,
            }
        text = extract_text_from_cloro_result(aio) or extract_text_from_cloro_result(raw)
        text = strip_google_ai_mode_sources_sidebar(text, p)
        sources = aio.get("sources") or aio.get("links") or []
        if isinstance(sources, dict):
            sources = list(sources.values()) if sources else []
        elif not isinstance(sources, list):
            sources = []
        return {
            "provider": p,
            "prompt": prompt,
            "success": True,
            "text": text,
            "sources": sources,
            "cloro_extracts": extracts,
            "aioverview_shown": True,
            "completed_at": stamp,
            "cloro_task_id": cloro_task_id,
            "cloro_request_id": cloro_request_id,
            # Propagar posibles campos de modelo si Cloro los agrega
            **{
                k: raw[k]
                for k in ("model", "model_version", "modelVersion", "model_id", "modelId")
                if k in raw and raw.get(k)
            },
        }

    text = extract_text_from_cloro_result(raw)
    if p in ("aimode",):
        text = strip_google_ai_mode_sources_sidebar(text, p)
    sources = (
        raw.get("sources")
        or (raw.get("aioverview") or {}).get("sources")
        or (raw.get("aioverview") or {}).get("links")
        or []
    )
    if isinstance(sources, dict):
        sources = list(sources.values()) if sources else []
    elif not isinstance(sources, list):
        sources = []
    # Perplexity: Cloro/UI suele devolver hasta ~20 ítems en result.sources
    # (límite del motor/superficie, no truncamos nosotros). places/hotels/shopping
    # vienen aparte en cloro_extracts.
    if not (text or "").strip():
        return {
            "provider": p,
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": sources,
            "cloro_extracts": extracts,
            "error": "empty_result_text",
            "completed_at": stamp,
            "cloro_task_id": cloro_task_id,
            "cloro_request_id": cloro_request_id,
        }
    out = {
        "provider": p,
        "prompt": prompt,
        "success": True,
        "text": text,
        "sources": sources,
        "cloro_extracts": extracts,
        "completed_at": stamp,
        "cloro_task_id": cloro_task_id,
        "cloro_request_id": cloro_request_id,
    }
    for k in ("model", "model_version", "modelVersion", "model_id", "modelId"):
        if k in raw and raw.get(k):
            out[k] = raw[k]
    return out


# Países donde el follow-up va en inglés o portugués. El resto (LatAm y España) va en español.
_CHATGPT_AD_ENGLISH_COUNTRIES = frozenset({"AU", "CA", "GB", "IE", "IN", "NZ", "SG", "US"})
_CHATGPT_AD_PORTUGUESE_COUNTRIES = frozenset({"BR", "PT"})
CHATGPT_AD_FOLLOWUP_EN = "Which of these are on sale?"
CHATGPT_AD_FOLLOWUP_ES = "¿Cuál de estas opciones está en oferta?"
CHATGPT_AD_FOLLOWUP_PT = "Qual destas opções está em promoção?"


def _chatgpt_single_prompt_body(prompt: str, country: str) -> Dict[str, Any]:
    """Un turno. Los anuncios de la conversación se piden aparte, según el plan."""
    cc = str(country or "US").strip().upper()[:2] or "US"
    return {
        "prompt": prompt,
        "country": cc,
        "include": {
            "shopping": True,
            "searchQueries": True,
            "ads": True,
            "markdown": True,
        },
    }


def chatgpt_ad_followup_prompt(country: str) -> str:
    """Segundo turno. Los anuncios salen ahí, no en la primera respuesta."""
    cc = str(country or "").strip().upper()[:2]
    if cc in _CHATGPT_AD_ENGLISH_COUNTRIES:
        return CHATGPT_AD_FOLLOWUP_EN
    if cc in _CHATGPT_AD_PORTUGUESE_COUNTRIES:
        return CHATGPT_AD_FOLLOWUP_PT
    return CHATGPT_AD_FOLLOWUP_ES


def chatgpt_scan_payload(prompt: str, country: str) -> Dict[str, Any]:
    """
    Conversación de ChatGPT para marcas que ven anuncios en el análisis.

    `legacy` va en la raíz para que el follow-up corra en la web de escritorio.
    El país no se filtra: si el plan corresponde, se pide en cualquiera.
    """
    cc = str(country or "US").strip().upper()[:2] or "US"
    return {
        "prompt": [prompt, chatgpt_ad_followup_prompt(cc)],
        "country": cc,
        "legacy": True,
        "include": {
            "shopping": True,
            "searchQueries": True,
            "ads": True,
            "markdown": True,
        },
    }


def collapse_chatgpt_monitor_result(res: Any) -> dict:
    """
    Normaliza `result` de monitor/chatgpt a un solo objeto.

    Un prompt string sigue siendo un dict. Un array devuelve un turno por
    respuesta: el texto, las fuentes y el mapa son los del primer turno (el
    prompt del usuario). Los anuncios se leen solo de los follow-ups.
    """
    if isinstance(res, dict):
        inner = res.get("result")
        if (
            isinstance(inner, list)
            and inner
            and all(isinstance(turn, dict) for turn in inner)
            and any(key in turn for turn in inner for key in ("text", "markdown", "ads"))
        ):
            return collapse_chatgpt_monitor_result(inner)
        return res
    if not isinstance(res, list):
        return {}
    turns = [turn for turn in res if isinstance(turn, dict)]
    if not turns:
        return {}
    if len(turns) == 1:
        return dict(turns[0])

    out = dict(turns[0])
    followups = turns[1:]
    merged: List[dict] = []
    seen = set()
    for turn in followups:
        ads = turn.get("ads")
        if not isinstance(ads, list):
            continue
        for ad in ads:
            if not isinstance(ad, dict):
                continue
            brand = ad.get("brand") if isinstance(ad.get("brand"), dict) else {}
            cards = ad.get("cards") if isinstance(ad.get("cards"), list) else []
            first_card = cards[0] if cards and isinstance(cards[0], dict) else {}
            key = (
                str(brand.get("url") or ""),
                str(ad.get("adsResponseIndex")),
                str(first_card.get("url") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(ad)
    if merged:
        out["ads"] = merged
    else:
        out.pop("ads", None)

    if not extract_text_from_cloro_result(out):
        for turn in followups:
            text = extract_text_from_cloro_result(turn)
            if text:
                out["text"] = text
                break
    return out


def cloro_monitor_extracts(provider: str, res: dict) -> Optional[Dict[str, Any]]:
    """
    Campos estructurados adicionales del JSON `result` de monitor/* (misma petición que el texto).
    Ver docs: ChatGPT map / inline-products; Google AI Overview videos & ads; Perplexity travel & shopping.
    """
    if not isinstance(res, dict):
        return None
    out: Dict[str, Any] = {}
    if provider == "chatgpt":
        m = res.get("map")
        if isinstance(m, list) and m:
            out["map"] = m
        ip = res.get("inlineProducts")
        if isinstance(ip, list) and ip:
            out["inline_products"] = ip
        sc = res.get("shoppingCards")
        if isinstance(sc, list) and sc:
            out["shopping_cards"] = sc
        # include.ads: true → result.ads (brand, cards, visibility, adsResponseIndex, rendered)
        # https://docs.cloro.dev/api-reference/endpoint/chatgpt/ads
        ads = res.get("ads")
        if isinstance(ads, list) and ads:
            out["ads"] = ads
    elif provider == "aioverview":
        aio = res.get("aioverview")
        if isinstance(aio, dict):
            for api_key, out_key in (
                ("videos", "aioverview_videos"),
                ("ads", "aioverview_ads"),
                ("map", "aioverview_map"),
            ):
                v = aio.get(api_key)
                if isinstance(v, list) and v:
                    out[out_key] = v
                elif isinstance(v, dict) and v:
                    out[out_key] = v
    elif provider == "perplexity":
        for api_key, out_key in (
            ("shopping_cards", "shopping_cards"),
            ("hotels", "hotels"),
            ("places", "places"),
        ):
            v = res.get(api_key)
            if isinstance(v, list) and v:
                out[out_key] = v
    elif provider == "copilot":
        for api_key, out_key in (
            ("shoppingCards", "shopping_cards"),
            ("map", "map"),
        ):
            v = res.get(api_key)
            if isinstance(v, list) and v:
                out[out_key] = v
    elif provider == "aimode":
        for api_key, out_key in (
            ("places", "places"),
            ("shopping_cards", "shopping_cards"),
            ("shoppingCards", "shopping_cards"),
            ("ads", "ads"),
            ("inlineProducts", "inline_products"),
            ("videos", "videos"),
            ("map", "map"),
        ):
            v = res.get(api_key)
            if isinstance(v, list) and v:
                out[out_key] = v
            elif isinstance(v, dict) and v:
                out[out_key] = v
    merged = merge_search_queries_into_extracts(provider, res, out)
    return merged or None


def _max_concurrent() -> int:
    try:
        raw = int(os.getenv("CLORO_MAX_CONCURRENT", str(CLORO_MAX_CONCURRENT_CAP)))
    except (TypeError, ValueError):
        raw = CLORO_MAX_CONCURRENT_CAP
    return max(1, min(CLORO_MAX_CONCURRENT_CAP, raw))


def _headers():
    return {
        "Authorization": f"Bearer {CLORO_API_KEY}",
        "Content-Type": "application/json",
    }


def query_chatgpt(prompt: str, country: str) -> dict:
    """Single request to ChatGPT. Returns { success, result: { text, sources, map, inlineProducts, ... } } or error."""
    with httpx.Client(timeout=60.0, limits=_CLORO_HTTP_LIMITS) as client:
        r = client.post(
            f"{CLORO_BASE}/monitor/chatgpt",
            headers=_headers(),
            json=_chatgpt_single_prompt_body(prompt, country),
        )
        r.raise_for_status()
        return r.json()


def query_aioverview(prompt: str, country: str) -> dict:
    """Google AI Overview vía /monitor/google + include.aioverview (API actual de Cloro)."""
    with httpx.Client(timeout=60.0, limits=_CLORO_HTTP_LIMITS) as client:
        r = client.post(
            f"{CLORO_BASE}/monitor/google",
            headers=_headers(),
            json={
                "query": prompt,
                "country": country.upper(),
                "include": {"aioverview": {"markdown": True}},
            },
        )
        r.raise_for_status()
        return r.json()


def query_gemini(prompt: str, country: str) -> dict:
    """Single request to Gemini. Returns { success, result: { text, sources } } or error."""
    with httpx.Client(timeout=60.0, limits=_CLORO_HTTP_LIMITS) as client:
        r = client.post(
            f"{CLORO_BASE}/monitor/gemini",
            headers=_headers(),
            json={"prompt": prompt, "country": country.upper()},
        )
        r.raise_for_status()
        return r.json()


def _cloro_post(client: httpx.Client, provider: str, prompt: str, country: str) -> httpx.Response:
    cc = country.upper()
    if provider == "aioverview":
        return client.post(
            f"{CLORO_BASE}/monitor/google",
            headers=_headers(),
            json={
                "query": prompt,
                "country": cc,
                "include": {"aioverview": {"markdown": True}},
            },
        )
    if provider == "perplexity":
        return client.post(
            f"{CLORO_BASE}/monitor/perplexity",
            headers=_headers(),
            json={
                "prompt": prompt,
                "country": cc,
                "include": {"markdown": True, "sources": True},
            },
        )
    if provider == "copilot":
        return client.post(
            f"{CLORO_BASE}/monitor/copilot",
            headers=_headers(),
            json={
                "prompt": prompt,
                "country": cc,
                "include": {"markdown": True},
            },
        )
    if provider == "aimode":
        return client.post(
            f"{CLORO_BASE}/monitor/aimode",
            headers=_headers(),
            json={
                "prompt": prompt,
                "country": cc,
                "include": {"markdown": True},
            },
        )
    if provider == "bingaimode":
        return client.post(
            f"{CLORO_BASE}/monitor/{cloro_monitor_endpoint(provider)}",
            headers=_headers(),
            json={
                "prompt": prompt,
                "country": cc,
                "include": {"markdown": True},
            },
        )
    endpoints = {"chatgpt": "chatgpt", "gemini": "gemini"}
    endpoint = endpoints.get(provider, "chatgpt")
    body: Dict[str, Any] = (
        _chatgpt_single_prompt_body(prompt, cc) if endpoint == "chatgpt" else {"prompt": prompt, "country": cc}
    )
    return client.post(
        f"{CLORO_BASE}/monitor/{endpoint}",
        headers=_headers(),
        json=body,
    )


def _query_one(
    prompt: str,
    country: str,
    provider: str,
    timeout: float = None,
    payload: Optional[Dict[str, Any]] = None,
) -> dict:
    """Run a single Cloro query. Retry on 499."""
    if timeout is None:
        timeout = CLORO_TIMEOUT
    last_error = None
    try:
        max_attempts = max(3, int(os.getenv("CLORO_MAX_ATTEMPTS", "5")))
    except (TypeError, ValueError):
        max_attempts = 5
    for attempt in range(max_attempts):
        try:
            with httpx.Client(timeout=timeout, limits=_CLORO_HTTP_LIMITS) as client:
                if isinstance(payload, dict):
                    endpoint = cloro_monitor_endpoint(provider)
                    r = client.post(
                        f"{CLORO_BASE}/monitor/{endpoint}",
                        headers=_headers(),
                        json=payload,
                    )
                else:
                    r = _cloro_post(client, provider, prompt, country)
            if r.status_code == 499 and attempt < max_attempts - 1:
                last_error = "499 Client Closed Request"
                time.sleep(CLORO_RETRY_BACKOFF * (attempt + 1))
                continue
            r.raise_for_status()
            req_id = cloro_header_request_id(r.headers)
            data = r.json()
            if data.get("success") and "result" in data:
                record_cloro_monitor_response(data, response_headers=r.headers)
                res = collapse_chatgpt_monitor_result(data["result"])
                stamp = _utcnow_iso()
                normalized = normalize_monitor_result(
                    provider,
                    prompt,
                    res,
                    completed_at=stamp,
                    cloro_request_id=req_id,
                )
                # AIO ausente en SERP válida: no reintentar (es respuesta legítima).
                if normalized.get("error") == "aio_not_shown":
                    return normalized
                if normalized.get("success"):
                    return normalized
                last_error = normalized.get("error") or "empty_result_text"
                keys = list(res.keys())[:24]
                logger.warning(
                    "Cloro %s success pero texto vacío (intento %s/%s); keys=%s prompt=%.100s",
                    provider,
                    attempt + 1,
                    max_attempts,
                    keys,
                    prompt,
                )
                if attempt < max_attempts - 1:
                    time.sleep(CLORO_RETRY_BACKOFF * (attempt + 1))
                    continue
                return normalized
            return {
                "provider": provider,
                "prompt": prompt,
                "success": False,
                "text": "",
                "sources": [],
                "error": "No result",
                "completed_at": _utcnow_iso(),
            }
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 499 and attempt < max_attempts - 1:
                last_error = str(e)
                time.sleep(CLORO_RETRY_BACKOFF * (attempt + 1))
                continue
            return {
                "provider": provider,
                "prompt": prompt,
                "success": False,
                "text": "",
                "sources": [],
                "error": str(e),
                "completed_at": _utcnow_iso(),
            }
        except Exception as e:
            last_error = str(e)
            if attempt < max_attempts - 1:
                time.sleep(CLORO_RETRY_BACKOFF * (attempt + 1))
                continue
            return {
                "provider": provider,
                "prompt": prompt,
                "success": False,
                "text": "",
                "sources": [],
                "error": str(e),
                "completed_at": _utcnow_iso(),
            }
    return {
        "provider": provider,
        "prompt": prompt,
        "success": False,
        "text": "",
        "sources": [],
        "error": last_error or "Unknown",
        "completed_at": _utcnow_iso(),
    }


def _query_llm(prompt: str, country: str, provider: str, timeout: float = None) -> dict:
    """Enruta a Cloro o DataForSEO según provider."""
    p = (provider or "").strip().lower()
    if p == "claude":
        from app.dashboard.dataforseo_client import query_claude_llm_for_scan

        return query_claude_llm_for_scan(prompt, country)
    if p == "perplexity":
        from app.dashboard.llm_scan_config import perplexity_via_dataforseo

        if perplexity_via_dataforseo():
            from app.dashboard.dataforseo_client import query_perplexity_llm_for_scan

            return query_perplexity_llm_for_scan(prompt, country)
    return _query_one(prompt, country, p, timeout=timeout)


def _run_sync_tasks(
    country: str,
    tasks: List[Tuple[str, str, str, int]],
    max_workers: Optional[int] = None,
    deadline_monotonic: Optional[float] = None,
    on_item_complete: Optional[Callable[[str, str, str, int, dict], None]] = None,
    payload_builder: Optional[Callable[[str, str, str], Dict[str, Any]]] = None,
) -> List[Tuple[str, str, str, int, dict]]:
    if not tasks:
        return []
    if max_workers is None:
        max_workers = _max_concurrent()
    worker_args = [
        (country, pid, ptext, prov, ri, idx)
        for idx, (pid, ptext, prov, ri) in enumerate(tasks)
    ]
    results: List[Tuple[str, str, str, int, dict]] = []
    executor = ThreadPoolExecutor(max_workers=max_workers)
    halted_early = False
    acc = current_accumulator()
    try:
        pending = {
            executor.submit(_run_one_task, a, acc, payload_builder) for a in worker_args
        }
        while pending:
            if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
                halted_early = True
                _executor_shutdown_no_wait(executor)
                raise CloroPoolTimeout(
                    "Tiempo máximo de análisis superado. Reducí la cantidad de prompts o probá más tarde."
                )
            timeout_wait = 5.0
            if deadline_monotonic is not None:
                remain = deadline_monotonic - time.monotonic()
                if remain <= 0:
                    halted_early = True
                    _executor_shutdown_no_wait(executor)
                    raise CloroPoolTimeout(
                        "Tiempo máximo de análisis superado. Reducí la cantidad de prompts o probá más tarde."
                    )
                timeout_wait = min(5.0, max(0.1, remain))
            done, pending = wait(pending, timeout=timeout_wait, return_when=FIRST_COMPLETED)
            for fut in done:
                item = fut.result()
                results.append(item)
                if on_item_complete is not None:
                    try:
                        on_item_complete(*item)
                    except Exception:
                        logger.exception("on_item_complete falló provider=%s", item[2] if len(item) > 2 else None)
        return results
    finally:
        if not halted_early:
            try:
                executor.shutdown(wait=True)
            except Exception:
                logger.exception("shutdown ThreadPoolExecutor (ruta normal)")


def _run_one_task(
    args: Tuple[str, str, str, str, int, int],
    acc: Optional["ScanCostAccumulator"],
    payload_builder: Optional[Callable[[str, str, str], Dict[str, Any]]] = None,
) -> Tuple[str, str, str, int, dict]:
    """Worker: (country, prompt_id, prompt_text, provider, run_index, stagger_index) -> (prompt_id, prompt_text, provider, run_index, result)."""
    with accumulator_thread_scope(acc):
        country, prompt_id, prompt_text, provider, run_index, stagger_index = args
        if stagger_index > 0 and CLORO_STAGGER_SEC > 0:
            time.sleep(stagger_index * CLORO_STAGGER_SEC)
        payload = payload_builder(provider, prompt_text, country) if payload_builder else None
        if isinstance(payload, dict):
            result = _query_one(prompt_text, country, provider, payload=payload)
        else:
            result = _query_llm(prompt_text, country, provider)
        return (prompt_id, prompt_text, provider, run_index, result)


def run_queries_concurrent(
    country: str,
    tasks: List[Tuple[str, str, str, int]],
    max_workers: Optional[int] = None,
    deadline_monotonic: Optional[float] = None,
    scan_id: Optional[str] = None,
    scan_source: Optional[str] = None,
    db: Optional[Any] = None,
    payload_builder: Optional[Any] = None,
    track_activity: bool = True,
    on_item_complete: Optional[Callable[[str, str, str, int, dict], None]] = None,
) -> List[Tuple[str, str, str, int, dict]]:
    """
    Run all tasks in parallel with at most `max_workers` (default 5, cap 5 via CLORO_MAX_CONCURRENT) concurrent jobs.
    Staggered start (CLORO_STAGGER_SEC between each task start) to avoid 499.
    Each task is (prompt_id, prompt_text, provider, run_index).
    Returns list of (prompt_id, prompt_text, provider, run_index, result_dict) in completion order.

    Si `deadline_monotonic` está definido (time.monotonic() límite), al superarlo se cancelan tareas
    pendientes y se lanza CloroPoolTimeout (evita análisis que no terminan nunca con muchos prompts).

    Con `CLORO_USE_ASYNC=1` y `scan_id`, usa batch async + polling (ver cloro_async.py).
    """
    from app.dashboard.cloro_async import cloro_use_async, run_queries_concurrent_async

    if cloro_use_async():
        if not scan_id:
            logger.warning("Cloro async requiere scan_id; usando sync legacy")
        else:
            from app.dashboard.llm_scan_config import is_dataforseo_llm_provider

            dfs_tasks = [t for t in tasks if is_dataforseo_llm_provider(t[2])]
            cloro_tasks = [t for t in tasks if not is_dataforseo_llm_provider(t[2])]
            results: List[Tuple[str, str, str, int, dict]] = []
            if dfs_tasks:
                results.extend(
                    _run_sync_tasks(
                        country,
                        dfs_tasks,
                        max_workers=max_workers,
                        deadline_monotonic=deadline_monotonic,
                        on_item_complete=on_item_complete,
                    )
                )
            if cloro_tasks:
                results.extend(
                    run_queries_concurrent_async(
                        country,
                        cloro_tasks,
                        scan_id=scan_id,
                        scan_source=scan_source,
                        deadline_monotonic=deadline_monotonic,
                        db=db,
                        payload_builder=payload_builder,
                        track_activity=track_activity,
                        on_item_complete=on_item_complete,
                    )
                )
            return results

    if max_workers is None:
        max_workers = _max_concurrent()
    return _run_sync_tasks(
        country,
        tasks,
        max_workers=max_workers,
        deadline_monotonic=deadline_monotonic,
        on_item_complete=on_item_complete,
        payload_builder=payload_builder,
    )


def run_queries(prompt: str, country: str, runs_per_model: int = 2) -> List[dict]:
    """
    Run `runs_per_model` queries per provider: ChatGPT, Google AI Overview, Gemini.
    Kept for backward compatibility; prefer run_queries_concurrent from run_scan.
    """
    results = []
    for _ in range(runs_per_model):
        results.append(_query_one(prompt, country, "chatgpt"))
    for _ in range(runs_per_model):
        results.append(_query_one(prompt, country, "aioverview"))
    for _ in range(runs_per_model):
        results.append(_query_one(prompt, country, "gemini"))
    return results
