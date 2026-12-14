"""API cliente del digest GEO en Accionables: latest / generate / run, sin mail."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.access import require_active_trial_or_paid
from app.dashboard.geo_digest_user_routes import router
from app.database import get_db


def _client(user=None) -> TestClient:
    actor = user or SimpleNamespace(id="u1", email="owner@acme.com", plan="pro")
    app = FastAPI()
    app.include_router(router, prefix="/dashboard")
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[require_active_trial_or_paid] = lambda: actor
    return TestClient(app)


def test_latest_empty_when_no_run():
    brand = SimpleNamespace(id="brand-1")
    with patch("app.dashboard.geo_digest_user_routes.get_active_brand", return_value=brand), patch(
        "app.dashboard.geo_digest_user_routes.svc.latest_run", return_value=None
    ):
        r = _client().get("/dashboard/geo-digest")
    assert r.status_code == 200
    assert r.json() == {"run": None}


def test_latest_strips_email_fields():
    brand = SimpleNamespace(id="brand-1")
    raw = {
        "id": "digest-1",
        "status": "done",
        "email_subject": "Hola",
        "email_to": "a@b.com",
        "email_subjects": {"technical": {"subject": "x"}},
        "cost_summary": {"dfseo_usd": 1},
        "recipient": {"is_trial": False},
        "sections": {"ugc": {"items": []}, "email_subjects": {"technical": {}}},
        "items": {"technical": [{"id": "t1", "include_in_email": True}]},
    }
    with patch("app.dashboard.geo_digest_user_routes.get_active_brand", return_value=brand), patch(
        "app.dashboard.geo_digest_user_routes.svc.latest_run", return_value=raw
    ):
        r = _client().get("/dashboard/geo-digest")
    assert r.status_code == 200
    run = r.json()["run"]
    assert run["id"] == "digest-1"
    assert "email_subject" not in run
    assert "email_subjects" not in run
    assert "recipient" not in run
    assert "include_in_email" not in run["items"]["technical"][0]


def test_generate_starts_without_auto_send():
    brand = SimpleNamespace(id="brand-1")
    started = {"id": "digest-2", "status": "running", "running": True, "items": {}, "sections": {}}
    with patch("app.dashboard.geo_digest_user_routes.get_active_brand", return_value=brand), patch(
        "app.dashboard.geo_digest_user_routes.svc.start_generate", return_value=started
    ) as start:
        r = _client().post("/dashboard/geo-digest/generate")
    assert r.status_code == 200
    assert r.json()["id"] == "digest-2"
    assert r.json()["running"] is True
    kwargs = start.call_args.kwargs
    assert kwargs["auto_send"] is False
    assert "skip_directories" not in kwargs
    assert kwargs["admin_user_id"] == "u1"


def test_generate_conflict_returns_400():
    brand = SimpleNamespace(id="brand-1")
    with patch("app.dashboard.geo_digest_user_routes.get_active_brand", return_value=brand), patch(
        "app.dashboard.geo_digest_user_routes.svc.start_generate", side_effect=ValueError("Hay una generación en curso")
    ):
        r = _client().post("/dashboard/geo-digest/generate")
    assert r.status_code == 400
    assert "curso" in r.json()["detail"]


def test_missing_brand_returns_404():
    with patch("app.dashboard.geo_digest_user_routes.get_active_brand", return_value=None):
        r = _client().get("/dashboard/geo-digest")
    assert r.status_code == 404
