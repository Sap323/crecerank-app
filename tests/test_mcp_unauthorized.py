"""Unauthenticated MCP must 401 with RFC 9728 WWW-Authenticate."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.mcp.http import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_post_mcp_without_token_is_401():
    r = _client().post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r.status_code == 401
    www = r.headers.get("www-authenticate") or ""
    assert "Bearer" in www
    assert "resource_metadata=" in www
    assert "oauth-protected-resource" in www


def test_get_mcp_without_token_is_401():
    r = _client().get("/mcp")
    assert r.status_code == 401
    assert "resource_metadata=" in (r.headers.get("www-authenticate") or "")


def test_options_mcp_cors():
    r = _client().options("/mcp")
    assert r.status_code == 204
    assert r.headers.get("access-control-allow-origin") == "*"
