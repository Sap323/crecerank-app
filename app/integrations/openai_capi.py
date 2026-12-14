"""
OpenAI Ads Conversions API (CAPI) para el alta de usuarios en app.crecerank.com.

Mismo Pixel que WordPress / PixelYourSite (crecerank.com). Allí el pixel solo ve
page_viewed; la cuenta se crea acá, así que `registration_completed` sale desde
este servidor (y, deduplicado por `id`, desde el pixel del navegador de la app).

Variables (solo servidor, nunca al front):
  OPENAI_ADS_PIXEL_ID o PUBLIC_OPENAI_ADS_PIXEL_ID — ID público del pixel (default: el de CreceRank).
  OPENAI_ADS_CONVERSIONS_API_KEY — clave de la Conversions API (Ads Manager → Conversions → API keys).
  OPENAI_ADS_VALIDATE_ONLY — "1" para validar el payload sin guardar el evento (pruebas).

Docs: https://developers.openai.com/ads/conversions-api
      https://developers.openai.com/ads/supported-events
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger(__name__)

DEFAULT_OPENAI_PIXEL_ID = "NqrsnGQP2iuqYiCjzFcBP1"
EVENTS_URL = "https://bzr.openai.com/v1/events"
INTEGRATION_SOURCE = "crecerank_app"
EVENT_TYPE_REGISTRATION = "registration_completed"
DATA_TYPE_CUSTOMER_ACTION = "customer_action"
EVENT_ID_PREFIX = "signup_"
DEFAULT_SOURCE_URL = "https://app.crecerank.com/"
# Cookies de primera parte que escribe el pixel (oaiq.min.js).
OPPREF_COOKIE = "__oppref"
OBREF_COOKIE = "__obref"


def openai_pixel_id() -> str:
    for key in ("OPENAI_ADS_PIXEL_ID", "PUBLIC_OPENAI_ADS_PIXEL_ID"):
        v = (os.getenv(key) or "").strip()
        if v:
            return v
    return DEFAULT_OPENAI_PIXEL_ID


def _api_key() -> str:
    return (os.getenv("OPENAI_ADS_CONVERSIONS_API_KEY") or "").strip()


def openai_capi_configured() -> bool:
    return bool(_api_key() and openai_pixel_id())


def _validate_only() -> bool:
    return (os.getenv("OPENAI_ADS_VALIDATE_ONLY") or "").strip().lower() in {"1", "true", "yes"}


def registration_event_id(user_id: Any) -> str:
    """
    ID estable y único por cuenta: el mismo en el navegador (pixel `event_id`) y en el
    servidor (`events[].id`). OpenAI deduplica por Pixel ID + nombre de evento + id, y se
    queda con el primero, así que recargas, reintentos o un segundo login no suman.
    """
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("user_id requerido para registration_event_id")
    return f"{EVENT_ID_PREFIX}{uid}"


def _sha256_norm(value: str) -> str:
    normalized = (value or "").strip().lower()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _sha256_external_id(value: str) -> str:
    # External ID: solo trim, se preserva mayúsculas/minúsculas (docs OpenAI).
    normalized = (value or "").strip()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _user(
    *,
    email: Optional[str] = None,
    user_id: Optional[str] = None,
    client_ip: Optional[str] = None,
    user_agent: Optional[str] = None,
    obref: Optional[str] = None,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {}
    em = _sha256_norm(email or "")
    if em:
        data["emails_sha256"] = [em]
    ext = _sha256_external_id(str(user_id or ""))
    if ext:
        data["external_ids_sha256"] = [ext]
    ob = (obref or "").strip()
    if ob:
        data["obref"] = ob
    ip = (client_ip or "").strip()
    if ip:
        data["ip_address"] = ip
    ua = (user_agent or "").strip()
    if ua:
        data["user_agent"] = ua[:1024]
    return data


def _source_url(value: Optional[str]) -> str:
    v = (value or "").strip()
    if v.startswith("http://") or v.startswith("https://"):
        return v[:2048]
    return DEFAULT_SOURCE_URL


def build_registration_completed_event(
    *,
    user_id: str,
    email: Optional[str] = None,
    source_url: Optional[str] = None,
    client_ip: Optional[str] = None,
    user_agent: Optional[str] = None,
    oppref: Optional[str] = None,
    obref: Optional[str] = None,
    event_time_ms: Optional[int] = None,
) -> Dict[str, Any]:
    """Evento `registration_completed` (data.type `customer_action`) listo para `events[]`."""
    event: Dict[str, Any] = {
        "id": registration_event_id(user_id),
        "type": EVENT_TYPE_REGISTRATION,
        "timestamp_ms": int(event_time_ms if event_time_ms is not None else time.time() * 1000),
        "action_source": "web",
        "source_url": _source_url(source_url),
        "data": {"type": DATA_TYPE_CUSTOMER_ACTION},
    }
    op = (oppref or "").strip()
    if op:
        # Identificador de click que escribe el pixel; se pasa sin modificar.
        event["oppref"] = op
    user = _user(
        email=email,
        user_id=user_id,
        client_ip=client_ip,
        user_agent=user_agent,
        obref=obref,
    )
    if user:
        event["user"] = user
    return event


def send_registration_completed(
    *,
    user_id: str,
    email: Optional[str] = None,
    source_url: Optional[str] = None,
    client_ip: Optional[str] = None,
    user_agent: Optional[str] = None,
    oppref: Optional[str] = None,
    obref: Optional[str] = None,
) -> bool:
    """
    Envía `registration_completed` por la Conversions API. No lanza: falla en silencio (log).
    Llamar SOLO cuando la cuenta quedó creada en la base; nunca en intentos fallidos.
    """
    key = _api_key()
    pixel = openai_pixel_id()
    if not key or not pixel:
        return False
    try:
        event = build_registration_completed_event(
            user_id=user_id,
            email=email,
            source_url=source_url,
            client_ip=client_ip,
            user_agent=user_agent,
            oppref=oppref,
            obref=obref,
        )
    except ValueError:
        logger.warning("OpenAI CAPI registration_completed sin user_id: no se envía")
        return False

    payload: Dict[str, Any] = {
        "validate_only": _validate_only(),
        "integration_source": INTEGRATION_SOURCE,
        "events": [event],
    }
    try:
        with httpx.Client(timeout=12.0) as client:
            r = client.post(
                EVENTS_URL,
                params={"pid": pixel},
                json=payload,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            )
        if r.status_code >= 400:
            logger.warning(
                "OpenAI CAPI registration_completed HTTP %s id=%s: %s",
                r.status_code,
                event["id"],
                (r.text or "")[:400],
            )
            return False
        logger.info(
            "OpenAI CAPI registration_completed ok id=%s validate_only=%s resp=%s",
            event["id"],
            payload["validate_only"],
            (r.text or "")[:200],
        )
        return True
    except Exception:
        logger.exception("OpenAI CAPI registration_completed falló id=%s", event["id"])
        return False


def schedule_registration_completed(**kwargs: Any) -> Optional[str]:
    """
    Dispara CAPI en background. Devuelve el event id estable (para el pixel del navegador),
    también cuando la API no está configurada, así el navegador igual deduplica bien.
    """
    try:
        eid = registration_event_id(kwargs.get("user_id"))
    except ValueError:
        return None
    if not openai_capi_configured():
        return eid

    def _run() -> None:
        try:
            send_registration_completed(**kwargs)
        except Exception:
            logger.exception("OpenAI CAPI background task falló")

    threading.Thread(target=_run, name="openai-capi-registration-completed", daemon=True).start()
    return eid


def oai_cookies_from_request(request: Any) -> tuple[Optional[str], Optional[str]]:
    """Lee las cookies del pixel (`__oppref`, `__obref`) del request (Starlette/FastAPI)."""
    try:
        cookies = getattr(request, "cookies", None) or {}
        oppref = (cookies.get(OPPREF_COOKIE) or "").strip() or None
        obref = (cookies.get(OBREF_COOKIE) or "").strip() or None
        return oppref, obref
    except Exception:
        return None, None
