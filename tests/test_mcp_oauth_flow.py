"""OAuth register / authorize / token / refresh / JWT isolation."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import tests.mcp_sqlite  # noqa: F401  — JSONB → JSON on SQLite

from app.auth.jwt_access import create_access_token, decode_access_token_user_id
from app.database import get_db
from app.mcp.models import (
    Base,
    McpOAuthClient,
    McpOAuthCode,
    McpOAuthPending,
    McpRefreshToken,
    McpToolCall,
    McpUserGrant,
)
from app.mcp.oauth_routes import router
from app.mcp.oauth_tokens import create_mcp_access_token, decode_mcp_access_token
from app.mcp.pkce import s256_challenge
from app.mcp.urls import mcp_resource_url


@pytest.fixture()
def oauth_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine,
        tables=[
            McpOAuthClient.__table__,
            McpOAuthPending.__table__,
            McpOAuthCode.__table__,
            McpRefreshToken.__table__,
            McpUserGrant.__table__,
            McpToolCall.__table__,
        ],
    )
    Session = sessionmaker(bind=engine)

    def _get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr("app.mcp.oauth_routes.get_current_user_id", lambda request: "user-1")
    monkeypatch.setattr(
        "app.mcp.oauth_routes.get_user_by_id",
        lambda db, uid: SimpleNamespace(id=uid, email="demo@crecerank.com", name="Demo"),
    )
    monkeypatch.setattr("app.mcp.oauth_routes.has_active_subscription_access", lambda user: True)
    monkeypatch.setattr("app.mcp.oauth_routes.is_platform_admin", lambda user: False)
    monkeypatch.setattr("app.mcp.oauth_routes.record_audit_event", lambda **kwargs: None)

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = _get_db
    return TestClient(app)


def test_dcr_register_and_pkce_token(oauth_client):
    verifier = "A" * 64
    challenge = s256_challenge(verifier)
    resource = mcp_resource_url()
    reg = oauth_client.post(
        "/mcp/oauth/register",
        json={
            "client_name": "Test Client",
            "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
            "token_endpoint_auth_method": "none",
        },
    )
    assert reg.status_code == 201
    client_id = reg.json()["client_id"]
    assert client_id.startswith("dcr_")

    auth = oauth_client.get(
        "/mcp/oauth/authorize",
        params={
            "client_id": client_id,
            "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "xyz",
            "resource": resource,
            "scope": "mcp.read mcp.write openid email offline_access",
        },
        follow_redirects=False,
    )
    assert auth.status_code == 302
    loc = auth.headers["location"]
    assert "/integrations/mcp/oauth/consent?rid=" in loc
    rid = loc.rsplit("rid=", 1)[-1]

    pending = oauth_client.get(f"/mcp/oauth/pending/{rid}")
    assert pending.status_code == 200
    assert pending.json()["authenticated"] is True

    consent = oauth_client.post(
        "/mcp/oauth/consent",
        json={"rid": rid, "allow": True, "include_destructive": False},
    )
    assert consent.status_code == 200
    redirect_to = consent.json()["redirect_to"]
    assert "code=" in redirect_to
    from urllib.parse import parse_qs, urlparse

    code = parse_qs(urlparse(redirect_to).query)["code"][0]

    tok = oauth_client.post(
        "/mcp/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
            "client_id": client_id,
            "code_verifier": verifier,
            "resource": resource,
        },
    )
    assert tok.status_code == 200
    body = tok.json()
    access = body["access_token"]
    refresh = body["refresh_token"]
    payload = decode_mcp_access_token(access)
    assert payload is not None
    assert payload["typ"] == "crecerank_mcp"
    assert payload["aud"].rstrip("/") == resource.rstrip("/")

    reused = oauth_client.post(
        "/mcp/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
            "client_id": client_id,
            "code_verifier": verifier,
            "resource": resource,
        },
    )
    assert reused.status_code == 400
    assert reused.json()["detail"]["error"] == "invalid_grant"

    refreshed = oauth_client.post(
        "/mcp/oauth/token",
        data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id},
    )
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["refresh_token"]
    assert new_refresh != refresh

    replay = oauth_client.post(
        "/mcp/oauth/token",
        data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id},
    )
    assert replay.status_code == 400
    assert replay.json()["detail"]["error"] == "invalid_grant"


def test_token_rejects_json_body(oauth_client):
    r = oauth_client.post(
        "/mcp/oauth/token",
        json={"grant_type": "authorization_code"},
    )
    assert r.status_code in (415, 422)


def test_spa_and_mcp_jwts_are_isolated():
    spa = create_access_token("user-1")
    mcp = create_mcp_access_token(user_id="user-1", client_id="c", scopes=["mcp.read"])
    assert decode_mcp_access_token(spa) is None
    assert decode_access_token_user_id(mcp) is None
    assert decode_access_token_user_id(spa) == "user-1"
    assert decode_mcp_access_token(mcp)["sub"] == "user-1"


def test_cimd_https_client(oauth_client, monkeypatch):
    async def fake_cimd(client_id: str):
        return {
            "client_id": client_id,
            "client_name": "Claude",
            "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
            "token_endpoint_auth_method": "none",
        }

    monkeypatch.setattr("app.mcp.oauth_routes._load_cimd", fake_cimd)
    verifier = "B" * 64
    challenge = s256_challenge(verifier)
    cid = "https://claude.ai/oauth/client-metadata.json"
    auth = oauth_client.get(
        "/mcp/oauth/authorize",
        params={
            "client_id": cid,
            "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": mcp_resource_url(),
        },
        follow_redirects=False,
    )
    assert auth.status_code == 302
