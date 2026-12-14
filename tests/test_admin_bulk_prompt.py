from datetime import datetime, timezone

from app.dashboard.admin_bulk_prompt_test import (
    JOB_TYPE,
    _ORPHAN_JOB_ERROR,
    _is_bulk_job,
    _resolve_stale_job,
)


def test_is_bulk_job_excludes_brand_overlap():
    assert _is_bulk_job({"job_type": "brand_overlap"}) is False
    assert _is_bulk_job({"job_type": JOB_TYPE}) is True
    assert _is_bulk_job({}) is True


def test_resolve_stale_bulk_job_marks_orphan_running_as_failed():
    job = {
        "job_id": "00000000-0000-0000-0000-000000000201",
        "job_type": JOB_TYPE,
        "status": "running",
        "started_at": "2020-01-01T00:00:00+00:00",
        "heartbeat_at": "2020-01-01T00:00:00+00:00",
        "created_at": "2020-01-01T00:00:00+00:00",
    }
    resolved = _resolve_stale_job(job)
    assert resolved["status"] == "failed"
    assert resolved["error"] == _ORPHAN_JOB_ERROR
    assert resolved.get("finished_at")


def test_resolve_stale_bulk_job_keeps_running_with_fresh_heartbeat():
    job = {
        "job_id": "00000000-0000-0000-0000-000000000202",
        "job_type": JOB_TYPE,
        "status": "running",
        "heartbeat_at": datetime.now(timezone.utc).isoformat(),
    }
    resolved = _resolve_stale_job(job)
    assert resolved["status"] == "running"


def test_resolve_stale_bulk_job_ignores_brand_overlap():
    job = {
        "job_id": "00000000-0000-0000-0000-000000000203",
        "job_type": "brand_overlap",
        "status": "running",
        "heartbeat_at": "2020-01-01T00:00:00+00:00",
    }
    resolved = _resolve_stale_job(job)
    assert resolved["status"] == "running"
