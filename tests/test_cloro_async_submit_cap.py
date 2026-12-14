"""Cloro async: submit cap, rate-limit detection, batch retry."""
from __future__ import annotations

from unittest.mock import patch

from app.dashboard.cloro_async import (
    cloro_async_submit_max,
    is_cloro_concurrency_or_rate_limit,
    run_queries_concurrent_async,
    submit_async_batch_with_retry,
)


def test_submit_max_defaults_under_org_cap(monkeypatch):
    monkeypatch.delenv("CLORO_ASYNC_SUBMIT_MAX", raising=False)
    monkeypatch.setenv("CLORO_ORG_CONCURRENCY_MAX", "20")
    assert cloro_async_submit_max() == 15


def test_submit_max_cannot_exceed_org(monkeypatch):
    monkeypatch.setenv("CLORO_ORG_CONCURRENCY_MAX", "10")
    monkeypatch.setenv("CLORO_ASYNC_SUBMIT_MAX", "15")
    assert cloro_async_submit_max() == 10


def test_rate_limit_detection():
    assert is_cloro_concurrency_or_rate_limit(http_status=429, message="")
    assert is_cloro_concurrency_or_rate_limit(http_status=503, message="")
    assert is_cloro_concurrency_or_rate_limit(message="Concurrency limit exceeded")
    assert not is_cloro_concurrency_or_rate_limit(http_status=400, message="bad request")


def test_submit_batch_retries_on_429(monkeypatch):
    monkeypatch.setenv("CLORO_ASYNC_SUBMIT_ATTEMPTS", "3")
    calls = {"n": 0}

    def fake_submit(items):
        calls["n"] += 1
        if calls["n"] < 3:
            return {
                "ok": False,
                "http_status": 429,
                "error": "HTTP 429",
                "error_body": "rate limit",
                "results": [],
            }
        return {
            "ok": True,
            "success": True,
            "http_status": 200,
            "summary": {"succeeded": len(items), "failed": 0},
            "results": [
                {"success": True, "task": {"id": f"t{i}", "status": "QUEUED"}}
                for i in range(len(items))
            ],
        }

    with patch("app.dashboard.cloro_async.submit_async_batch", side_effect=fake_submit), patch(
        "app.dashboard.cloro_async.time.sleep", return_value=None
    ):
        out = submit_async_batch_with_retry([{"a": 1}, {"a": 2}])
    assert out.get("ok") is True
    assert calls["n"] == 3


def test_async_sliding_window_never_submits_over_cap(monkeypatch):
    monkeypatch.setenv("CLORO_ASYNC_SUBMIT_MAX", "2")
    monkeypatch.setenv("CLORO_ASYNC_SUBMIT_ATTEMPTS", "1")

    submitted_sizes: list[int] = []
    task_ids = {"n": 0}

    def fake_submit(items):
        submitted_sizes.append(len(items))
        results = []
        for _ in items:
            task_ids["n"] += 1
            tid = f"task-{task_ids['n']}"
            results.append({"success": True, "task": {"id": tid, "status": "QUEUED"}})
        return {
            "ok": True,
            "http_status": 200,
            "summary": {"succeeded": len(items), "failed": 0},
            "results": results,
        }

    def fake_get(task_id):
        return (
            {
                "task": {"id": task_id, "status": "COMPLETED"},
                "response": {"text": f"ok-{task_id}", "sources": []},
            },
            None,
        )

    tasks = [(f"p{i}", f"prompt {i} long enough", "chatgpt", 1) for i in range(5)]
    with patch("app.dashboard.cloro_async.submit_async_batch", side_effect=fake_submit), patch(
        "app.dashboard.cloro_async.submit_async_batch_with_retry",
        side_effect=lambda items, **kw: fake_submit(items),
    ), patch("app.dashboard.cloro_async.get_async_task", side_effect=fake_get), patch(
        "app.dashboard.cloro_async.fetch_org_async_status", return_value={"ok": True}
    ), patch("app.dashboard.cloro_async.time.sleep", return_value=None), patch(
        "app.dashboard.cloro_async.normalize_async_task_response",
        side_effect=lambda prov, prompt, body, **kw: {
            "provider": prov,
            "prompt": prompt,
            "success": True,
            "text": "ok",
            "sources": [],
        },
    ):
        out = run_queries_concurrent_async(
            "ES",
            tasks,
            scan_id="test-scan",
            track_activity=False,
        )

    assert len(out) == 5
    assert submitted_sizes
    assert max(submitted_sizes) <= 2
    assert all(r[4].get("success") for r in out)
