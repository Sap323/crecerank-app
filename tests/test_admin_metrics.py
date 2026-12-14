"""Rango, retención y acceso admin de las métricas de Actividad."""
from datetime import date, datetime, timezone

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.dashboard.admin_metrics import (
    _empty_marketing,
    build_retention,
    own_ahrefs_target,
    refresh_ahrefs_snapshot,
    resolve_range,
)
from app.dashboard.ahrefs_client import parse_ahrefs_domain_snapshot
from app.dashboard import admin_metrics_routes as routes
from app.cron_routes import router as cron_router
from app.database import get_db


def test_resolve_range_windows():
    today = date(2026, 10, 5)
    month = resolve_range("30d", today=today)
    assert month["range"] == "30d"
    assert month["start"] == date(2026, 9, 6)
    assert month["end"] == today

    week = resolve_range("7d", today=today)
    assert week["start"] == date(2026, 9, 29)
    assert week["end"] == today

    assert resolve_range("yesterday", today=today)["start"] == date(2026, 10, 4)
    assert resolve_range("today", today=today)["start"] == today
    assert resolve_range("nope", today=today)["range"] == "30d"


def test_retention_counts_manual_return_windows():
    result = build_retention(
        [{"email": "A@b.com", "signup_day": "2026-09-01"}],
        {"a@b.com": {"2026-09-08"}},
        "2026-10-05",
    )
    assert result["week1_returned"] == 1
    assert result["week1_eligible"] == 1
    assert result["week2_returned"] == 0
    assert result["week2_eligible"] == 1
    assert result["rows"][0]["size"] == 1
    assert result["rows"][0]["week1_complete"] is True


def test_empty_marketing_includes_ga4_sources():
    payload = _empty_marketing()
    assert payload["ga4_sources"] == []
    assert payload["ga4_channels"] == []
    assert "sessions" in payload["ga4"]


def test_require_admin_rejects_non_admin(monkeypatch):
    monkeypatch.setattr(routes, "is_platform_admin", lambda user: False)
    with pytest.raises(HTTPException) as exc:
        routes._require_admin(real=object())
    assert exc.value.status_code == 403


def test_metrics_route_returns_loader_payload(monkeypatch):
    monkeypatch.setattr(
        routes,
        "load_metrics",
        lambda db, range_key: {"range": range_key, "kpis": {"new_users": 3}},
    )
    mini = FastAPI()
    mini.include_router(routes.router, prefix="/admin")

    def _db():
        yield object()

    mini.dependency_overrides[routes._require_admin] = lambda: None
    mini.dependency_overrides[routes.get_db] = _db
    response = TestClient(mini).get("/admin/activity/metrics?range=7d")
    assert response.status_code == 200
    body = response.json()
    assert body["range"] == "7d"
    assert body["kpis"]["new_users"] == 3


def test_parse_ahrefs_domain_snapshot():
    parsed = parse_ahrefs_domain_snapshot(
        {"domain_rating": {"domain_rating": 31.4, "ahrefs_rank": 1200}},
        {"metrics": {"org_keywords": 5.2, "org_traffic": 188}},
    )
    assert parsed == {
        "domain_rating": 31.4,
        "ahrefs_rank": 1200,
        "org_keywords": 5,
        "org_traffic": 188,
    }
    assert parse_ahrefs_domain_snapshot({}, {"metrics": {}}) is None


def test_own_ahrefs_target_strips_url(monkeypatch):
    monkeypatch.setenv("AHREFS_TARGET", "https://www.crecerank.com/path")
    assert own_ahrefs_target() == "crecerank.com"


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows


class FakeDB:
    def __init__(self, ran_at):
        self.ran_at = ran_at
        self.sql = []
        self.commits = 0

    def execute(self, statement, params=None):
        sql = str(statement)
        self.sql.append(sql)
        if "FROM dashboard.sync_log" in sql and sql.strip().upper().startswith("SELECT"):
            if self.ran_at is None:
                return _Rows([])
            return _Rows([{"ran_at": self.ran_at}])
        return _Rows([])

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


def test_refresh_skips_when_last_attempt_is_recent(monkeypatch):
    called = {"n": 0}

    def _fetch(*_args, **_kwargs):
        called["n"] += 1
        return {"domain_rating": 1, "ahrefs_rank": None, "org_keywords": 1, "org_traffic": 1}

    monkeypatch.setattr("app.dashboard.ahrefs_client.fetch_domain_snapshot", _fetch)
    monkeypatch.setattr("app.dashboard.ahrefs_client.ahrefs_api_configured", lambda: True)
    db = FakeDB(datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc))
    result = refresh_ahrefs_snapshot(db, now=datetime(2026, 11, 25, 18, 0, tzinfo=timezone.utc))
    assert result["skipped"] is True
    assert called["n"] == 0
    assert db.commits == 0


def test_refresh_writes_snapshot_when_stale(monkeypatch):
    monkeypatch.setattr("app.dashboard.ahrefs_client.ahrefs_api_configured", lambda: True)
    monkeypatch.setattr(
        "app.dashboard.ahrefs_client.fetch_domain_snapshot",
        lambda target, on_date, timeout_s=12.0: {
            "domain_rating": 32.0,
            "ahrefs_rank": 900,
            "org_keywords": 6,
            "org_traffic": 200,
        },
    )
    db = FakeDB(datetime(2026, 10, 16, 9, 46, tzinfo=timezone.utc))
    result = refresh_ahrefs_snapshot(db, now=datetime(2026, 11, 25, 18, 0, tzinfo=timezone.utc))
    assert result["ok"] is True
    assert result["skipped"] is False
    assert result["org_keywords"] == 6
    assert any("INSERT INTO dashboard.ahrefs_metrics" in sql for sql in db.sql)
    assert db.commits == 2


def test_cron_ahrefs_snapshot_requires_secret(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "sek")
    monkeypatch.setattr(
        "app.dashboard.admin_metrics.refresh_ahrefs_snapshot",
        lambda db, force=False, now=None: {"ok": True, "forced": force},
    )
    mini = FastAPI()
    mini.include_router(cron_router, prefix="/internal/cron")

    def _db():
        yield object()

    mini.dependency_overrides[get_db] = _db
    client = TestClient(mini)
    denied = client.post("/internal/cron/ahrefs-snapshot")
    assert denied.status_code == 403
    allowed = client.post("/internal/cron/ahrefs-snapshot", headers={"X-Cron-Secret": "sek"})
    assert allowed.status_code == 200
    assert allowed.json()["forced"] is True
