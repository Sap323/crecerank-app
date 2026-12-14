"""Public MCP and OAuth issuer URLs."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from app.public_env import get_app_url, get_backend_url


def mcp_issuer() -> str:
    """Origin that actually serves /mcp/oauth/* and /.well-known (this FastAPI process).

    APP_URL / BACKEND_URL may be the Static Site (app.crecerank.com). That host rewrites
    unknown paths to the SPA, so Claude's OAuth authorize URL would land on the dashboard.
    Prefer RENDER_EXTERNAL_URL unless MCP_ISSUER is set (canonical custom domain later).
    """
    explicit = (os.getenv("MCP_ISSUER") or "").strip().rstrip("/")
    if explicit:
        return explicit
    render = (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if render:
        return render
    return get_backend_url().rstrip("/") or get_app_url().rstrip("/")


def mcp_resource_url() -> str:
    explicit = (os.getenv("MCP_RESOURCE_URL") or "").strip().rstrip("/")
    if explicit:
        return explicit
    return f"{mcp_issuer()}/mcp"


def mcp_spa_origin() -> str:
    return get_app_url().rstrip("/")


def resource_metadata_url() -> str:
    return f"{mcp_issuer()}/.well-known/oauth-protected-resource"


def resource_metadata_url_with_path() -> str:
    """RFC 9728 path-aware well-known when the resource is /mcp."""
    return f"{mcp_issuer()}/.well-known/oauth-protected-resource/mcp"


def hostname_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""
