"""Job independiente de oportunidades de negocio."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from app.dashboard import geo_business_opportunities_service as svc


def test_public_payload_idle_without_cache():
    brand = SimpleNamespace(id="b1", geo_business_opportunities_cache=None)
    out = svc.public_payload(brand)
    assert out["status"] == "idle"
    assert out["running"] is False
    assert out["items"] == []


def test_public_payload_done_items():
    brand = SimpleNamespace(
        id="b1",
        geo_business_opportunities_cache={
            "status": "done",
            "updated_at": "2026-01-01T00:00:00+00:00",
            "items": [{"id": "opp_1", "evidence_url": "https://x.com", "title": "A"}],
            "meta": {"opportunities": 1},
            "warnings": [],
        },
    )
    out = svc.public_payload(brand)
    assert out["status"] == "done"
    assert len(out["items"]) == 1


def test_start_generate_marks_running(monkeypatch):
    brand = SimpleNamespace(id="brand-1", geo_business_opportunities_cache=None)
    db = MagicMock()
    started = {}

    def fake_save(db_, brand_, cache):
        brand_.geo_business_opportunities_cache = cache
        return cache

    def fake_thread(*args, **kwargs):
        class T:
            def start(self_inner):
                started["ok"] = True

        return T()

    monkeypatch.setattr(svc, "save_cache", fake_save)
    monkeypatch.setattr(svc.threading, "Thread", fake_thread)

    out = svc.start_generate(db, brand)
    assert started.get("ok")
    assert out["status"] == "running"
    assert out["running"] is True
