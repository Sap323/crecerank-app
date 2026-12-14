"""RFC 8414 / RFC 9728 metadata advertised to Claude and ChatGPT."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.mcp.oauth_routes import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_authorization_server_metadata_shape():
    r = _client().get("/.well-known/oauth-authorization-server")
    assert r.status_code == 200
    data = r.json()
    assert data["code_challenge_methods_supported"] == ["S256"]
    assert data["client_id_metadata_document_supported"] is True
    assert "none" in data["token_endpoint_auth_methods_supported"]
    assert "authorization_code" in data["grant_types_supported"]
    assert "mcp.read" in data["scopes_supported"]
    assert "mcp.destructive" in data["scopes_supported"]
    assert data["authorization_endpoint"].endswith("/mcp/oauth/authorize")
    assert data["token_endpoint"].endswith("/mcp/oauth/token")
    assert data["registration_endpoint"].endswith("/mcp/oauth/register")
    assert data["userinfo_endpoint"].endswith("/mcp/oauth/userinfo")
    assert "jwks_uri" not in data


def test_protected_resource_includes_path():
    r = _client().get("/.well-known/oauth-protected-resource")
    assert r.status_code == 200
    data = r.json()
    assert data["resource"].rstrip("/").endswith("/mcp")
    assert data["bearer_methods_supported"] == ["header"]
    assert data["authorization_servers"]


def test_path_aware_protected_resource_matches():
    a = _client().get("/.well-known/oauth-protected-resource").json()
    b = _client().get("/.well-known/oauth-protected-resource/mcp").json()
    assert a == b
    assert a["resource"].endswith("/mcp")


def test_openid_configuration_alias():
    r = _client().get("/.well-known/openid-configuration")
    assert r.status_code == 200
    assert r.json()["issuer"]


def test_openai_apps_challenge_404_when_unset(monkeypatch):
    monkeypatch.delenv("OPENAI_APPS_CHALLENGE_TOKEN", raising=False)
    r = _client().get("/.well-known/openai-apps-challenge")
    assert r.status_code == 404


def test_openai_apps_challenge_plain(monkeypatch):
    monkeypatch.setenv("OPENAI_APPS_CHALLENGE_TOKEN", "verify-token-abc")
    r = _client().get("/.well-known/openai-apps-challenge")
    assert r.status_code == 200
    assert r.text == "verify-token-abc"


def test_mcp_json_discovery():
    r = _client().get("/.well-known/mcp.json")
    assert r.status_code == 200
    data = r.json()
    assert data["transport"] == "streamable-http"
    assert data["mcp_url"].endswith("/mcp")
    assert "docs" in data
    assert "agents" in data


def test_issuer_prefers_render_external_over_static_site(monkeypatch):
    """Split deploy: APP_URL is the SPA host; OAuth must stay on this FastAPI process."""
    from app.mcp.urls import mcp_issuer, mcp_resource_url, mcp_spa_origin

    monkeypatch.setenv("APP_URL", "https://app.crecerank.com")
    monkeypatch.setenv("BACKEND_URL", "https://app.crecerank.com")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://crecerank.onrender.com")
    monkeypatch.delenv("MCP_ISSUER", raising=False)
    monkeypatch.delenv("MCP_RESOURCE_URL", raising=False)
    assert mcp_issuer() == "https://crecerank.onrender.com"
    assert mcp_resource_url() == "https://crecerank.onrender.com/mcp"
    assert mcp_spa_origin() == "https://app.crecerank.com"
    data = _client().get("/.well-known/oauth-authorization-server").json()
    assert data["issuer"] == "https://crecerank.onrender.com"
    assert data["authorization_endpoint"] == "https://crecerank.onrender.com/mcp/oauth/authorize"


def test_issuer_explicit_mcp_issuer_wins(monkeypatch):
    from app.mcp.urls import mcp_issuer

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://crecerank.onrender.com")
    monkeypatch.setenv("MCP_ISSUER", "https://app.crecerank.com")
    assert mcp_issuer() == "https://app.crecerank.com"
