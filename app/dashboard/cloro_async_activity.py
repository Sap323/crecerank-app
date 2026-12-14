"""
Estado en vivo de tareas Cloro async por scan (memoria + scan.summary['cloro_async']).
Panel admin: Actividad y análisis.
"""
from __future__ import annotations

import logging
import threading
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import nulls_last
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.auth.models import User
from app.dashboard.cloro_async import cloro_transport_mode_label, cloro_use_async, fetch_org_async_status
from app.dashboard.models import Scan
from app.setup.models import Brand

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_live: Dict[str, Dict[str, Any]] = {}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _counts_from_tasks(tasks: List[Dict[str, Any]]) -> Dict[str, int]:
    c = Counter((t.get("status") or "UNKNOWN").upper() for t in tasks)
    total = len(tasks)
    terminal = sum(
        c.get(s, 0) for s in ("COMPLETED", "FAILED", "SUBMIT_FAILED", "POLL_ERROR", "TASK_TIMEOUT")
    )
    return {
        "total": total,
        "queued": c.get("QUEUED", 0),
        "processing": c.get("PROCESSING", 0),
        "completed": c.get("COMPLETED", 0),
        "failed": c.get("FAILED", 0)
        + c.get("SUBMIT_FAILED", 0)
        + c.get("POLL_ERROR", 0)
        + c.get("TASK_TIMEOUT", 0),
        "pending_submit": c.get("PENDING_SUBMIT", 0),
        "terminal": terminal,
    }


def init_scan_activity(
    scan_id: str,
    tasks: List[Dict[str, Any]],
    *,
    priority: int,
    scan_source: Optional[str],
) -> None:
    snap = {
        "scan_id": scan_id,
        "mode": "async",
        "priority": priority,
        "scan_source": scan_source,
        "started_at": _utc_now_iso(),
        "updated_at": _utc_now_iso(),
        "finished": False,
        "tasks": tasks,
        "counts": _counts_from_tasks(tasks),
        "org_queue": None,
    }
    with _lock:
        _live[scan_id] = snap


def update_scan_activity_from_poll(
    scan_id: str,
    tasks: List[Dict[str, Any]],
    *,
    org_queue: Optional[Dict[str, Any]] = None,
    finished: bool = False,
) -> None:
    with _lock:
        snap = _live.get(scan_id)
        if not snap:
            snap = {"scan_id": scan_id, "mode": "async", "tasks": []}
        snap["tasks"] = tasks
        snap["counts"] = _counts_from_tasks(tasks)
        snap["updated_at"] = _utc_now_iso()
        snap["finished"] = finished
        if org_queue is not None:
            snap["org_queue"] = org_queue
        _live[scan_id] = snap


def clear_scan_activity(scan_id: str) -> None:
    with _lock:
        _live.pop(scan_id, None)


def get_live_snapshot(scan_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        s = _live.get(scan_id)
        return dict(s) if s else None


def snapshot_for_persist(scan_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        s = _live.get(scan_id)
        if not s:
            return None
        out = dict(s)
        out["tasks"] = [
            {k: v for k, v in t.items() if not str(k).startswith("_")}
            for t in (s.get("tasks") or [])
        ]
        return out


def merge_summary_preserving_cloro_async(old_summary: Optional[dict], new_summary: dict) -> dict:
    """Al recomputar scan.summary no borrar snapshots de Actividad (cloro_async, phase_timings)."""
    from app.dashboard.scan_phase_timings import merge_summary_preserving_activity_snapshots

    return merge_summary_preserving_activity_snapshots(old_summary, new_summary)


def persist_scan_activity(db: Session, scan_id: str) -> None:
    snap = snapshot_for_persist(scan_id)
    if not snap:
        return
    scan = db.query(Scan).filter(Scan.id == scan_id).first()
    if not scan:
        return
    sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    sm["cloro_async"] = snap
    scan.summary = sm
    flag_modified(scan, "summary")
    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("persist cloro_async scan=%s", scan_id)


def build_admin_cloro_async_payload(db: Session) -> Dict[str, Any]:
    org = fetch_org_async_status()
    use_async = cloro_use_async()

    with _lock:
        live_scans = {k: dict(v) for k, v in _live.items()}

    running_rows = (
        db.query(Scan, Brand, User)
        .join(Brand, Scan.brand_id == Brand.id)
        .join(User, Brand.user_id == User.id)
        .filter(
            Scan.execution_status.in_(("running", "finalizing")),
            Scan.finished_at.is_(None),
        )
        .order_by(nulls_last(Scan.run_started_at.desc()), Scan.started_at.desc())
        .limit(20)
        .all()
    )

    active: List[Dict[str, Any]] = []
    seen_ids = set()

    for scan, brand, owner in running_rows:
        sid = scan.id
        seen_ids.add(sid)
        sm = scan.summary if isinstance(scan.summary, dict) else {}
        stored = sm.get("cloro_async") if isinstance(sm.get("cloro_async"), dict) else None
        live = live_scans.get(sid) or stored
        if not live and not use_async:
            continue
        url = (getattr(scan, "brand_url_at_scan", None) or brand.url or "").strip()
        active.append(
            {
                "scan_id": sid,
                "owner_email": owner.email,
                "brand_url": url[:300] if url else None,
                "execution_status": getattr(scan, "execution_status", None),
                "run_started_at": scan.run_started_at.isoformat() if scan.run_started_at else None,
                "live_in_memory": sid in live_scans,
                "cloro_async": live,
            }
        )

    for sid, live in live_scans.items():
        if sid in seen_ids:
            continue
        scan = db.query(Scan).filter(Scan.id == sid).first()
        owner_email = None
        brand_url = None
        if scan:
            brand = db.query(Brand).filter(Brand.id == scan.brand_id).first()
            if brand:
                owner = db.query(User).filter(User.id == brand.user_id).first()
                owner_email = owner.email if owner else None
                brand_url = (getattr(scan, "brand_url_at_scan", None) or brand.url or "")[:300]
        active.append(
            {
                "scan_id": sid,
                "owner_email": owner_email,
                "brand_url": brand_url,
                "execution_status": getattr(scan, "execution_status", None) if scan else None,
                "run_started_at": scan.run_started_at.isoformat() if scan and scan.run_started_at else None,
                "live_in_memory": True,
                "cloro_async": live,
            }
        )

    # Recent finished with cloro_async snapshot (last 5)
    recent_finished = (
        db.query(Scan)
        .filter(Scan.finished_at.isnot(None))
        .order_by(Scan.finished_at.desc())
        .limit(30)
        .all()
    )
    history: List[Dict[str, Any]] = []
    for scan in recent_finished:
        sm = scan.summary if isinstance(scan.summary, dict) else {}
        ca = sm.get("cloro_async")
        if not isinstance(ca, dict):
            continue
        history.append({"scan_id": scan.id, "finished_at": scan.finished_at.isoformat() if scan.finished_at else None, "cloro_async": ca})
        if len(history) >= 5:
            break

    org_alerts: List[str] = []
    if org.get("ok"):
        try:
            q = int(org.get("queuedTasks") or 0)
            if q > 100:
                org_alerts.append(f"Cola org alta: {q} tareas en espera en Cloro.")
        except (TypeError, ValueError):
            pass
        conc = org.get("concurrency")
        if isinstance(conc, dict):
            try:
                used = int(conc.get("used") or 0)
                mx = int(conc.get("max") or 0)
                if mx > 0 and used / mx >= 0.85:
                    org_alerts.append(f"Concurrencia Cloro al {used}/{mx} (≥85%).")
            except (TypeError, ValueError, ZeroDivisionError):
                pass

    return {
        "as_of": _utc_now_iso(),
        "cloro_use_async": use_async,
        "cloro_transport_mode": cloro_transport_mode_label(),
        "org_queue": org,
        "org_alerts": org_alerts,
        "active_scans": active,
        "recent_async_history": history,
        "notice": (
            "Cloro en modo sync (CLORO_USE_ASYNC=0). Con CLORO_API_KEY, el default es async batch + polling."
            if not use_async
            else "Análisis activos: batch async en Cloro + polling hasta COMPLETED/FAILED."
        ),
    }
