"""
Admin testing: ejecutar el mismo prompt N veces contra un LLM y país elegidos.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.dashboard.admin_bulk_prompt_test import (
    ADMIN_BULK_PROVIDERS,
    _iter_normalized_sources,
    build_admin_testing_async_payload,
)
from app.dashboard.cloro_api import CloroPoolTimeout, run_queries_concurrent
from app.prompt_limits import clamp_analysis_prompt_text, prompt_text_validation_error

logger = logging.getLogger(__name__)

REPEAT_PROMPT_MAX_RUNS = 100
_JOB_TTL_SEC = 3600
_JOBS_MAX_STORED = 80

_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


def _purge_old_jobs() -> None:
    now = time.time()
    stale = [jid for jid, j in _jobs.items() if now - float(j.get("_ts", now)) > _JOB_TTL_SEC]
    for jid in stale:
        _jobs.pop(jid, None)


def _public_job_view(job: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def _parse_iso_dt(value: Any):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        s = str(value).replace("Z", "+00:00")
        return datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def _repeat_jobs_dir() -> Path:
    raw = (os.getenv("ADMIN_REPEAT_PROMPT_JOBS_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "data" / "admin_repeat_prompt_jobs"


def _job_list_row_from_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    prompt = str(data.get("prompt") or "")
    return {
        "job_id": data.get("job_id"),
        "status": data.get("status"),
        "country_iso": data.get("country_iso"),
        "provider": data.get("provider"),
        "run_count": data.get("run_count"),
        "created_at": data.get("created_at"),
        "finished_at": data.get("finished_at"),
        "error": data.get("error"),
        "preview_prompt": prompt[:120],
    }


def _save_job_db(job: Dict[str, Any]) -> None:
    from app.database import SessionLocal
    from app.dashboard.models import AdminRepeatPromptJob

    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    payload = _public_job_view(job)
    db = SessionLocal()
    try:
        row = db.get(AdminRepeatPromptJob, jid)
        if row is None:
            row = AdminRepeatPromptJob(job_id=jid, data=payload)
            db.add(row)
        else:
            row.data = payload
        row.status = str(payload.get("status") or "queued")
        row.country_iso = str(payload.get("country_iso") or "US")[:2]
        row.provider = str(payload.get("provider") or "")[:24] or None
        row.run_count = payload.get("run_count")
        row.created_at = _parse_iso_dt(payload.get("created_at"))
        row.finished_at = _parse_iso_dt(payload.get("finished_at"))
        db.commit()
        _trim_db_jobs(db)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _trim_db_jobs(db) -> None:
    from app.dashboard.models import AdminRepeatPromptJob

    rows = (
        db.query(AdminRepeatPromptJob.job_id)
        .order_by(
            AdminRepeatPromptJob.finished_at.desc().nullslast(),
            AdminRepeatPromptJob.created_at.desc().nullslast(),
        )
        .offset(_JOBS_MAX_STORED)
        .all()
    )
    stale_ids = [r[0] for r in rows]
    if stale_ids:
        db.query(AdminRepeatPromptJob).filter(AdminRepeatPromptJob.job_id.in_(stale_ids)).delete(
            synchronize_session=False
        )
        db.commit()


def _load_job_db(job_id: str) -> Optional[Dict[str, Any]]:
    from app.database import SessionLocal
    from app.dashboard.models import AdminRepeatPromptJob

    jid = (job_id or "").strip()
    if not jid:
        return None
    db = SessionLocal()
    try:
        row = db.get(AdminRepeatPromptJob, jid)
        if not row or not isinstance(row.data, dict):
            return None
        return dict(row.data)
    finally:
        db.close()


def _list_jobs_db(*, limit: int) -> List[Dict[str, Any]]:
    from app.database import SessionLocal
    from app.dashboard.models import AdminRepeatPromptJob

    db = SessionLocal()
    try:
        rows = (
            db.query(AdminRepeatPromptJob)
            .order_by(
                AdminRepeatPromptJob.finished_at.desc().nullslast(),
                AdminRepeatPromptJob.created_at.desc().nullslast(),
            )
            .limit(max(1, min(limit, 100)))
            .all()
        )
        out: List[Dict[str, Any]] = []
        for row in rows:
            if isinstance(row.data, dict):
                out.append(_job_list_row_from_payload(row.data))
        return out
    finally:
        db.close()


def _trim_persisted_jobs(root: Path) -> None:
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[_JOBS_MAX_STORED:]:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _persist_job(job: Dict[str, Any]) -> None:
    jid = (job.get("job_id") or "").strip()
    if not jid:
        return
    try:
        _save_job_db(job)
    except Exception:
        logger.warning("No se pudo persistir admin repeat prompt job %s en DB", jid[:8], exc_info=True)
    if job.get("status") not in ("completed", "failed"):
        return
    try:
        root = _repeat_jobs_dir()
        root.mkdir(parents=True, exist_ok=True)
        payload = _public_job_view(job)
        (root / f"{jid}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=0),
            encoding="utf-8",
        )
        _trim_persisted_jobs(root)
    except Exception:
        logger.warning("No se pudo persistir admin repeat prompt job %s en disco", jid[:8], exc_info=True)


def _load_persisted_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    if not jid:
        return None
    path = _repeat_jobs_dir() / f"{jid}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        logger.warning("No se pudo leer admin repeat prompt job %s", jid[:8], exc_info=True)
        return None


def _list_jobs_from_files(*, limit: int) -> List[Dict[str, Any]]:
    root = _repeat_jobs_dir()
    if not root.is_dir():
        return []
    files = sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: List[Dict[str, Any]] = []
    for path in files[: max(1, min(limit, 100))]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        row = _job_list_row_from_payload({**data, "job_id": data.get("job_id") or path.stem})
        out.append(row)
    return out


def list_repeat_prompt_jobs(*, limit: int = 40) -> List[Dict[str, Any]]:
    cap = max(1, min(limit, 100))
    merged: Dict[str, Dict[str, Any]] = {}

    for row in _list_jobs_from_files(limit=cap):
        jid = row.get("job_id")
        if jid:
            merged[jid] = row

    try:
        for row in _list_jobs_db(limit=cap):
            jid = row.get("job_id")
            if jid:
                merged[jid] = row
    except Exception:
        logger.warning("No se pudo listar admin repeat prompt jobs desde DB", exc_info=True)

    with _jobs_lock:
        for job in _jobs.values():
            payload = _public_job_view(job)
            jid = payload.get("job_id")
            if jid:
                merged[jid] = _job_list_row_from_payload(payload)

    def _sort_key(row: Dict[str, Any]) -> float:
        for field in ("finished_at", "created_at"):
            dt = _parse_iso_dt(row.get(field))
            if dt:
                return dt.timestamp()
        return 0.0

    rows = sorted(merged.values(), key=_sort_key, reverse=True)
    return rows[:cap]


def validate_repeat_prompt_request(
    country_iso: str,
    prompt: str,
    provider: str,
    run_count: int,
) -> Tuple[str, str, str, int]:
    cc = (country_iso or "").strip().upper()
    if len(cc) != 2 or not cc.isalpha():
        raise ValueError("country_iso debe ser un código ISO de 2 letras (ej. AR, MX).")
    text = clamp_analysis_prompt_text(prompt)
    err = prompt_text_validation_error(text, line_index_1based=1)
    if err:
        raise ValueError(err)
    prov = (provider or "").strip().lower()
    if prov not in ADMIN_BULK_PROVIDERS:
        allowed = ", ".join(ADMIN_BULK_PROVIDERS)
        raise ValueError(f"provider inválido. Opciones: {allowed}.")
    try:
        runs = int(run_count)
    except (TypeError, ValueError):
        runs = 0
    if runs < 1 or runs > REPEAT_PROMPT_MAX_RUNS:
        raise ValueError(f"run_count debe estar entre 1 y {REPEAT_PROMPT_MAX_RUNS}.")
    return cc, text, prov, runs


def _result_row(
    *,
    run_index: int,
    provider: str,
    country_iso: str,
    prompt: str,
    res: Dict[str, Any],
) -> Dict[str, Any]:
    sources = _iter_normalized_sources(res.get("sources") or [])
    source_urls = [s.get("url") or "" for s in sources if s.get("url")]
    return {
        "run_index": run_index,
        "provider": provider,
        "country_iso": country_iso,
        "prompt": prompt,
        "success": bool(res.get("success")),
        "error": res.get("error"),
        "text": res.get("text") or "",
        "source_count": len(source_urls),
        "source_urls": source_urls,
        "cloro_task_id": res.get("cloro_task_id"),
    }


def _execute_repeat_job(
    country_iso: str,
    prompt: str,
    provider: str,
    run_count: int,
    *,
    job_id: str,
) -> Dict[str, Any]:
    if not (os.getenv("CLORO_API_KEY") or "").strip():
        raise RuntimeError("CLORO_API_KEY no configurada.")

    tasks: List[Tuple[str, str, str, int]] = [
        ("p1", prompt, provider, run_index) for run_index in range(1, run_count + 1)
    ]
    scan_id = f"admin-repeat-prompt:{job_id}"
    try:
        deadline_sec = float(os.getenv("ADMIN_BULK_CLORO_DEADLINE_SEC", "7200"))
    except (TypeError, ValueError):
        deadline_sec = 7200.0
    deadline = time.monotonic() + max(300.0, deadline_sec)

    t0 = time.monotonic()
    cloro_results = run_queries_concurrent(
        country_iso,
        tasks,
        scan_id=scan_id,
        scan_source="admin_repeat_prompt_test",
        deadline_monotonic=deadline,
        db=None,
        payload_builder=build_admin_testing_async_payload,
        track_activity=False,
    )
    elapsed_sec = round(time.monotonic() - t0, 1)

    runs: List[Dict[str, Any]] = []
    success_count = 0
    for _pid, _ptext, prov, run_index, res in cloro_results:
        row = _result_row(
            run_index=run_index,
            provider=prov,
            country_iso=country_iso,
            prompt=prompt,
            res=res if isinstance(res, dict) else {},
        )
        if row["success"]:
            success_count += 1
        runs.append(row)
    runs.sort(key=lambda r: int(r.get("run_index") or 0))

    return {
        "runs": runs,
        "stats": {
            "run_count": run_count,
            "success_count": success_count,
            "failed_count": run_count - success_count,
            "elapsed_sec": elapsed_sec,
            "provider": provider,
            "country_iso": country_iso,
        },
    }


def start_repeat_prompt_job(
    country_iso: str,
    prompt: str,
    provider: str,
    run_count: int,
) -> Dict[str, Any]:
    cc, text, prov, runs = validate_repeat_prompt_request(country_iso, prompt, provider, run_count)
    job_id = str(uuid.uuid4())
    job: Dict[str, Any] = {
        "job_id": job_id,
        "status": "queued",
        "country_iso": cc,
        "provider": prov,
        "prompt": text,
        "run_count": runs,
        "task_count": runs,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "started_at": None,
        "finished_at": None,
        "error": None,
        "summary": None,
        "_ts": time.time(),
    }
    with _jobs_lock:
        _purge_old_jobs()
        _jobs[job_id] = job
    _persist_job(job)

    def _run() -> None:
        with _jobs_lock:
            j = _jobs.get(job_id)
            if not j:
                return
            j["status"] = "running"
            j["started_at"] = datetime.now(timezone.utc).isoformat()
            _persist_job(j)
        try:
            summary = _execute_repeat_job(cc, text, prov, runs, job_id=job_id)
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j:
                    j["status"] = "completed"
                    j["summary"] = summary
                    j["finished_at"] = datetime.now(timezone.utc).isoformat()
                    j["_ts"] = time.time()
                    _persist_job(j)
        except CloroPoolTimeout as e:
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j:
                    j["status"] = "failed"
                    j["error"] = str(e)
                    j["finished_at"] = datetime.now(timezone.utc).isoformat()
                    j["_ts"] = time.time()
                    _persist_job(j)
        except Exception as e:
            logger.exception("Admin repeat prompt job %s failed", job_id)
            with _jobs_lock:
                j = _jobs.get(job_id)
                if j:
                    j["status"] = "failed"
                    j["error"] = str(e)
                    j["finished_at"] = datetime.now(timezone.utc).isoformat()
                    j["_ts"] = time.time()
                    _persist_job(j)

    threading.Thread(target=_run, daemon=True, name=f"admin-repeat-prompt-{job_id[:8]}").start()
    return _public_job_view(job)


def get_repeat_prompt_job(job_id: str) -> Optional[Dict[str, Any]]:
    jid = (job_id or "").strip()
    with _jobs_lock:
        _purge_old_jobs()
        job = _jobs.get(jid)
        if job:
            return _public_job_view(job)
    try:
        data = _load_job_db(jid)
        if data:
            return data
    except Exception:
        logger.warning("No se pudo cargar admin repeat prompt job %s desde DB", jid[:8], exc_info=True)
    return _load_persisted_job(jid)
