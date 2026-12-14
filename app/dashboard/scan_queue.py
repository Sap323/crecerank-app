"""
Cola global de análisis: como mucho un scan en execution_status=running a la vez.
Los nuevos scans quedan en queued hasta que el worker los toma.

Complementos previstos: mayor stagger entre requests a Cloro (CLORO_STAGGER_SEC);
reintentos con backoff ante HTTP 429 en el cliente Cloro.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import and_, case, func, or_

from app.database import SessionLocal
from app.auth.models import User
from app.setup.models import Brand
from app.dashboard.models import Scan

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()


def _start_daemon_timer(interval: float, fn) -> None:
    """threading.Timer no acepta daemon= en Python 3.9."""
    t = threading.Timer(interval, fn)
    t.daemon = True
    t.start()


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def scan_pending_clause():
    """Scans que aún esperan resultado (cola, ejecutando Cloro o cerrando fuentes), incl. legacy sin status."""
    return or_(
        Scan.execution_status.in_(("queued", "running", "finalizing")),
        Scan.execution_status.is_(None),
    )


def _scan_blocks_queue_clause():
    """Un scan ocupa el worker global mientras corre Cloro o mientras precarga fuentes/citas."""
    return Scan.execution_status.in_(("running", "finalizing"))


def order_active_scans_query(q):
    """Prioriza running/finalizing sobre queued; luego más reciente por started_at."""
    return q.order_by(
        case((_scan_blocks_queue_clause(), 0), else_=1),
        Scan.started_at.desc(),
    )


def _auto_reconcile_disabled() -> bool:
    return os.getenv("SCAN_QUEUE_AUTO_RECONCILE", "").strip().lower() in ("0", "false", "no", "off")


def _auto_reconcile_min_queued() -> int:
    try:
        return max(2, int(os.getenv("SCAN_QUEUE_AUTO_RECONCILE_MIN_QUEUED", "2")))
    except ValueError:
        return 2


def _auto_reconcile_wait_hours() -> float:
    try:
        return max(0.25, float(os.getenv("SCAN_QUEUE_AUTO_RECONCILE_WAIT_HOURS", "1")))
    except ValueError:
        return 1.0


def _auto_reconcile_interval_sec() -> float:
    try:
        return max(60.0, float(os.getenv("SCAN_QUEUE_AUTO_RECONCILE_INTERVAL_SEC", "900")))
    except ValueError:
        return 900.0


def _auto_reconcile_aggressive_abandon_minutes() -> int:
    try:
        return max(10, int(os.getenv("SCAN_QUEUE_AUTO_RECONCILE_ABANDON_MINUTES", "60")))
    except ValueError:
        return 60


def _queued_wait_cutoff() -> datetime:
    return _now_utc() - timedelta(hours=_auto_reconcile_wait_hours())


def scan_queue_stall_detected(db) -> bool:
    """Varios en cola (queued) llevan >1h y el worker está libre o bloqueado demasiado tiempo."""
    wait_cutoff = _queued_wait_cutoff()
    min_q = _auto_reconcile_min_queued()

    stale_queued_n = (
        db.query(Scan)
        .filter(
            Scan.execution_status == "queued",
            Scan.finished_at.is_(None),
            Scan.started_at.isnot(None),
            Scan.started_at <= wait_cutoff,
        )
        .count()
    )
    if stale_queued_n < min_q:
        return False

    blocking_n = (
        db.query(Scan)
        .filter(_scan_blocks_queue_clause(), Scan.finished_at.is_(None))
        .count()
    )
    if blocking_n == 0:
        return True

    old_blocker_n = (
        db.query(Scan)
        .filter(
            _scan_blocks_queue_clause(),
            Scan.finished_at.is_(None),
            or_(
                and_(Scan.run_started_at.isnot(None), Scan.run_started_at <= wait_cutoff),
                and_(Scan.run_started_at.is_(None), Scan.started_at <= wait_cutoff),
            ),
        )
        .count()
    )
    return old_blocker_n > 0


def _unstick_queued_ready_times(db, wait_cutoff: datetime) -> int:
    """Scans queued con queue_ready_at futuro pero encolados hace rato: permitir salida ya."""
    rows = (
        db.query(Scan)
        .filter(
            Scan.execution_status == "queued",
            Scan.finished_at.is_(None),
            Scan.started_at.isnot(None),
            Scan.started_at <= wait_cutoff,
            Scan.queue_ready_at.isnot(None),
            Scan.queue_ready_at > _now_utc(),
        )
        .all()
    )
    if not rows:
        return 0
    now = _now_utc()
    for scan in rows:
        scan.queue_ready_at = now
    db.commit()
    return len(rows)


def reconcile_stalled_scan_queue(db, *, aggressive_abandon: bool = False) -> Dict[str, int]:
    """
    Marca colgados como fallidos, desbloquea queue_ready_at vencidos por tiempo y deja listo try_start.
    """
    from app.dashboard.run_scan import abandon_stale_blocking_scans_global

    wait_cutoff = _queued_wait_cutoff()
    abandon_kw: Dict[str, Any] = {}
    if aggressive_abandon:
        abandon_kw["max_age_minutes"] = _auto_reconcile_aggressive_abandon_minutes()
    n_abandon = abandon_stale_blocking_scans_global(db, **abandon_kw)
    n_unstick = _unstick_queued_ready_times(db, wait_cutoff)
    return {"stale_abandoned_count": n_abandon, "queue_ready_unstuck_count": n_unstick}


def maybe_auto_reconcile_stalled_queue() -> bool:
    """
    Si la cola lleva atascada (varios queued >1h sin avance), reconcilia y reintenta arrancar.
    """
    if _auto_reconcile_disabled():
        return False

    db = SessionLocal()
    try:
        if not scan_queue_stall_detected(db):
            return False
        stats = reconcile_stalled_scan_queue(db, aggressive_abandon=True)
        logger.warning(
            "Cola atascada: reconciliación automática (abandonados=%s, queue_ready desbloqueados=%s)",
            stats.get("stale_abandoned_count", 0),
            stats.get("queue_ready_unstuck_count", 0),
        )
    except Exception:
        logger.exception("maybe_auto_reconcile_stalled_queue")
        try:
            db.rollback()
        except Exception:
            pass
        return False
    finally:
        db.close()

    try_start_next_queued_scan()
    return True


_AUTO_RECONCILE_LOOP_STARTED = False
_AUTO_RECONCILE_LOOP_LOCK = threading.Lock()


def _auto_reconcile_loop_once() -> None:
    try:
        maybe_auto_reconcile_stalled_queue()
    except Exception:
        logger.exception("scan_queue auto-reconcile loop")


def start_scan_queue_auto_reconcile_loop() -> None:
    """Hilo daemon: revisa cola atascada cada SCAN_QUEUE_AUTO_RECONCILE_INTERVAL_SEC (default 15 min)."""
    global _AUTO_RECONCILE_LOOP_STARTED
    if _auto_reconcile_disabled():
        return
    with _AUTO_RECONCILE_LOOP_LOCK:
        if _AUTO_RECONCILE_LOOP_STARTED:
            return
        _AUTO_RECONCILE_LOOP_STARTED = True

    interval = _auto_reconcile_interval_sec()

    def _tick() -> None:
        _auto_reconcile_loop_once()
        if not _auto_reconcile_disabled():
            _start_daemon_timer(interval, _tick)

    _start_daemon_timer(interval, _tick)
    logger.info(
        "Cola de análisis: reconciliación automática cada %.0fs (umbral %.1fh, mín. %d en espera)",
        interval,
        _auto_reconcile_wait_hours(),
        _auto_reconcile_min_queued(),
    )


def try_start_next_queued_scan() -> None:
    """
    Si no hay scan running, toma el siguiente queued con queue_ready_at vencido o NULL
    y arranca run_scan_background_task en un thread.
    """
    try:
        from app.dashboard.run_scan import abandon_stale_blocking_scans_global

        _dbc = SessionLocal()
        try:
            abandon_stale_blocking_scans_global(_dbc)
        finally:
            _dbc.close()
    except Exception:
        logger.exception("abandon_stale_blocking_scans_global antes de avanzar cola")

    to_start: Optional[Tuple[str, Optional[str]]] = None
    with _LOCK:
        db = SessionLocal()
        try:
            running_n = (
                db.query(Scan)
                .filter(
                    _scan_blocks_queue_clause(),
                    Scan.finished_at.is_(None),
                )
                .count()
            )
            if running_n >= 1:
                return

            now = _now_utc()
            q = (
                db.query(Scan)
                .filter(Scan.execution_status == "queued")
                .filter(or_(Scan.queue_ready_at.is_(None), Scan.queue_ready_at <= now))
                .order_by(
                    func.coalesce(Scan.queue_ready_at, Scan.started_at).asc(),
                    Scan.started_at.asc(),
                )
            )
            bind = db.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                next_scan = q.with_for_update(skip_locked=True).first()
            else:
                next_scan = q.first()
            if not next_scan:
                return

            brand = db.query(Brand).filter(Brand.id == next_scan.brand_id).first()
            owner = (
                db.query(User).filter(User.id == brand.user_id).first() if brand else None
            )
            email = (owner.email or "").strip() if owner and owner.email else None

            next_scan.execution_status = "running"
            next_scan.run_started_at = now
            sid = next_scan.id
            db.commit()
            to_start = (sid, email or None)
        except Exception:
            logger.exception("try_start_next_queued_scan: error al reclamar scan")
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            db.close()

    if to_start:
        sid, email = to_start
        from app.dashboard.run_scan import run_scan_background_task

        t = threading.Thread(
            target=run_scan_background_task,
            args=(sid, email),
            daemon=True,
            name=f"scan-worker-{sid[:8]}",
        )
        t.start()
    else:
        schedule_queue_wakeup_if_stalled()


def schedule_queue_wakeup_if_stalled() -> None:
    """Si hay queued con queue_ready_at futuro y nadie running, Timer para reintentar."""
    db = SessionLocal()
    try:
        if (
            db.query(Scan)
            .filter(_scan_blocks_queue_clause(), Scan.finished_at.is_(None))
            .count()
            > 0
        ):
            return
        row = (
            db.query(Scan.queue_ready_at)
            .filter(
                Scan.execution_status == "queued",
                Scan.queue_ready_at.isnot(None),
                Scan.queue_ready_at > _now_utc(),
            )
            .order_by(Scan.queue_ready_at.asc())
            .first()
        )
        if not row or row[0] is None:
            return
        delay = (row[0] - _now_utc()).total_seconds()
        delay = max(0.5, min(delay + 0.05, 86400.0))
    except Exception:
        logger.exception("schedule_queue_wakeup_if_stalled")
        return
    finally:
        db.close()

    def _fire() -> None:
        try_start_next_queued_scan()

    _start_daemon_timer(delay, _fire)


def resume_orphaned_fast_scans() -> None:
    """Si uvicorn recargó a mitad de un fast_scan, termina competidores/fuentes con lo ya persistido."""
    from app.dashboard.fast_scan_persist import list_orphaned_fast_scan_ids
    from app.dashboard.run_scan import complete_orphaned_fast_scan

    db = SessionLocal()
    try:
        ids = list_orphaned_fast_scan_ids(db)
    except Exception:
        logger.exception("list_orphaned_fast_scan_ids")
        return
    finally:
        db.close()
    for sid in ids:
        logger.info("Reanudando fast_scan huérfano scan=%s", sid)
        t = threading.Thread(
            target=complete_orphaned_fast_scan,
            args=(sid,),
            daemon=True,
            name=f"resume-fast-{sid[:8]}",
        )
        t.start()


def resume_scan_queue_after_startup() -> None:
    try:
        resume_orphaned_fast_scans()
        maybe_auto_reconcile_stalled_queue()
        try_start_next_queued_scan()
        start_scan_queue_auto_reconcile_loop()
    except Exception:
        logger.exception("resume_scan_queue_after_startup")
