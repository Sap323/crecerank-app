"""Worker de cosecha. No importa run_scan ni entra en la cola global."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

logger = logging.getLogger(__name__)

_SLEEP = {
    "outside": 900,
    "day_done": 900,
    "done": 900,
    "stopped": 900,
    "paused": 20,
    "floor_wait": 15,
    "working": 5,
    "error": 30,
}


def _upgrade() -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "corpus_alembic.ini"))
    command.upgrade(cfg, "head")


def _sleep_for(outcome: str) -> int:
    return _SLEEP.get(outcome, 30)


_LOCK_CONN = None
_LOCK_KEY = 84120412


def _acquire_lock() -> bool:
    """Un solo proceso cosecha a la vez. En sqlite (tests) no hay candado."""
    global _LOCK_CONN
    from sqlalchemy import text

    from app.corpus.database import get_corpus_engine

    engine = get_corpus_engine()
    if engine.dialect.name != "postgresql":
        return True
    conn = engine.connect()
    got = conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": _LOCK_KEY}).scalar()
    if not got:
        conn.close()
        return False
    _LOCK_CONN = conn
    return True


def _release_lock() -> None:
    """Suelta el candado antes de devolver la conexión al pool.

    close() no corta la sesión de Postgres, y el candado advisory sobrevive
    al rollback. Si no se libera, la pantalla sigue diciendo que hay una
    cosecha en curso.
    """
    global _LOCK_CONN
    conn = _LOCK_CONN
    _LOCK_CONN = None
    if conn is None:
        return
    try:
        from sqlalchemy import text

        while conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _LOCK_KEY}).scalar():
            pass
    except Exception:
        logger.exception("corpus no pudo soltar el candado")
    finally:
        conn.close()


def _prepare() -> bool:
    from app.corpus.database import assert_corpus_is_separate, corpus_available, corpus_session

    if not corpus_available():
        logger.warning("CORPUS_DATABASE_URL vacía. La cosecha no arranca.")
        return False
    assert_corpus_is_separate()
    _upgrade()
    from app.corpus.catalog import seed_catalog

    session = corpus_session()
    try:
        added = seed_catalog(session)
        logger.info("corpus catalogo listo prompts_nuevos=%s", added)
    finally:
        session.close()
    return True


def _tick_until(deadline: float | None) -> None:
    from app.corpus.harvest import harvest_tick

    while True:
        outcome = "error"
        try:
            outcome = harvest_tick()
            logger.info("corpus harvest tick=%s", outcome)
        except Exception:
            logger.exception("corpus harvest tick falló")
            outcome = "error"
        if outcome in ("outside", "day_done", "done", "stopped"):
            return
        pause = _sleep_for(outcome)
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            pause = min(pause, remaining)
        time.sleep(pause)


def main(seconds: int | None = None) -> None:
    os.environ["CORPUS_PROCESS"] = "worker"
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(levelname)s %(name)s: %(message)s",
    )
    from app.corpus.database import corpus_available

    if not corpus_available():
        logger.warning("CORPUS_DATABASE_URL vacía. La cosecha no arranca.")
        if seconds is None:
            while True:
                time.sleep(3600)
        return
    if not _acquire_lock():
        logger.info("corpus ya corre en otro proceso")
        return
    try:
        if not _prepare():
            if seconds is None:
                while True:
                    time.sleep(3600)
            return
        deadline = None if seconds is None else time.monotonic() + max(1, seconds)
        if seconds is None:
            while True:
                _tick_until(None)
                time.sleep(_sleep_for("outside"))
        else:
            _tick_until(deadline)
    finally:
        _release_lock()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--for", dest="seconds", type=int, default=0)
    args = parser.parse_args()
    main(seconds=args.seconds or None)
