"""
URLs públicas para redirects OAuth, emails y CORS.

En Render.com, `RENDER_EXTERNAL_URL` se inyecta sola (https://tu-servicio.onrender.com).
Si no definís `APP_URL` / `BACKEND_URL`, usamos esa URL y el deploy unificado funciona sin copiar URLs a mano.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse, urlunparse


def _strip(key: str) -> str:
    return (os.getenv(key) or "").strip().rstrip("/")


def get_app_url() -> str:
    """Origen de la SPA (redirects post-login, enlaces en emails)."""
    u = _strip("APP_URL")
    if u:
        return u
    u = _strip("RENDER_EXTERNAL_URL")
    if u:
        return u
    return "http://localhost:5173"


def get_backend_url() -> str:
    """Origen del API (OAuth callback, redirect_uri)."""
    u = _strip("BACKEND_URL")
    if u:
        return u
    u = _strip("RENDER_EXTERNAL_URL")
    if u:
        return u
    return "http://localhost:8000"


def cors_origin_variants(url: str) -> list[str]:
    """
    Orígenes para CORS: la URL y la variante con/sin www.
    Si entrás por https://www.app.com y solo ALLOW list tiene https://app.com, el navegador bloquea el fetch.
    """
    u = (url or "").strip().rstrip("/")
    if not u:
        return []
    try:
        p = urlparse(u)
    except Exception:
        return [u]
    if not p.scheme or not p.hostname:
        return [u]
    h = p.hostname.lower()
    alt_h = h[4:] if h.startswith("www.") else f"www.{h}"
    new_netloc = p.netloc.replace(h, alt_h, 1)
    alt = urlunparse(p._replace(netloc=new_netloc)).rstrip("/")
    return [u, alt] if alt != u else [u]


def is_production_https() -> bool:
    """True si las URLs públicas son https (cookies Secure / SameSite)."""
    if _strip("RENDER_EXTERNAL_URL").startswith("https://"):
        return True
    if get_app_url().startswith("https://"):
        return True
    if get_backend_url().startswith("https://"):
        return True
    if os.getenv("RENDER", "").strip().lower() in ("true", "1", "yes"):
        return True
    return False
