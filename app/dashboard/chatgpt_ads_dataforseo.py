"""ChatGPT ads via DataForSEO LLM Scraper → mismo shape que result.ads de Cloro.

Docs: https://docs.dataforseo.com/v3/ai_optimization-chat_gpt-llm_scraper-live-advanced/
`is_rendered` (ago 2026): https://dataforseo.com/update/chatgpt-ads-rendered-status-now-available
"""
from __future__ import annotations

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import httpx

from app.dashboard.dataforseo_client import DFS_BASE, _credentials, record_dataforseo_request

logger = logging.getLogger(__name__)

LIVE_PATH = "ai_optimization/chat_gpt/llm_scraper/live/advanced"
LIVE_USD_PER_TASK = 0.004
DEFAULT_TIMEOUT_SEC = 150.0
DEFAULT_MAX_WORKERS = 5

# location_code del ChatGPT LLM Scraper (no el mapa de LLM Mentions: MX ahí apunta a US).
# Confirmados el 2026-10-21 contra ai_optimization/chat_gpt/llm_scraper/locations.
# PR tiene anuncios en ChatGPT, pero ese endpoint no publica location: la captura va por Cloro.
_CHAT_GPT_SCRAPER_LOC: Dict[str, Tuple[int, str]] = {
    "AR": (2032, "es"),
    "BO": (2068, "es"),
    "CL": (2152, "es"),
    "CO": (2170, "es"),
    "CR": (2188, "es"),
    "DO": (2214, "es"),
    "EC": (2218, "es"),
    "ES": (2724, "es"),
    "GB": (2826, "en"),
    "GT": (2320, "es"),
    "MX": (2484, "es"),
    "PA": (2591, "es"),
    "PE": (2604, "es"),
    "PY": (2600, "es"),
    "SV": (2222, "es"),
    "US": (2840, "en"),
    "UY": (2858, "es"),
}


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_chatgpt_scraper_location(country_iso: str) -> Tuple[int, str]:
    cc = str(country_iso or "").strip().upper()[:2]
    if cc not in _CHAT_GPT_SCRAPER_LOC:
        raise ValueError(f"DataForSEO ChatGPT scraper no tiene location para {cc or '??'}")
    return _CHAT_GPT_SCRAPER_LOC[cc]


def language_code_for_prompt(country_iso: str, idioma: Optional[str] = None) -> str:
    raw = str(idioma or "").strip().replace("_", "-")
    if raw:
        return raw.split("-", 1)[0].lower()[:8] or "en"
    _loc, lang = resolve_chatgpt_scraper_location(country_iso)
    return lang


def ads_from_dfs_items(items: Any) -> List[Dict[str, Any]]:
    """Convierte items `chat_gpt_ad` al schema Cloro `result.ads` (brand + cards + rendered)."""
    if not isinstance(items, list):
        return []
    ads: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "").strip().lower() != "chat_gpt_ad":
            continue
        advertiser = item.get("advertiser") if isinstance(item.get("advertiser"), dict) else {}
        dest = str(item.get("url") or advertiser.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not dest or not title:
            logger.warning("Ad DataForSEO omitido: title=%r url=%r", title, dest)
            continue
        brand_url = str(advertiser.get("url") or dest).strip()
        brand_name = str(advertiser.get("name") or item.get("domain") or "").strip()
        rank = item.get("rank_absolute")
        try:
            ads_index = int(rank) if rank is not None else len(ads)
        except (TypeError, ValueError):
            ads_index = len(ads)
        rendered = item.get("is_rendered")
        ads.append(
            {
                "brand": {
                    "name": brand_name or brand_url,
                    "url": brand_url,
                    "favicon": str(advertiser.get("favicon_url") or "").strip() or None,
                },
                "cards": [
                    {
                        "title": title,
                        "body": str(item.get("snippet") or "").strip() or None,
                        "url": dest,
                        "image": str(item.get("image_url") or "").strip() or None,
                    }
                ],
                "visibility": "allowed",
                "adsResponseIndex": ads_index,
                "rendered": rendered if isinstance(rendered, bool) else None,
                "source": "dataforseo",
            }
        )
    return ads


def _iter_result_items(payload: Any) -> List[Any]:
    tasks = payload.get("tasks") if isinstance(payload, dict) else None
    if not isinstance(tasks, list) or not tasks:
        return []
    task = tasks[0] if isinstance(tasks[0], dict) else {}
    results = task.get("result") if isinstance(task.get("result"), list) else []
    items: List[Any] = []
    for block in results:
        if not isinstance(block, dict):
            continue
        raw_items = block.get("items")
        if isinstance(raw_items, list):
            items.extend(raw_items)
    return items


def _task_meta(payload: Any) -> Tuple[Optional[str], float, Optional[str]]:
    tasks = payload.get("tasks") if isinstance(payload, dict) else None
    if not isinstance(tasks, list) or not tasks or not isinstance(tasks[0], dict):
        return None, 0.0, None
    task = tasks[0]
    task_id = str(task.get("id") or payload.get("id") or "").strip() or None
    cost = task.get("cost")
    try:
        usd = float(cost) if cost is not None else float(payload.get("cost") or 0)
    except (TypeError, ValueError):
        usd = 0.0
    status = str(task.get("status_message") or "").strip() or None
    code = task.get("status_code")
    if code not in (20000, None):
        return task_id, usd, status or f"DataForSEO status {code}"
    return task_id, usd, None


def scrape_chatgpt_ads(
    prompt: str,
    country: str,
    *,
    idioma: Optional[str] = None,
    timeout: Optional[float] = None,
) -> Dict[str, Any]:
    """Una consulta live al ChatGPT LLM Scraper. Shape compatible con el ingest Cloro."""
    stamp = _utcnow_iso()
    cred = _credentials()
    if not cred:
        return {
            "success": False,
            "error": "DATAFORSEO_LOGIN/PASSWORD no configuradas",
            "cloro_extracts": {},
            "completed_at": stamp,
        }
    try:
        location_code, default_lang = resolve_chatgpt_scraper_location(country)
    except ValueError as exc:
        return {
            "success": False,
            "error": str(exc),
            "cloro_extracts": {},
            "completed_at": stamp,
        }
    language = language_code_for_prompt(country, idioma) or default_lang
    wait = float(timeout if timeout is not None else os.getenv("DATAFORSEO_CHATGPT_ADS_TIMEOUT", DEFAULT_TIMEOUT_SEC))
    login, password = cred
    body = [
        {
            "keyword": prompt,
            "location_code": location_code,
            "language_code": language,
        }
    ]
    url = f"{DFS_BASE}/{LIVE_PATH}"
    try:
        with httpx.Client(timeout=max(30.0, wait)) as client:
            response = client.post(
                url,
                auth=(login, password),
                headers={"Content-Type": "application/json"},
                json=body,
            )
    except Exception as exc:
        return {
            "success": False,
            "error": f"{type(exc).__name__}: {exc}",
            "cloro_extracts": {},
            "completed_at": _utcnow_iso(),
        }
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code >= 400:
        logger.warning("DataForSEO ChatGPT scraper HTTP %s: %s", response.status_code, response.text[:400])
        return {
            "success": False,
            "error": f"HTTP {response.status_code}",
            "cloro_extracts": {},
            "completed_at": _utcnow_iso(),
            "http_status": response.status_code,
        }
    record_dataforseo_request(LIVE_PATH, payload)
    task_id, usd, task_error = _task_meta(payload)
    if payload.get("status_code") not in (20000, None) and not task_id:
        return {
            "success": False,
            "error": str(payload.get("status_message") or "DataForSEO error"),
            "cloro_extracts": {},
            "completed_at": _utcnow_iso(),
            "dfs_cost_usd": usd,
        }
    if task_error:
        return {
            "success": False,
            "error": task_error,
            "cloro_extracts": {},
            "completed_at": _utcnow_iso(),
            "cloro_task_id": task_id,
            "dfs_cost_usd": usd,
        }
    ads = ads_from_dfs_items(_iter_result_items(payload))
    extracts: Dict[str, Any] = {"ads": ads} if ads else {}
    return {
        "success": True,
        "text": "",
        "sources": [],
        "cloro_extracts": extracts,
        "completed_at": _utcnow_iso(),
        "cloro_task_id": task_id,
        "dfs_cost_usd": usd or LIVE_USD_PER_TASK,
    }


def _max_workers() -> int:
    try:
        raw = int(os.getenv("ADMIN_AD_LIBRARY_DFS_CONCURRENT", str(DEFAULT_MAX_WORKERS)))
    except (TypeError, ValueError):
        raw = DEFAULT_MAX_WORKERS
    return max(1, min(8, raw))


def run_chatgpt_scraper_tasks(
    country: str,
    tasks: Sequence[Tuple[str, str, str, int]],
    *,
    idioma: Optional[str] = None,
    deadline_monotonic: Optional[float] = None,
    on_item_complete: Optional[Callable[[str, str, str, int, dict], None]] = None,
) -> List[Tuple[str, str, str, int, Dict[str, Any]]]:
    """tasks: (prompt_id, prompt_text, provider, run_index)."""
    rows = list(tasks or [])
    if not rows:
        return []
    workers = min(_max_workers(), len(rows))
    by_key: Dict[Tuple[str, int], Tuple[str, str, str, int, Dict[str, Any]]] = {}

    def run_one(task: Tuple[str, str, str, int]) -> Tuple[str, str, str, int, Dict[str, Any]]:
        prompt_id, prompt_text, provider, run_index = task
        if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
            result = {
                "success": False,
                "error": "deadline",
                "cloro_extracts": {},
                "completed_at": _utcnow_iso(),
            }
        else:
            result = scrape_chatgpt_ads(prompt_text, country, idioma=idioma)
        packed = (prompt_id, prompt_text, provider, run_index, result)
        if on_item_complete is not None:
            try:
                on_item_complete(prompt_id, prompt_text, provider, run_index, result)
            except Exception:
                logger.exception("on_item_complete falló para %s", prompt_id)
        return packed

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_one, task) for task in rows]
        for future in as_completed(futures):
            packed = future.result()
            by_key[(packed[0], packed[3])] = packed
    return [
        by_key.get(
            (prompt_id, run_index),
            (
                prompt_id,
                prompt_text,
                provider,
                run_index,
                {
                    "success": False,
                    "error": "missing_result",
                    "cloro_extracts": {},
                    "completed_at": _utcnow_iso(),
                },
            ),
        )
        for prompt_id, prompt_text, provider, run_index in rows
    ]
