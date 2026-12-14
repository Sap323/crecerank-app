"""Redirects post-OAuth deben volver a APP_URL, no al host del callback en Render."""
from unittest.mock import MagicMock, patch

import pytest

from app.auth.routes import _frontend_url, _spa_public_origin, oauth_redirect_base


def _mock_request(host: str, proto: str = "https") -> MagicMock:
    req = MagicMock()
    req.headers = {"host": host, "x-forwarded-proto": proto}
    req.url.scheme = proto
    return req


@pytest.mark.parametrize(
    "callback_host,expected_origin",
    [
        ("crecerank.onrender.com", "https://app.crecerank.com"),
        ("www.crecerank.onrender.com", "https://app.crecerank.com"),
    ],
)
def test_spa_public_origin_split_render_callback(callback_host, expected_origin):
    env = {
        "APP_URL": "https://app.crecerank.com",
        "BACKEND_URL": "https://app.crecerank.com",
        "RENDER_EXTERNAL_URL": "https://crecerank.onrender.com",
    }
    with patch.dict("os.environ", env, clear=False):
        origin = _spa_public_origin(_mock_request(callback_host))
        assert origin == expected_origin


def test_frontend_url_ga4_connected_on_render_callback():
    env = {
        "APP_URL": "https://app.crecerank.com",
        "BACKEND_URL": "https://app.crecerank.com",
        "RENDER_EXTERNAL_URL": "https://crecerank.onrender.com",
    }
    with patch.dict("os.environ", env, clear=False):
        url = _frontend_url("/dashboard", "ga4=connected", _mock_request("crecerank.onrender.com"))
        assert url == "https://app.crecerank.com/dashboard?ga4=connected"


def test_frontend_url_ga4_error_on_render_callback():
    env = {
        "APP_URL": "https://app.crecerank.com",
        "BACKEND_URL": "https://app.crecerank.com",
        "RENDER_EXTERNAL_URL": "https://crecerank.onrender.com",
    }
    with patch.dict("os.environ", env, clear=False):
        url = _frontend_url("/dashboard", "ga4_error=access_denied", _mock_request("crecerank.onrender.com"))
        assert url == "https://app.crecerank.com/dashboard?ga4_error=access_denied"


def test_spa_public_origin_same_host_as_app():
    env = {
        "APP_URL": "https://app.crecerank.com",
        "BACKEND_URL": "https://app.crecerank.com",
        "RENDER_EXTERNAL_URL": "https://crecerank.onrender.com",
    }
    with patch.dict("os.environ", env, clear=False):
        origin = _spa_public_origin(_mock_request("app.crecerank.com"))
        assert origin == "https://app.crecerank.com"


def test_oauth_redirect_base_uses_render_when_split():
    env = {
        "APP_URL": "https://app.crecerank.com",
        "BACKEND_URL": "https://app.crecerank.com",
        "RENDER_EXTERNAL_URL": "https://crecerank.onrender.com",
    }
    with patch.dict("os.environ", env, clear=False):
        base = oauth_redirect_base(_mock_request("crecerank.onrender.com"))
        assert base == "https://crecerank.onrender.com"


def test_spa_public_origin_localhost_vite():
    env = {
        "APP_URL": "http://localhost:5173",
        "BACKEND_URL": "http://localhost:8000",
    }
    with patch.dict("os.environ", env, clear=False):
        origin = _spa_public_origin(_mock_request("localhost:8000", proto="http"))
        assert origin == "http://localhost:5173"
