"""Skip Ahrefs on trial auto-scans after the first completed analysis per brand."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from app.dashboard.ahrefs_client import should_skip_ahrefs_for_trial_auto_scan
from app.dashboard.daily_auto_scan import DAILY_CRON_SOURCE
from app.plans import PLAN_INICIAL, PLAN_PRUEBA


def _brand(user_id="u1"):
    return SimpleNamespace(id="brand-1", user_id=user_id)


def _scan(source=DAILY_CRON_SOURCE, scan_id="scan-2"):
    return SimpleNamespace(id=scan_id, source=source)


def test_skip_false_for_manual_scan():
    db = MagicMock()
    assert (
        should_skip_ahrefs_for_trial_auto_scan(db, _brand(), _scan(source="manual"))
        is False
    )


def test_skip_false_for_paid_plan(monkeypatch):
    db = MagicMock()
    owner = SimpleNamespace(id="u1", email="paid@example.com", plan=PLAN_INICIAL, trial_ends_at=None)
    db.query.return_value.filter.return_value.first.return_value = owner
    # count_prior not reached if plan not prueba — still safe
    assert should_skip_ahrefs_for_trial_auto_scan(db, _brand(), _scan()) is False


def test_skip_false_on_first_auto_trial(monkeypatch):
    from datetime import datetime, timedelta, timezone

    db = MagicMock()
    owner = SimpleNamespace(
        id="u1",
        email="trial@example.com",
        plan=PLAN_PRUEBA,
        trial_ends_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.query.return_value.filter.return_value.first.return_value = owner

    monkeypatch.setattr(
        "app.dashboard.ahrefs_client.count_prior_completed_scans",
        lambda *_a, **_k: 0,
    )
    assert should_skip_ahrefs_for_trial_auto_scan(db, _brand(), _scan()) is False


def test_skip_true_on_second_auto_trial(monkeypatch):
    from datetime import datetime, timedelta, timezone

    db = MagicMock()
    owner = SimpleNamespace(
        id="u1",
        email="trial@example.com",
        plan=PLAN_PRUEBA,
        trial_ends_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.query.return_value.filter.return_value.first.return_value = owner

    monkeypatch.setattr(
        "app.dashboard.ahrefs_client.count_prior_completed_scans",
        lambda *_a, **_k: 1,
    )
    assert should_skip_ahrefs_for_trial_auto_scan(db, _brand(), _scan()) is True


def test_skip_true_on_third_auto_trial(monkeypatch):
    from datetime import datetime, timedelta, timezone

    db = MagicMock()
    owner = SimpleNamespace(
        id="u1",
        email="trial@example.com",
        plan=PLAN_PRUEBA,
        trial_ends_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.query.return_value.filter.return_value.first.return_value = owner

    monkeypatch.setattr(
        "app.dashboard.ahrefs_client.count_prior_completed_scans",
        lambda *_a, **_k: 2,
    )
    assert should_skip_ahrefs_for_trial_auto_scan(db, _brand(), _scan()) is True
