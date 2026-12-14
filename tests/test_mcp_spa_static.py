from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.spa_static import _is_api_get_path


def test_spa_does_not_swallow_mcp_or_well_known():
    assert _is_api_get_path("/mcp") is True
    assert _is_api_get_path("/mcp/") is True
    assert _is_api_get_path("/mcp/docs.md") is True
    assert _is_api_get_path("/mcp/oauth/authorize") is True
    assert _is_api_get_path("/.well-known/oauth-authorization-server") is True
    assert _is_api_get_path("/.well-known/mcp.json") is True
    assert _is_api_get_path("/llms.txt") is True
    assert _is_api_get_path("/robots.txt") is True
    assert _is_api_get_path("/chatgpt-ad-capture.zip") is True
    assert _is_api_get_path("/chatgpt-ad-capture/version") is True
    assert _is_api_get_path("/webhooks/resend") is True


def test_human_mcp_pages_are_spa():
    assert _is_api_get_path("/integrations/mcp") is False
    assert _is_api_get_path("/integrations/mcp/agents") is False
    assert _is_api_get_path("/integrations/mcp/docs") is False
    assert _is_api_get_path("/integrations/mcp/oauth/consent") is False


def test_llms_txt_endpoint():
    from app.mcp.http import router

    app = FastAPI()
    app.include_router(router)
    r = TestClient(app).get("/llms.txt")
    assert r.status_code == 200
    assert "Streamable HTTP" in r.text
    assert "/mcp" in r.text
    assert "https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais/uruguay/" in r.text

    robots = TestClient(app).get("/robots.txt")
    assert robots.status_code == 200
    assert "Sitemap: " in robots.text
    assert "/public/chatgpt-ads/sitemap.xml" in robots.text
