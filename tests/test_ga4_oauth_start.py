"""GA4 OAuth start: JWT de la SPA reconstitue la sesión; sin auth redirige en vez de JSON 401."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.auth.jwt_access import create_access_token
from app.dashboard.ga4_routes import hydrate_session_from_access_token, router
from app.database import get_db


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret-key-for-sessions-32b")
    app.include_router(router, prefix="/dashboard")
    app.dependency_overrides[get_db] = lambda: MagicMock()
    return TestClient(app)


def test_hydrate_session_from_valid_jwt() -> None:
    request = SimpleNamespace(session={})
    uid = hydrate_session_from_access_token(request, create_access_token("user-99"))
    assert uid == "user-99"
    assert request.session["user_id"] == "user-99"


def test_hydrate_session_ignores_invalid_jwt() -> None:
    request = SimpleNamespace(session={})
    assert hydrate_session_from_access_token(request, "not-a-jwt") is None
    assert request.session == {}


def test_unauthenticated_start_redirects_instead_of_json_401() -> None:
    client = _client()
    r = client.get("/dashboard/ga4/oauth/start", follow_redirects=False)
    assert r.status_code == 302
    assert "ga4_error=not_authenticated" in r.headers.get("location", "")
    assert r.headers.get("content-type", "").startswith("application/json") is False


def test_post_jwt_starts_google_oauth_without_cookie(monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "gsecret")
    user = SimpleNamespace(id="u1", email="owner@example.com", plan="admin")
    brand = SimpleNamespace(id="brand-1")
    with patch("app.auth.routes.get_user_by_id", return_value=user), patch(
        "app.dashboard.ga4_routes.get_active_brand", return_value=brand
    ), patch("app.dashboard.ga4_routes.ga4_oauth_configured", return_value=True):
        client = _client()
        token = create_access_token("u1")
        r = client.post(
            "/dashboard/ga4/oauth/start",
            data={"access_token": token},
            follow_redirects=False,
        )
    assert r.status_code == 302
    location = r.headers.get("location", "")
    assert "accounts.google.com" in location
    assert "access_token" not in location
    assert r.headers.get("referrer-policy") == "no-referrer"
