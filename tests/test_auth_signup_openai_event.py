"""
/auth/complete-signup: `registration_completed` de OpenAI Ads se programa UNA vez,
solo cuando la cuenta quedó creada; nunca en intentos fallidos.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from itsdangerous import BadSignature, SignatureExpired
from starlette.middleware.sessions import SessionMiddleware

from app.auth import routes as auth_routes
from app.database import get_db


class _DummyDb:
    def add(self, *a, **k):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def refresh(self, *a, **k):
        pass


@pytest.fixture()
def signup_client(monkeypatch):
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="x" * 32)
    app.include_router(auth_routes.router, prefix="/auth")

    def _get_db():
        yield _DummyDb()

    app.dependency_overrides[get_db] = _get_db

    created_user = SimpleNamespace(id="user-123", email="nuevo@example.com", name="Nuevo")
    calls = {"openai": [], "meta": [], "register": []}

    def _register_user(db, email, password, name=None, **kwargs):
        calls["register"].append(email)
        return created_user

    monkeypatch.setattr(auth_routes, "load_signup_token", lambda token: {"email": "nuevo@example.com"})
    monkeypatch.setattr(auth_routes, "get_user_by_email", lambda db, email: None)
    monkeypatch.setattr(auth_routes, "register_user", _register_user)
    monkeypatch.setattr(auth_routes, "record_audit_event", lambda **kwargs: None)

    import app.integrations.meta_capi as meta_capi
    import app.integrations.openai_capi as openai_capi

    def _schedule_openai(**kwargs):
        calls["openai"].append(kwargs)
        return openai_capi.registration_event_id(kwargs["user_id"])

    def _schedule_meta(**kwargs):
        calls["meta"].append(kwargs)
        return kwargs.get("event_id") or "meta-evt"

    monkeypatch.setattr(openai_capi, "schedule_registration_completed", _schedule_openai)
    monkeypatch.setattr(meta_capi, "schedule_complete_registration", _schedule_meta)

    client = TestClient(app)
    return client, calls, monkeypatch


def _post(client, **overrides):
    body = {"token": "tok", "password": "secreta123"}
    body.update(overrides)
    return client.post("/auth/complete-signup", json=body)


def test_successful_signup_schedules_one_registration_completed(signup_client):
    client, calls, _ = signup_client
    r = _post(client, oai_oppref="oppref_abc", oai_obref="obref_xyz")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["openai_event_id"] == "signup_user-123"
    assert len(calls["openai"]) == 1
    sent = calls["openai"][0]
    assert sent["user_id"] == "user-123"
    assert sent["email"] == "nuevo@example.com"
    assert sent["oppref"] == "oppref_abc"
    assert sent["obref"] == "obref_xyz"
    assert len(calls["register"]) == 1


def test_cookie_fallback_for_oppref_and_obref(signup_client):
    client, calls, _ = signup_client
    client.cookies.set("__oppref", "op_cookie")
    client.cookies.set("__obref", "ob_cookie")
    r = _post(client)
    assert r.status_code == 200, r.text
    assert calls["openai"][0]["oppref"] == "op_cookie"
    assert calls["openai"][0]["obref"] == "ob_cookie"


def test_duplicate_email_does_not_schedule(signup_client):
    client, calls, monkeypatch = signup_client
    monkeypatch.setattr(auth_routes, "get_user_by_email", lambda db, email: object())
    r = _post(client)
    assert r.status_code == 400
    assert calls["openai"] == []
    assert calls["register"] == []


def test_invalid_or_expired_token_does_not_schedule(signup_client):
    client, calls, monkeypatch = signup_client

    def _bad(token):
        raise BadSignature("bad")

    monkeypatch.setattr(auth_routes, "load_signup_token", _bad)
    assert _post(client).status_code == 400

    def _expired(token):
        raise SignatureExpired("old")

    monkeypatch.setattr(auth_routes, "load_signup_token", _expired)
    assert _post(client).status_code == 400
    assert calls["openai"] == []


def test_weak_password_does_not_schedule(signup_client):
    client, calls, _ = signup_client
    r = _post(client, password="123")
    assert r.status_code == 400
    assert calls["openai"] == []


def test_register_failure_does_not_schedule(signup_client):
    client, calls, monkeypatch = signup_client

    def _fail(*a, **k):
        raise ValueError("no se pudo crear")

    monkeypatch.setattr(auth_routes, "register_user", _fail)
    r = _post(client)
    assert r.status_code == 400
    assert calls["openai"] == []


def test_retry_after_success_reuses_same_event_id(signup_client):
    client, calls, _ = signup_client
    first = _post(client).json()["openai_event_id"]
    second = _post(client).json()["openai_event_id"]
    assert first == second == "signup_user-123"
    # Dos envíos con el mismo id: OpenAI los deduplica (Pixel ID + evento + id).
    assert len(calls["openai"]) == 2


def test_openai_failure_never_breaks_signup(signup_client):
    client, calls, monkeypatch = signup_client
    import app.integrations.openai_capi as openai_capi

    def _boom(**kwargs):
        raise RuntimeError("openai caído")

    monkeypatch.setattr(openai_capi, "schedule_registration_completed", _boom)
    r = _post(client)
    assert r.status_code == 200
    assert r.json()["openai_event_id"] is None
    assert r.json()["access_token"]
