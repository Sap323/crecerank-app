"""
Meta Conversions API (CAPI) para eventos de registro en app.crecerank.com.

Mismo Pixel que WordPress / PixelYourSite (crecerank.com).
Variables:
  META_PIXEL_ID o PUBLIC_META_PIXEL_ID — ID público del pixel (default: el de CreceRank).
  META_CAPI_ACCESS_TOKEN — token de la Conversions API (el mismo que en PixelYourSite).
  META_CAPI_TEST_EVENT_CODE — opcional, para Test Events en Events Manager.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
import uuid
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger(__name__)

DEFAULT_META_PIXEL_ID = "838904528468069"
GRAPH_API_VERSION = "v21.0"


def meta_pixel_id() -> str:
    for key in ("META_PIXEL_ID", "PUBLIC_META_PIXEL_ID", "FACEBOOK_PIXEL_ID"):
        v = (os.getenv(key) or "").strip()
        if v:
            return v
    return DEFAULT_META_PIXEL_ID


def _access_token() -> str:
    for key in ("META_CAPI_ACCESS_TOKEN", "META_PIXEL_ACCESS_TOKEN", "FACEBOOK_CAPI_ACCESS_TOKEN"):
        v = (os.getenv(key) or "").strip()
        if v:
            return v
    return ""


def meta_capi_configured() -> bool:
    return bool(_access_token() and meta_pixel_id())


def new_event_id() -> str:
    return str(uuid.uuid4())


def _sha256_norm(value: str) -> str:
    normalized = (value or "").strip().lower()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _user_data(
    *,
    email: Optional[str] = None,
    user_id: Optional[str] = None,
    client_ip: Optional[str] = None,
    client_user_agent: Optional[str] = None,
    fbp: Optional[str] = None,
    fbc: Optional[str] = None,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {}
    em = _sha256_norm(email or "")
    if em:
        data["em"] = [em]
    if user_id:
        # external_id: hashear para no enviar el UUID en claro
        ext = _sha256_norm(str(user_id))
        if ext:
            data["external_id"] = [ext]
    if client_ip:
        data["client_ip_address"] = client_ip.strip()
    if client_user_agent:
        data["client_user_agent"] = client_user_agent.strip()[:1024]
    if fbp:
        data["fbp"] = fbp.strip()
    if fbc:
        data["fbc"] = fbc.strip()
    return data


def send_complete_registration(
    *,
    email: Optional[str] = None,
    user_id: Optional[str] = None,
    event_id: Optional[str] = None,
    event_source_url: Optional[str] = None,
    client_ip: Optional[str] = None,
    client_user_agent: Optional[str] = None,
    fbp: Optional[str] = None,
    fbc: Optional[str] = None,
    method: Optional[str] = None,
) -> bool:
    """
    Envía CompleteRegistration por CAPI. No lanza: falla en silencio (log).
    Usá el mismo event_id en el pixel del navegador para deduplicar.
    """
    token = _access_token()
    pixel = meta_pixel_id()
    if not token or not pixel:
        return False

    eid = (event_id or "").strip() or new_event_id()
    custom_data: Dict[str, Any] = {"status": "completed"}
    if method:
        custom_data["registration_method"] = str(method)[:64]

    event: Dict[str, Any] = {
        "event_name": "CompleteRegistration",
        "event_time": int(time.time()),
        "event_id": eid,
        "action_source": "website",
        "user_data": _user_data(
            email=email,
            user_id=user_id,
            client_ip=client_ip,
            client_user_agent=client_user_agent,
            fbp=fbp,
            fbc=fbc,
        ),
        "custom_data": custom_data,
    }
    if event_source_url:
        event["event_source_url"] = event_source_url.strip()[:2048]

    payload: Dict[str, Any] = {
        "data": [event],
        "access_token": token,
    }
    test_code = (os.getenv("META_CAPI_TEST_EVENT_CODE") or "").strip()
    if test_code:
        payload["test_event_code"] = test_code

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{pixel}/events"
    try:
        with httpx.Client(timeout=12.0) as client:
            r = client.post(url, json=payload)
        if r.status_code >= 400:
            logger.warning(
                "Meta CAPI CompleteRegistration HTTP %s: %s",
                r.status_code,
                (r.text or "")[:400],
            )
            return False
        logger.info("Meta CAPI CompleteRegistration ok event_id=%s", eid)
        return True
    except Exception:
        logger.exception("Meta CAPI CompleteRegistration falló")
        return False


def schedule_complete_registration(**kwargs: Any) -> Optional[str]:
    """
    Dispara CAPI en background. Devuelve el event_id usado (para el pixel del browser).
    """
    eid = (kwargs.get("event_id") or "").strip() or new_event_id()
    kwargs["event_id"] = eid
    if not meta_capi_configured():
        return eid

    def _run() -> None:
        try:
            send_complete_registration(**kwargs)
        except Exception:
            logger.exception("Meta CAPI background task falló")

    threading.Thread(target=_run, name="meta-capi-complete-registration", daemon=True).start()
    return eid


def fbp_fbc_from_request(request: Any) -> tuple[Optional[str], Optional[str]]:
    """Lee cookies Meta del request (Starlette/FastAPI)."""
    try:
        cookies = getattr(request, "cookies", None) or {}
        fbp = (cookies.get("_fbp") or "").strip() or None
        fbc = (cookies.get("_fbc") or "").strip() or None
        return fbp, fbc
    except Exception:
        return None, None


def client_ip_from_request(request: Any) -> Optional[str]:
    try:
        forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
        if request.client and request.client.host:
            return str(request.client.host)
    except Exception:
        pass
    return None
