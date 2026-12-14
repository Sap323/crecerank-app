"""
Cloro.dev async API: submit batch, poll task status, normalize to monitor-shaped results.

Docs: https://docs.cloro.dev/guides/making-requests#asynchronous-requests
"""
from __future__ import annotations

import logging
import os
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple, TYPE_CHECKING

PayloadBuilder = Callable[[str, str, str], Dict[str, Any]]

import httpx

from app.dashboard.cloro_api import (
    CLORO_BASE,
    CloroPoolTimeout,
    _headers,
    _utcnow_iso,
    chatgpt_scan_payload,
    collapse_chatgpt_monitor_result,
    normalize_monitor_result,
)
from app.dashboard.cloro_trace import cloro_header_request_id
from app.dashboard.scan_api_costs import record_cloro_monitor_response

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_BATCH_MAX = 500
_TERMINAL = frozenset({"COMPLETED", "FAILED"})
# Terminal local: no volver a pollar; cuenta como fallo en actividad.
_LOCAL_TERMINAL = frozenset({"SUBMIT_FAILED", "TASK_TIMEOUT"})


def cloro_async_task_timeout_seconds() -> float:
    """
    Tope por tarea en PROCESSING (minutos → segundos).
    Evita que un provider colgado (copilot/aimode) bloquee todo el scan.
    Default 12 min; env CLORO_ASYNC_TASK_TIMEOUT_MINUTES.
    """
    try:
        m = int(os.getenv("CLORO_ASYNC_TASK_TIMEOUT_MINUTES", "12"))
    except (TypeError, ValueError):
        m = 12
    return float(max(2, min(120, m)) * 60)


def maybe_mark_processing_timeout(
    meta: Dict[str, Any],
    *,
    now: float,
    timeout_sec: float,
) -> bool:
    """
    Si la tarea lleva demasiado en PROCESSING, la marca TASK_TIMEOUT y retorna True.
    Arranca el reloj en la primera observación de PROCESSING.
    """
    st = (meta.get("status") or "").upper()
    if st != "PROCESSING":
        return False
    since = meta.get("_processing_since")
    if since is None:
        meta["_processing_since"] = now
        return False
    try:
        elapsed = now - float(since)
    except (TypeError, ValueError):
        meta["_processing_since"] = now
        return False
    if elapsed < timeout_sec:
        return False
    meta["status"] = "TASK_TIMEOUT"
    meta["error"] = "processing_timeout"
    meta["_completed_at"] = _utcnow_iso()
    return True


def cloro_org_concurrency_max() -> int:
    """Tope de tareas async en paralelo en la org (límite del plan Cloro). Default 20."""
    try:
        return max(1, min(50, int(os.getenv("CLORO_ORG_CONCURRENCY_MAX", "20"))))
    except (TypeError, ValueError):
        return 20


def cloro_async_submit_max() -> int:
    """
    Máximo de tareas Cloro async en vuelo (submit + aún no terminal).
    Default 15: margen bajo el plan (20) por si hay otros usos del mismo API key.
    """
    try:
        raw = int(os.getenv("CLORO_ASYNC_SUBMIT_MAX", "15"))
    except (TypeError, ValueError):
        raw = 15
    return max(1, min(cloro_org_concurrency_max(), raw))


def cloro_async_submit_attempts() -> int:
    try:
        return max(1, min(8, int(os.getenv("CLORO_ASYNC_SUBMIT_ATTEMPTS", "3"))))
    except (TypeError, ValueError):
        return 3


def is_cloro_concurrency_or_rate_limit(
    *,
    http_status: Optional[int] = None,
    message: Optional[str] = None,
) -> bool:
    if http_status in (429, 503):
        return True
    s = (message or "").lower()
    needles = (
        "rate limit",
        "ratelimit",
        "too many",
        "concurren",
        "capacity",
        "throttl",
        "quota",
        "over limit",
        "429",
    )
    return any(n in s for n in needles)


def _cloro_http_limits(*, extra_connections: int = 4) -> httpx.Limits:
    """Sin keepalive; conexiones acordes a poll workers + batch/status."""
    workers = _poll_workers()
    return httpx.Limits(
        max_keepalive_connections=0,
        max_connections=max(8, workers + extra_connections),
    )


def cloro_use_async() -> bool:
    """
    Async por defecto si hay CLORO_API_KEY. Forzar sync: CLORO_USE_ASYNC=0.
    Forzar async sin key (tests): CLORO_USE_ASYNC=1.
    """
    raw = (os.getenv("CLORO_USE_ASYNC") or "").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return True
    return bool((os.getenv("CLORO_API_KEY") or "").strip())


def cloro_transport_mode_label() -> str:
    return "async" if cloro_use_async() else "sync"


def cloro_async_priority(scan_source: Optional[str] = None) -> int:
    key = "CLORO_ASYNC_PRIORITY_CRON" if (scan_source or "").strip() == "daily_cron" else "CLORO_ASYNC_PRIORITY_SCAN"
    default = 4 if key.endswith("CRON") else 7
    try:
        return max(1, min(10, int(os.getenv(key, str(default)))))
    except (TypeError, ValueError):
        return default


def provider_to_task_type(provider: str) -> str:
    p = (provider or "").strip().lower()
    mapping = {
        "chatgpt": "CHATGPT",
        "aioverview": "GOOGLE",
        "gemini": "GEMINI",
        "perplexity": "PERPLEXITY",
        "copilot": "COPILOT",
        "aimode": "AIMODE",
        "bingaimode": "BING_AIMODE",
    }
    if p not in mapping:
        raise ValueError(f"Proveedor Cloro no soportado en async: {provider}")
    return mapping[p]


def build_async_payload(
    provider: str,
    prompt: str,
    country: str,
    *,
    include_ad_followup: bool = False,
) -> Dict[str, Any]:
    """Payload async equivalente a monitor/* en cloro_api._query_one."""
    p = (provider or "").strip().lower()
    cc = (country or "US").upper()
    if p == "aioverview":
        return {
            "query": prompt,
            "country": cc,
            "include": {"aioverview": {"markdown": True}},
        }
    if p == "perplexity":
        return {
            "prompt": prompt,
            "country": cc,
            "include": {"markdown": True, "sources": True},
        }
    if p == "copilot":
        return {
            "prompt": prompt,
            "country": cc,
            "include": {"markdown": True},
        }
    if p in ("aimode", "bingaimode"):
        return {
            "prompt": prompt,
            "country": cc,
            "include": {"markdown": True},
        }
    if p == "chatgpt" and include_ad_followup:
        return chatgpt_scan_payload(prompt, cc)
    body: Dict[str, Any] = {"prompt": prompt, "country": cc}
    if p == "chatgpt":
        # +2 créditos compartidos (shopping | searchQueries | ads | rawResponse)
        body["include"] = {
            "shopping": True,
            "searchQueries": True,
            "ads": True,
            "markdown": True,
        }
    return body


def build_scan_async_payload(include_chatgpt_ads: bool) -> Callable[[str, str, str], Dict[str, Any]]:
    """ChatGPT de dos turnos solo si la marca puede ver anuncios. El resto, un prompt."""

    def _builder(provider: str, prompt: str, country: str) -> Dict[str, Any]:
        followup = bool(include_chatgpt_ads) and (provider or "").strip().lower() == "chatgpt"
        return build_async_payload(provider, prompt, country, include_ad_followup=followup)

    return _builder


def idempotency_key(scan_id: str, prompt_id: str, provider: str, run_index: int) -> str:
    return f"crecerank:{scan_id}:{prompt_id}:{provider}:{run_index}"


def _poll_workers() -> int:
    org_max = cloro_org_concurrency_max()
    default = org_max
    cap = max(org_max, 32)
    try:
        raw = int(os.getenv("CLORO_ASYNC_POLL_WORKERS", str(default)))
    except (TypeError, ValueError):
        raw = default
    return max(2, min(cap, raw))


def fetch_org_async_status() -> Dict[str, Any]:
    """GET /v1/async/status — cola org-wide."""
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        return {"ok": False, "error": "CLORO_API_KEY no configurada"}
    try:
        with httpx.Client(timeout=30.0, limits=_cloro_http_limits()) as client:
            r = client.get(f"{CLORO_BASE}/async/status", headers=_headers())
            r.raise_for_status()
            data = r.json()
        if not isinstance(data, dict):
            return {"ok": False, "error": "Respuesta inválida"}
        return {"ok": True, **data}
    except Exception as e:
        logger.warning("Cloro async status: %s", e)
        return {"ok": False, "error": str(e)}


def submit_async_batch(
    items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    POST /v1/async/task/batch — hasta 500 tareas.
    No lanza en HTTP error: devuelve ``ok=False`` con http_status/body para retry.
    """
    if not items:
        return {
            "ok": True,
            "success": True,
            "summary": {"total": 0, "succeeded": 0, "failed": 0},
            "results": [],
        }
    try:
        with httpx.Client(timeout=120.0, limits=_cloro_http_limits()) as client:
            r = client.post(f"{CLORO_BASE}/async/task/batch", headers=_headers(), json=items)
            body_text = (r.text or "")[:2000]
            if r.status_code >= 400:
                return {
                    "ok": False,
                    "success": False,
                    "http_status": r.status_code,
                    "error": f"HTTP {r.status_code}",
                    "error_body": body_text,
                    "summary": {"total": len(items), "succeeded": 0, "failed": len(items)},
                    "results": [],
                }
            data = r.json()
            if not isinstance(data, dict):
                return {
                    "ok": False,
                    "success": False,
                    "http_status": r.status_code,
                    "error": "invalid_batch_json",
                    "error_body": body_text,
                    "results": [],
                }
            data["ok"] = True
            data["http_status"] = r.status_code
            return data
    except Exception as e:
        return {
            "ok": False,
            "success": False,
            "http_status": None,
            "error": str(e),
            "error_body": "",
            "summary": {"total": len(items), "succeeded": 0, "failed": len(items)},
            "results": [],
        }


def submit_async_batch_with_retry(
    items: List[Dict[str, Any]],
    *,
    max_attempts: Optional[int] = None,
) -> Dict[str, Any]:
    """Reintenta batch ante 429/503/concurrency con backoff exponencial."""
    attempts = cloro_async_submit_attempts() if max_attempts is None else max(1, int(max_attempts))
    last: Dict[str, Any] = {}
    for attempt in range(attempts):
        last = submit_async_batch(items)
        if last.get("ok"):
            return last
        status = last.get("http_status")
        msg = f"{last.get('error') or ''} {last.get('error_body') or ''}"
        if attempt < attempts - 1 and is_cloro_concurrency_or_rate_limit(
            http_status=status if isinstance(status, int) else None,
            message=msg,
        ):
            delay = min(60.0, (2 ** attempt) * 2.0)
            logger.warning(
                "Cloro async batch rate/concurrency (attempt %s/%s) status=%s — sleep %.1fs",
                attempt + 1,
                attempts,
                status,
                delay,
            )
            time.sleep(delay)
            continue
        return last
    return last


def get_async_task(task_id: str) -> Tuple[Dict[str, Any], Optional[str]]:
    with httpx.Client(timeout=60.0, limits=_cloro_http_limits()) as client:
        r = client.get(f"{CLORO_BASE}/async/task/{task_id}", headers=_headers())
        r.raise_for_status()
        rid = cloro_header_request_id(r.headers)
        return r.json(), rid


def normalize_async_task_response(
    provider: str,
    prompt: str,
    body: Dict[str, Any],
    *,
    cloro_task_id: Optional[str] = None,
    cloro_request_id: Optional[str] = None,
    completed_at: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Convierte GET /async/task/{id} terminal al dict que devuelve _query_one (sync).
    """
    stamp = completed_at or _utcnow_iso()
    task = body.get("task") if isinstance(body.get("task"), dict) else {}
    status = (task.get("status") or "").strip().upper()
    if status == "FAILED":
        err = "async_task_failed"
        resp = body.get("response")
        if isinstance(resp, dict):
            err = str(resp.get("error") or resp.get("message") or err)
        return {
            "provider": provider,
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": [],
            "error": err,
            "error_detail": f"FAILED: {err}"[:2000],
            "cloro_task_id": cloro_task_id,
            "cloro_request_id": cloro_request_id,
            "completed_at": stamp,
        }
    if status != "COMPLETED":
        return {
            "provider": provider,
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": [],
            "error": f"async_not_terminal:{status or 'unknown'}",
            "cloro_task_id": cloro_task_id,
            "cloro_request_id": cloro_request_id,
            "completed_at": stamp,
        }

    res = collapse_chatgpt_monitor_result(body.get("response"))
    if not isinstance(res, dict) or not res:
        return {
            "provider": provider,
            "prompt": prompt,
            "success": False,
            "text": "",
            "sources": [],
            "error": "async_empty_response",
            "cloro_task_id": cloro_task_id,
            "cloro_request_id": cloro_request_id,
            "completed_at": stamp,
        }

    # Créditos async (misma forma que monitor en muchos casos)
    record_cloro_monitor_response(
        {"success": True, "result": res, "credits": body.get("credits")},
        response_headers=None,
    )

    out = normalize_monitor_result(
        provider,
        prompt,
        res,
        completed_at=stamp,
        cloro_task_id=cloro_task_id,
        cloro_request_id=cloro_request_id,
    )
    cred = body.get("credits")
    if isinstance(cred, dict):
        out["credits_charged"] = cred.get("creditsCharged")
        out["credits_to_charge"] = cred.get("creditsToCharge")
        out["credits"] = cred
    return out


def _build_batch_item(
    scan_id: str,
    prompt_id: str,
    prompt_text: str,
    provider: str,
    run_index: int,
    country: str,
    priority: int,
    *,
    payload_builder: Optional[PayloadBuilder] = None,
) -> Dict[str, Any]:
    builder = payload_builder or build_async_payload
    return {
        "taskType": provider_to_task_type(provider),
        "priority": priority,
        "idempotencyKey": idempotency_key(scan_id, prompt_id, provider, run_index),
        "payload": builder(provider, prompt_text, country),
    }


def _cloro_item_tuple_from_meta(m: Dict[str, Any]) -> Tuple[str, str, str, int, dict]:
    pid, ptext, prov, ri = m["prompt_id"], m["prompt_text"], m["provider"], m["run_index"]
    if m.get("status") in ("SUBMIT_FAILED", "TASK_TIMEOUT") or not m.get("task_id"):
        return (
            pid,
            ptext,
            prov,
            ri,
            {
                "provider": prov,
                "prompt": ptext,
                "success": False,
                "text": "",
                "sources": [],
                "error": m.get("error")
                or ("processing_timeout" if m.get("status") == "TASK_TIMEOUT" else "submit_failed"),
                "error_detail": m.get("error_detail") or m.get("error"),
                "http_status": m.get("http_status"),
                "completed_at": m.get("_completed_at") or _utcnow_iso(),
                "cloro_task_id": m.get("task_id"),
                "cloro_request_id": m.get("cloro_request_id"),
            },
        )
    body = m.get("_terminal_body")
    if not isinstance(body, dict):
        return (
            pid,
            ptext,
            prov,
            ri,
            {
                "provider": prov,
                "prompt": ptext,
                "success": False,
                "text": "",
                "sources": [],
                "error": "missing_terminal_body",
                "error_detail": "missing_terminal_body",
                "completed_at": m.get("_completed_at") or _utcnow_iso(),
            },
        )
    normalized = normalize_async_task_response(
        prov,
        ptext,
        body,
        cloro_task_id=m.get("task_id"),
        cloro_request_id=m.get("cloro_request_id"),
        completed_at=m.get("_completed_at"),
    )
    if not normalized.get("success"):
        if m.get("error_detail") and not normalized.get("error_detail"):
            normalized["error_detail"] = m.get("error_detail")
        if not normalized.get("error_detail"):
            normalized["error_detail"] = str(normalized.get("error") or "async_failed")
    return (pid, ptext, prov, ri, normalized)


def run_queries_concurrent_async(
    country: str,
    tasks: List[Tuple[str, str, str, int]],
    *,
    scan_id: str,
    scan_source: Optional[str] = None,
    deadline_monotonic: Optional[float] = None,
    db: Optional["Session"] = None,
    payload_builder: Optional[PayloadBuilder] = None,
    track_activity: bool = True,
    on_item_complete: Optional[Callable[[str, str, str, int, dict], None]] = None,
) -> List[Tuple[str, str, str, int, dict]]:
    """
    Encola tareas async en batch, hace polling paralelo y devuelve el mismo formato que run_queries_concurrent.
    """
    from app.dashboard.cloro_async_activity import (
        clear_scan_activity,
        init_scan_activity,
        persist_scan_activity,
        update_scan_activity_from_poll,
    )

    if not scan_id:
        raise ValueError("scan_id requerido para Cloro async")

    priority = cloro_async_priority(scan_source)
    meta_tasks: List[Dict[str, Any]] = []
    batch_items: List[Dict[str, Any]] = []
    for prompt_id, prompt_text, provider, run_index in tasks:
        batch_items.append(
            _build_batch_item(
                scan_id,
                prompt_id,
                prompt_text,
                provider,
                run_index,
                country,
                priority,
                payload_builder=payload_builder,
            )
        )
        meta_tasks.append(
            {
                "prompt_id": prompt_id,
                "prompt_text": prompt_text,
                "prompt_preview": (prompt_text or "")[:80],
                "provider": provider,
                "run_index": run_index,
                "idempotency_key": idempotency_key(scan_id, prompt_id, provider, run_index),
                "status": "PENDING_SUBMIT",
                "task_id": None,
                "error": None,
            }
        )

    if track_activity:
        init_scan_activity(scan_id, meta_tasks, priority=priority, scan_source=scan_source)
    logger.info(
        "Cloro async scan=%s tasks=%s priority=%s source=%s track_activity=%s submit_max=%s",
        scan_id,
        len(tasks),
        priority,
        scan_source or "manual",
        track_activity,
        cloro_async_submit_max(),
    )
    if track_activity and db is not None:
        persist_scan_activity(db, scan_id)

    submit_max = cloro_async_submit_max()
    # Índices aún no enviados con éxito (o pendientes de reintento por rate limit).
    to_submit: List[int] = list(range(len(batch_items)))
    submit_attempt: Dict[int, int] = {i: 0 for i in to_submit}
    max_item_attempts = cloro_async_submit_attempts()

    poll_interval = 2.0
    poll_workers = _poll_workers()
    task_timeout_sec = cloro_async_task_timeout_seconds()
    results_out: List[Tuple[str, str, str, int, dict]] = []
    emitted_complete: set = set()

    def _emit_if_terminal(m: Dict[str, Any]) -> None:
        if on_item_complete is None:
            return
        st = (m.get("status") or "").upper()
        if st not in _TERMINAL and st not in _LOCAL_TERMINAL:
            return
        key = (m.get("prompt_id"), m.get("provider"), m.get("run_index"))
        if key in emitted_complete:
            return
        emitted_complete.add(key)
        try:
            on_item_complete(*_cloro_item_tuple_from_meta(m))
        except Exception:
            logger.exception(
                "on_item_complete falló scan=%s provider=%s",
                scan_id,
                m.get("provider"),
            )

    def _in_flight_indices() -> List[int]:
        out: List[int] = []
        for i, m in enumerate(meta_tasks):
            if not m.get("task_id"):
                continue
            st = (m.get("status") or "").upper()
            if st in _TERMINAL or st in _LOCAL_TERMINAL:
                continue
            out.append(i)
        return out

    def _apply_batch_response(chunk_idx: List[int], batch_resp: Dict[str, Any]) -> List[int]:
        """Aplica respuesta de batch. Devuelve índices a re-encolar (rate limit)."""
        retry_idx: List[int] = []
        if not batch_resp.get("ok"):
            err = str(batch_resp.get("error") or "batch_submit_failed")
            body = str(batch_resp.get("error_body") or "")
            http_status = batch_resp.get("http_status")
            detail = f"HTTP {http_status}: {err}" if http_status else err
            if body:
                detail = f"{detail} | {body[:1500]}"
            rate = is_cloro_concurrency_or_rate_limit(
                http_status=http_status if isinstance(http_status, int) else None,
                message=detail,
            )
            for i in chunk_idx:
                submit_attempt[i] = int(submit_attempt.get(i) or 0) + 1
                if rate and submit_attempt[i] < max_item_attempts:
                    meta_tasks[i]["status"] = "PENDING_SUBMIT"
                    meta_tasks[i]["error"] = None
                    retry_idx.append(i)
                else:
                    meta_tasks[i]["status"] = "SUBMIT_FAILED"
                    meta_tasks[i]["error"] = err
                    meta_tasks[i]["error_detail"] = detail
                    meta_tasks[i]["http_status"] = http_status
                    meta_tasks[i]["_completed_at"] = _utcnow_iso()
                    _emit_if_terminal(meta_tasks[i])
            return retry_idx

        results = batch_resp.get("results") if isinstance(batch_resp.get("results"), list) else []
        for j, i in enumerate(chunk_idx):
            entry = results[j] if j < len(results) else {}
            if entry.get("success") and isinstance(entry.get("task"), dict):
                t = entry["task"]
                meta_tasks[i]["task_id"] = t.get("id")
                meta_tasks[i]["status"] = (t.get("status") or "QUEUED").upper()
                meta_tasks[i]["error"] = None
                meta_tasks[i]["error_detail"] = None
                cred = entry.get("credits")
                if isinstance(cred, dict):
                    meta_tasks[i]["credits_to_charge"] = cred.get("creditsToCharge")
                continue
            err_obj = entry.get("error") if isinstance(entry.get("error"), dict) else {}
            err_msg = str(
                err_obj.get("message") or err_obj.get("code") or entry.get("error") or "batch_item_failed"
            )
            http_status = entry.get("http_status") or err_obj.get("status") or batch_resp.get("http_status")
            detail = err_msg
            if err_obj:
                detail = f"{err_msg} | {err_obj}"[:2000]
            submit_attempt[i] = int(submit_attempt.get(i) or 0) + 1
            if is_cloro_concurrency_or_rate_limit(
                http_status=http_status if isinstance(http_status, int) else None,
                message=detail,
            ) and submit_attempt[i] < max_item_attempts:
                meta_tasks[i]["status"] = "PENDING_SUBMIT"
                meta_tasks[i]["task_id"] = None
                meta_tasks[i]["error"] = None
                retry_idx.append(i)
            else:
                meta_tasks[i]["status"] = "SUBMIT_FAILED"
                meta_tasks[i]["error"] = err_msg
                meta_tasks[i]["error_detail"] = detail
                meta_tasks[i]["http_status"] = http_status
                meta_tasks[i]["_completed_at"] = _utcnow_iso()
                _emit_if_terminal(meta_tasks[i])
        return retry_idx

    try:
        while to_submit or _in_flight_indices():
            if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
                raise CloroPoolTimeout(
                    "Tiempo máximo de análisis superado. Reducí la cantidad de prompts o probá más tarde."
                )

            # Rellenar hasta submit_max en vuelo (nunca un burst > límite org).
            while to_submit:
                in_flight = _in_flight_indices()
                slots = submit_max - len(in_flight)
                if slots <= 0:
                    break
                take = min(slots, len(to_submit), 15)
                chunk_idx = to_submit[:take]
                to_submit = to_submit[take:]
                chunk = [batch_items[i] for i in chunk_idx]
                batch_resp = submit_async_batch_with_retry(chunk)
                summary = batch_resp.get("summary") if isinstance(batch_resp.get("summary"), dict) else {}
                logger.info(
                    "Cloro async batch scan=%s inflight_before=%s submitted=%s ok=%s failed=%s http=%s",
                    scan_id,
                    len(in_flight),
                    len(chunk_idx),
                    summary.get("succeeded"),
                    summary.get("failed"),
                    batch_resp.get("http_status"),
                )
                retry_idx = _apply_batch_response(chunk_idx, batch_resp)
                if retry_idx:
                    # Reencolar al final; breve pausa para liberar capacidad en Cloro.
                    time.sleep(min(30.0, 2.0 * len(retry_idx)))
                    to_submit.extend(retry_idx)
                if track_activity and db is not None:
                    persist_scan_activity(db, scan_id)

            open_tasks = [
                meta_tasks[i]
                for i in _in_flight_indices()
            ]
            if not open_tasks:
                if to_submit:
                    # Todos los submits fallaron en este tick; evitar tight loop.
                    time.sleep(1.0)
                continue

            org = fetch_org_async_status()
            if track_activity:
                update_scan_activity_from_poll(scan_id, meta_tasks, org_queue=org if org.get("ok") else None)
                if db is not None:
                    persist_scan_activity(db, scan_id)

            still_open: List[Dict[str, Any]] = []
            with ThreadPoolExecutor(max_workers=poll_workers) as ex:
                fut_map = {ex.submit(get_async_task, m["task_id"]): m for m in open_tasks if m.get("task_id")}
                pending_futs = set(fut_map.keys())
                while pending_futs:
                    if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
                        raise CloroPoolTimeout(
                            "Tiempo máximo de análisis superado. Reducí la cantidad de prompts o probá más tarde."
                        )
                    timeout = 5.0
                    if deadline_monotonic is not None:
                        timeout = min(5.0, max(0.1, deadline_monotonic - time.monotonic()))
                    done, pending_futs = wait(pending_futs, timeout=timeout, return_when=FIRST_COMPLETED)
                    for fut in done:
                        meta = fut_map[fut]
                        try:
                            body, req_id = fut.result()
                        except Exception as e:
                            meta["status"] = "POLL_ERROR"
                            meta["error"] = str(e)
                            meta["error_detail"] = f"poll_error: {e}"
                            logger.warning(
                                "Cloro async poll error scan=%s task=%s: %s",
                                scan_id,
                                meta.get("task_id"),
                                e,
                            )
                            since = meta.get("_processing_since")
                            if since is not None and (time.monotonic() - float(since)) >= task_timeout_sec:
                                meta["status"] = "TASK_TIMEOUT"
                                meta["error"] = "processing_timeout"
                                meta["error_detail"] = "processing_timeout"
                                meta["_completed_at"] = _utcnow_iso()
                                _emit_if_terminal(meta)
                                logger.warning(
                                    "Cloro async TASK_TIMEOUT scan=%s task=%s provider=%s "
                                    "(tras poll error, processing>%.0fs)",
                                    scan_id,
                                    meta.get("task_id"),
                                    meta.get("provider"),
                                    task_timeout_sec,
                                )
                            else:
                                still_open.append(meta)
                            continue
                        if req_id:
                            meta["cloro_request_id"] = req_id
                        task = body.get("task") if isinstance(body.get("task"), dict) else {}
                        st = (task.get("status") or "").upper()
                        meta["status"] = st
                        cred = body.get("credits")
                        if isinstance(cred, dict):
                            meta["credits_charged"] = cred.get("creditsCharged")
                            meta["credits_to_charge"] = cred.get("creditsToCharge")
                        if st in _TERMINAL:
                            meta["_terminal_body"] = body
                            meta["_completed_at"] = _utcnow_iso()
                            if st == "FAILED":
                                resp = body.get("response")
                                fail_msg = "async_task_failed"
                                if isinstance(resp, dict):
                                    fail_msg = str(resp.get("error") or resp.get("message") or fail_msg)
                                meta["error"] = fail_msg
                                meta["error_detail"] = f"FAILED: {fail_msg}"[:2000]
                                logger.warning(
                                    "Cloro async FAILED scan=%s task=%s provider=%s x-request-id=%s detail=%s",
                                    scan_id,
                                    meta.get("task_id"),
                                    meta.get("provider"),
                                    req_id,
                                    fail_msg[:200],
                                )
                            _emit_if_terminal(meta)
                        elif maybe_mark_processing_timeout(
                            meta, now=time.monotonic(), timeout_sec=task_timeout_sec
                        ):
                            logger.warning(
                                "Cloro async TASK_TIMEOUT scan=%s task=%s provider=%s "
                                "x-request-id=%s (processing>%.0fs)",
                                scan_id,
                                meta.get("task_id"),
                                meta.get("provider"),
                                req_id,
                                task_timeout_sec,
                            )
                            _emit_if_terminal(meta)
                        else:
                            still_open.append(meta)

            if still_open or to_submit:
                time.sleep(poll_interval)
                poll_interval = min(10.0, poll_interval + 0.5)

        for m in meta_tasks:
            tup = _cloro_item_tuple_from_meta(m)
            results_out.append(tup)
            _emit_if_terminal(m)

        if track_activity:
            org_final = fetch_org_async_status()
            update_scan_activity_from_poll(
                scan_id, meta_tasks, org_queue=org_final if org_final.get("ok") else None, finished=True
            )
            if db is not None:
                persist_scan_activity(db, scan_id)
        return results_out
    finally:
        if track_activity:
            clear_scan_activity(scan_id)
