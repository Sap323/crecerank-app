"""OAuth redirect_uri en deploy unificado vs front+API separados."""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from starlette.requests import Request

from app.auth.routes import _is_split_api_on_render, oauth_redirect_base


def _request(host: str, proto: str = "https") -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/dashboard/ga4/oauth/start",
            "headers": [
                (b"host", host.encode()),
                (b"x-forwarded-proto", proto.encode()),
            ],
        }
    )


@pytest.fixture(autouse=True)
def _clear_oauth_env(monkeypatch):
    for key in (
        "OAUTH_REDIRECT_BASE",
        "APP_URL",
        "BACKEND_URL",
        "RENDER_EXTERNAL_URL",
        "OAUTH_ALLOWED_HOSTS",
    ):
        monkeypatch.delenv(key, raising=False)


def test_split_deploy_uses_render_host_for_redirect_uri(monkeypatch):
    monkeypatch.setenv("APP_URL", "https://app.crecerank.com")
    monkeypatch.setenv("BACKEND_URL", "https://app.crecerank.com")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://crecerank.onrender.com")

    assert _is_split_api_on_render() is True

    req = _request("crecerank.onrender.com")
    base = oauth_redirect_base(req)
    assert base == "https://crecerank.onrender.com"
    assert (
        f"{base}/dashboard/ga4/oauth/callback"
        == "https://crecerank.onrender.com/dashboard/ga4/oauth/callback"
    )


def test_unified_custom_domain_uses_request_host(monkeypatch):
    monkeypatch.setenv("APP_URL", "https://app.crecerank.com")
    monkeypatch.setenv("BACKEND_URL", "https://app.crecerank.com")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)

    assert _is_split_api_on_render() is False

    req = _request("app.crecerank.com")
    assert oauth_redirect_base(req) == "https://app.crecerank.com"


def test_oauth_redirect_base_override(monkeypatch):
    monkeypatch.setenv("OAUTH_REDIRECT_BASE", "https://app.crecerank.com")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://crecerank.onrender.com")
    req = _request("crecerank.onrender.com")
    assert oauth_redirect_base(req) == "https://app.crecerank.com"
