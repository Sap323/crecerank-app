"""Tests para snapshot de memoria en auditoría."""
import os

from app.audit.memory import (
    is_memory_pressure,
    merge_memory_into_detail,
    memory_limit_mb,
    memory_snapshot,
)


def test_memory_limit_mb_default(monkeypatch):
    monkeypatch.delenv("MEMORY_LIMIT_MB", raising=False)
    assert memory_limit_mb() == 2048


def test_memory_limit_mb_env(monkeypatch):
    monkeypatch.setenv("MEMORY_LIMIT_MB", "512")
    assert memory_limit_mb() == 512


def test_merge_memory_into_detail():
    out = merge_memory_into_detail({"brand_id": "x"})
    assert out["brand_id"] == "x"
    assert "memory_limit_mb" in out


def test_is_memory_pressure():
    assert is_memory_pressure({"memory_pct": 90}) is True
    assert is_memory_pressure({"memory_pct": 89}) is False


def test_memory_snapshot_has_limit():
    snap = memory_snapshot()
    assert snap["memory_limit_mb"] >= 128
