"""
Config pública para el cliente (sin secretos de servidor). PostHog: clave de proyecto pensada para el navegador.
"""
import os

from fastapi import APIRouter

from app.public_chatgpt_ads import router as chatgpt_ads_router
from app.dashboard.autopilot.public_routes import router as autopilot_public_router
from app.dashboard.piloto_mails.public_routes import router as piloto_public_router
from app.referrals.routes import public_router as referrals_public_router

router = APIRouter()
router.include_router(chatgpt_ads_router)
router.include_router(autopilot_public_router)
router.include_router(piloto_public_router)
router.include_router(referrals_public_router)


def _strip_env(*keys: str) -> str:
    for k in keys:
        v = (os.getenv(k) or "").strip()
        if v:
            return v
    return ""


def _posthog_ingest_host() -> str:
    host = _strip_env("PUBLIC_POSTHOG_HOST", "POSTHOG_PUBLIC_HOST") or "https://us.i.posthog.com"
    host = host.rstrip("/")
    fixes = {
        "https://app.posthog.com": "https://us.i.posthog.com",
        "https://eu.posthog.com": "https://eu.i.posthog.com",
        "https://us.posthog.com": "https://us.i.posthog.com",
    }
    return fixes.get(host, host)


def _posthog_app_host(ingest_host: str) -> str:
    explicit = _strip_env("PUBLIC_POSTHOG_APP_HOST", "POSTHOG_APP_HOST")
    if explicit:
        return explicit.rstrip("/")
    ingest_to_app = {
        "https://us.i.posthog.com": "https://us.posthog.com",
        "https://eu.i.posthog.com": "https://eu.posthog.com",
    }
    return ingest_to_app.get(ingest_host, "https://us.posthog.com")


def _posthog_project_id():
    raw = _strip_env("PUBLIC_POSTHOG_PROJECT_ID", "POSTHOG_PROJECT_ID", "VITE_PUBLIC_POSTHOG_PROJECT_ID")
    return raw if raw else None


@router.get("/posthog-config")
def posthog_public_config():
    """
    Clave/host para inicializar posthog-js en runtime (no requiere VITE_ en el build).
    Definí en Render: PUBLIC_POSTHOG_KEY=phc_… y opcionalmente PUBLIC_POSTHOG_HOST (default US ingest).
    Para enlaces admin a perfiles: PUBLIC_POSTHOG_PROJECT_ID (número en la URL del proyecto en PostHog).
    """
    key = _strip_env("PUBLIC_POSTHOG_KEY", "POSTHOG_PUBLIC_KEY")
    host = _posthog_ingest_host()
    return {
        "key": key if key else None,
        "host": host,
        "app_host": _posthog_app_host(host),
        "project_id": _posthog_project_id(),
    }


@router.get("/meta-pixel-config")
def meta_pixel_public_config():
    """
    Pixel ID público para el navegador (mismo que WordPress / PixelYourSite).
    Opcional en Render: PUBLIC_META_PIXEL_ID o META_PIXEL_ID.
    """
    from app.integrations.meta_capi import meta_pixel_id

    pixel_id = _strip_env("PUBLIC_META_PIXEL_ID", "META_PIXEL_ID", "FACEBOOK_PIXEL_ID") or meta_pixel_id()
    return {"pixel_id": pixel_id if pixel_id else None}
