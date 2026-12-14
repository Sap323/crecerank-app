"""Timeouts Cloro async: pared admin + timeout por tarea PROCESSING."""
from app.dashboard.cloro_async import (
    cloro_async_task_timeout_seconds,
    maybe_mark_processing_timeout,
)
from app.dashboard.run_scan import (
    _scan_max_runtime_minutes_int,
    _stale_abandon_running_minutes_effective,
)


def test_scan_max_runtime_admin_higher_than_base(monkeypatch):
    monkeypatch.setenv("SCAN_MAX_RUNTIME_MINUTES", "120")
    monkeypatch.setenv("SCAN_MAX_RUNTIME_MINUTES_ADMIN", "240")
    assert _scan_max_runtime_minutes_int(for_admin=False) == 120
    assert _scan_max_runtime_minutes_int(for_admin=True) == 240


def test_scan_max_runtime_admin_never_below_base(monkeypatch):
    monkeypatch.setenv("SCAN_MAX_RUNTIME_MINUTES", "180")
    monkeypatch.setenv("SCAN_MAX_RUNTIME_MINUTES_ADMIN", "120")
    assert _scan_max_runtime_minutes_int(for_admin=True) == 180


def test_stale_abandon_uses_admin_cap(monkeypatch):
    monkeypatch.setenv("SCAN_MAX_RUNTIME_MINUTES", "120")
    monkeypatch.setenv("SCAN_MAX_RUNTIME_MINUTES_ADMIN", "240")
    monkeypatch.setenv("SCAN_STALE_ABANDON_AFTER_MINUTES", "20")
    assert _stale_abandon_running_minutes_effective() == 240 + 15


def test_task_timeout_seconds_default(monkeypatch):
    monkeypatch.delenv("CLORO_ASYNC_TASK_TIMEOUT_MINUTES", raising=False)
    assert cloro_async_task_timeout_seconds() == 12 * 60


def test_maybe_mark_processing_timeout_starts_clock():
    meta = {"status": "PROCESSING"}
    assert maybe_mark_processing_timeout(meta, now=100.0, timeout_sec=60.0) is False
    assert meta["_processing_since"] == 100.0
    assert meta["status"] == "PROCESSING"


def test_maybe_mark_processing_timeout_expires():
    meta = {"status": "PROCESSING", "_processing_since": 0.0}
    assert maybe_mark_processing_timeout(meta, now=120.0, timeout_sec=60.0) is True
    assert meta["status"] == "TASK_TIMEOUT"
    assert meta["error"] == "processing_timeout"
    assert meta.get("_completed_at")


def test_maybe_mark_processing_timeout_ignores_queued():
    meta = {"status": "QUEUED"}
    assert maybe_mark_processing_timeout(meta, now=999.0, timeout_sec=1.0) is False
    assert meta["status"] == "QUEUED"
