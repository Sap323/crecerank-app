"""Headers HTTP de endurecimiento (CSP, HSTS, anti-clickjacking)."""
from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response


PUBLIC_AD_LIBRARY_PREFIX = "/public/chatgpt-ads"
WORDPRESS_FRAME_ANCESTORS = (
    "'self'",
    "https://crecerank.com",
    "https://www.crecerank.com",
    "https://app.crecerank.com",
)


def is_public_ad_library_path(path: str) -> bool:
    return path == PUBLIC_AD_LIBRARY_PREFIX or path.startswith(PUBLIC_AD_LIBRARY_PREFIX + "/")


def is_indexable_ad_library_path(path: str) -> bool:
    """Páginas de país, índice y sitemap: se pueden posicionar. El embed y la API, no."""
    clean = (path or "").split("?")[0].rstrip("/") or "/"
    if clean in ("/public/chatgpt-ads/paises", "/public/chatgpt-ads/sitemap.xml"):
        return True
    prefix = "/public/chatgpt-ads/pais/"
    if not clean.startswith(prefix):
        return False
    slug = clean[len(prefix):]
    return bool(slug) and "/" not in slug and all(ch.isalnum() or ch == "-" for ch in slug)


def _public_ad_library_csp() -> str:
    return "; ".join(
        [
            "default-src 'self'",
            "base-uri 'self'",
            "frame-ancestors " + " ".join(WORDPRESS_FRAME_ANCESTORS),
            "form-action 'self'",
            "script-src 'self' 'unsafe-inline'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob: https:",
            "font-src 'self' data:",
            "connect-src 'self'",
            "object-src 'none'",
        ]
    )


def _content_security_policy() -> str:
    """
    CSP pragmática para la SPA (inline scripts en index.html + checkout Polar embebido).
    connect-src https: permite PostHog, favicons y APIs externas del front.
    """
    return "; ".join(
        [
            "default-src 'self'",
            "base-uri 'self'",
            "frame-ancestors 'none'",
            "form-action 'self'",
            "script-src 'self' 'unsafe-inline'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob: https:",
            "font-src 'self' data:",
            "connect-src 'self' https:",
            "frame-src 'self' https://checkout.polar.sh https://*.polar.sh https://www.youtube.com https://www.youtube-nocookie.com",
            "media-src 'self' https:",
            "object-src 'none'",
        ]
    )


def apply_security_headers(response: Response, request: Request, *, production: bool) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=(), payment=(self)",
    )
    if is_public_ad_library_path(request.url.path):
        response.headers["Content-Security-Policy"] = _public_ad_library_csp()
        if "x-frame-options" in response.headers:
            del response.headers["x-frame-options"]
        gallery = (request.url.path or "").rstrip("/") or "/"
        if is_indexable_ad_library_path(request.url.path) and response.status_code < 400:
            response.headers["X-Robots-Tag"] = "index, follow"
        elif gallery == PUBLIC_AD_LIBRARY_PREFIX:
            response.headers["X-Robots-Tag"] = "noindex"
        else:
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    else:
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", _content_security_policy())
    if production and request.url.scheme == "https":
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
