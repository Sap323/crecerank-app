"""Prueba manual: una ciudad y un rubro. La cosecha del mes va en un tramo por día."""

from __future__ import annotations

import logging
import math
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, text

from app.corpus.catalog import primary_rubro_count, seed_catalog
from app.corpus.constants import CITIES, CREDITS_PER_PROMPT, PROVIDERS, RUNS_PER_PROVIDER, TEMPLATES
from app.corpus.database import CorpusBase, corpus_available, corpus_session, get_corpus_engine
from app.corpus.models import CorpusHarvest, CorpusManualRun, CorpusPrompt, CorpusTask
from app.corpus.window import in_flight_max, periodo_for

logger = logging.getLogger(__name__)

# Una tanda de 6 tareas suele cerrar entre 1 y 2,5 minutos.
WAVE_SECONDS_LOW = 60
WAVE_SECONDS_HIGH = 150
MONTH_DAYS = 30

_LOCK_KEY = 84120412
# Una corrida recién creada todavía no tomó el candado. No la des por muerta.
_GRACE = timedelta(seconds=20)

_table_ready = False
_table_guard = threading.Lock()


class ManualBusy(RuntimeError):
    pass


class ManualRejected(ValueError):
    pass


def estimate_scope(prompt_count: int) -> dict:
    tasks = prompt_count * len(PROVIDERS) * RUNS_PER_PROVIDER
    slots = max(1, in_flight_max())
    waves = (tasks + slots - 1) // slots if tasks else 0
    return {
        "prompts": prompt_count,
        "tasks": tasks,
        "credits": prompt_count * CREDITS_PER_PROMPT,
        "minutes_low": max(1, round(waves * WAVE_SECONDS_LOW / 60)) if waves else 0,
        "minutes_high": max(1, round(waves * WAVE_SECONDS_HIGH / 60)) if waves else 0,
    }


def month_estimate() -> dict:
    prompts = len(CITIES) * primary_rubro_count() * len(TEMPLATES)
    scope = estimate_scope(prompts)
    daily_prompts = max(1, math.ceil(prompts / MONTH_DAYS))
    daily = estimate_scope(daily_prompts)
    scope["cities"] = len(CITIES)
    scope["rubros"] = primary_rubro_count()
    scope["daily_credits"] = max(1, math.ceil(scope["credits"] / MONTH_DAYS))
    scope["daily_hours_low"] = max(1, math.ceil(daily["minutes_low"] / 60))
    scope["daily_hours_high"] = max(scope["daily_hours_low"], math.ceil(daily["minutes_high"] / 60))
    return scope


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def _ensure_table() -> None:
    global _table_ready
    if _table_ready:
        return
    with _table_guard:
        if _table_ready:
            return
        CorpusBase.metadata.create_all(
            get_corpus_engine(),
            tables=[CorpusManualRun.__table__],
        )
        _table_ready = True


def _relax(session) -> None:
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        session.execute(text("SELECT set_config('statement_timeout', '120000', true)"))


def worker_lock_held(session) -> bool:
    """True mientras el proceso de cosecha (noche o prueba) retiene el candado."""
    return _lock_held(session)


def _lock_held(session) -> bool:
    bind = session.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return False
    held = session.execute(
        text(
            "SELECT 1 FROM pg_locks "
            "WHERE locktype = 'advisory' AND classid = 0 AND objid = :key "
            "LIMIT 1"
        ),
        {"key": _LOCK_KEY},
    ).first()
    return held is not None


def _open_run(session) -> CorpusManualRun | None:
    return (
        session.query(CorpusManualRun)
        .filter(CorpusManualRun.status == "running")
        .order_by(CorpusManualRun.started_at.desc())
        .first()
    )


def _reconcile(session) -> tuple[CorpusManualRun | None, bool]:
    """Cierra una prueba cuyo proceso ya no existe. El candado lo retiene el hilo vivo."""
    locked = _lock_held(session)
    row = _open_run(session)
    if row is None:
        return None, locked
    started = _aware(row.started_at) or _now()
    if not locked and _now() - started > _GRACE:
        row.status = "failed"
        row.error = "La prueba se detuvo. Puedes empezar de nuevo."
        row.finished_at = _now()
        session.commit()
        return None, False
    return row, locked


def _cell_counts(session, city_slug: str, rubro_slug: str) -> tuple[int, int]:
    harvest = (
        session.query(CorpusHarvest).filter(CorpusHarvest.periodo == periodo_for()).one_or_none()
    )
    if harvest is None:
        return 0, 0
    rows = (
        session.query(CorpusTask.status, func.count(CorpusTask.id))
        .join(CorpusPrompt, CorpusPrompt.id == CorpusTask.prompt_id)
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusPrompt.city_slug == city_slug,
            CorpusPrompt.rubro_slug == rubro_slug,
        )
        .group_by(CorpusTask.status)
        .all()
    )
    by_status = {status: int(count) for status, count in rows}
    total = sum(by_status.values())
    return by_status.get("done", 0), total


def _harvest_busy(session) -> bool:
    """Hay tareas pendientes o ya enviadas. Un candado sin esto es un resto del pool."""
    harvest = (
        session.query(CorpusHarvest).filter(CorpusHarvest.periodo == periodo_for()).one_or_none()
    )
    if harvest is None:
        return False
    return (
        session.query(CorpusTask.id)
        .filter(
            CorpusTask.harvest_id == harvest.id,
            CorpusTask.status.in_(("pending", "submitted")),
        )
        .first()
        is not None
    )


def _remaining_seconds(session, row: CorpusManualRun) -> int:
    done, total = _cell_counts(session, row.city_slug, row.rubro_slug)
    if total:
        left = max(0, total - done)
        if left == 0:
            return 0
        slots = max(1, in_flight_max())
        waves = (left + slots - 1) // slots
        return waves * ((WAVE_SECONDS_LOW + WAVE_SECONDS_HIGH) // 2)
    started = _aware(row.started_at) or _now()
    elapsed = max(0, int((_now() - started).total_seconds()))
    return max(0, int(row.estimate_seconds or 0) - elapsed)


def _catalog() -> dict:
    trial = estimate_scope(len(TEMPLATES))
    return {
        "trial": trial,
        "month": month_estimate(),
        "cities": [
            {"slug": slug, "name": name, "country": country}
            for slug, name, country, _sort in CITIES
        ],
    }


def manual_view() -> dict:
    view = {
        "running": False,
        "city": "",
        "rubro": "",
        "error": "",
        "started_at": None,
        "remaining_seconds": None,
        "tasks_done": 0,
        "tasks_total": 0,
        **_catalog(),
    }
    if not corpus_available():
        return view
    try:
        _ensure_table()
    except Exception:
        logger.exception("corpus manual no pudo preparar la tabla")
        return view
    session = corpus_session()
    try:
        row, locked = _reconcile(session)
        if row is None and locked and _harvest_busy(session):
            view["running"] = True
            return view
        if row is not None:
            done, total = _cell_counts(session, row.city_slug, row.rubro_slug)
            started = _aware(row.started_at)
            view.update(
                running=True,
                city=row.city_slug,
                rubro=row.rubro_slug,
                started_at=started.isoformat() if started else None,
                remaining_seconds=_remaining_seconds(session, row),
                tasks_done=done,
                tasks_total=total,
            )
            return view
        last = (
            session.query(CorpusManualRun).order_by(CorpusManualRun.started_at.desc()).first()
        )
        finished = _aware(last.finished_at) if last is not None else None
        if last is not None and last.error and finished and _now() - finished < timedelta(minutes=10):
            view["error"] = last.error
    except Exception:
        logger.exception("corpus manual no pudo leer el estado")
    finally:
        session.close()
    return view


def _prepare_cell(city_slug: str, rubro_slug: str) -> None:
    from app.corpus.harvest import ensure_cell
    from app.corpus.models import CorpusRubro

    session = corpus_session()
    try:
        _relax(session)
        seed_catalog(session)
        rubro = session.get(CorpusRubro, rubro_slug)
        prompts = (
            session.query(CorpusPrompt)
            .filter(CorpusPrompt.city_slug == city_slug, CorpusPrompt.rubro_slug == rubro_slug)
            .count()
        )
        if rubro is None or prompts == 0:
            raise ManualRejected("Esa ciudad o ese rubro no está en el catálogo")
        ensure_cell(session, periodo_for(), city_slug, rubro_slug)
    finally:
        session.close()


def _still_running(run_id: str) -> bool:
    session = corpus_session()
    try:
        row = session.get(CorpusManualRun, run_id)
        return row is not None and row.status == "running"
    finally:
        session.close()


def _close_run(run_id: str, status: str, error: str = "") -> None:
    session = corpus_session()
    try:
        row = session.get(CorpusManualRun, run_id)
        if row is None or row.status != "running":
            return
        row.status = status
        row.error = error or None
        row.finished_at = _now()
        session.commit()
    finally:
        session.close()


def _run(run_id: str, city_slug: str, rubro_slug: str) -> None:
    from app.corpus.harvest import harvest_tick
    from app.corpus.worker import _acquire_lock, _release_lock

    if not _acquire_lock():
        _close_run(run_id, "failed", "Ya hay una cosecha en curso. Espera a que termine.")
        return
    status = "done"
    error = ""
    try:
        _prepare_cell(city_slug, rubro_slug)
        cell = f"{city_slug}|{rubro_slug}"
        deadline = time.monotonic() + 20 * 60
        while time.monotonic() < deadline:
            if not _still_running(run_id):
                status = "cancelled"
                break
            outcome = harvest_tick(force=True, only_cells=[cell])
            logger.info("corpus manual tick=%s cell=%s", outcome, cell)
            if outcome in ("done", "stopped"):
                break
            time.sleep(5 if outcome == "working" else 15)
    except Exception:
        logger.exception("corpus manual falló")
        status = "failed"
        error = "La prueba se detuvo antes de medir. Inténtalo de nuevo."
    finally:
        _release_lock()
        if status != "cancelled":
            _close_run(run_id, status, error)


def cancel_manual() -> dict:
    """Corta la prueba en curso. El hilo lo nota en el próximo ciclo y suelta el candado."""
    if not corpus_available():
        raise ManualRejected("El corpus no está conectado")
    _ensure_table()
    session = corpus_session()
    try:
        rows = session.query(CorpusManualRun).filter(CorpusManualRun.status == "running").all()
        for row in rows:
            row.status = "cancelled"
            row.error = "Prueba cancelada."
            row.finished_at = _now()
        session.commit()
    finally:
        session.close()
    return manual_view()


def start_manual(city_slug: str, rubro_slug: str) -> dict:
    if not corpus_available():
        raise ManualRejected("El corpus no está conectado")
    city_slug = (city_slug or "").strip()
    rubro_slug = (rubro_slug or "").strip()
    if city_slug not in {slug for slug, *_rest in CITIES}:
        raise ManualRejected("Elige una ciudad del catálogo")
    if not rubro_slug:
        raise ManualRejected("Elige un rubro")
    _ensure_table()
    estimate = estimate_scope(len(TEMPLATES))["minutes_high"] * 60
    session = corpus_session()
    try:
        row, locked = _reconcile(session)
        if row is not None or (locked and _harvest_busy(session)):
            raise ManualBusy()
        run = CorpusManualRun(
            city_slug=city_slug,
            rubro_slug=rubro_slug,
            status="running",
            estimate_seconds=estimate,
            started_at=_now(),
        )
        session.add(run)
        session.commit()
        run_id = run.id
    finally:
        session.close()
    threading.Thread(
        target=_run,
        args=(run_id, city_slug, rubro_slug),
        daemon=True,
    ).start()
    return {"started": True, **manual_view()}
