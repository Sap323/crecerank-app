"""
Ejecuta `alembic upgrade head` al arrancar el proceso, salvo SKIP_STARTUP_MIGRATIONS.

En producción (Render) lo normal es desactivarlo y migrar solo en preDeploy para no
repetir el mismo upgrade al levantar uvicorn (ahorra tiempo y pico de RAM).

Desactivar: SKIP_STARTUP_MIGRATIONS=1 (ver render.yaml)
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parent.parent


def run_startup_migrations() -> None:
    if os.getenv("SKIP_STARTUP_MIGRATIONS", "").strip().lower() in ("1", "true", "yes", "on"):
        logger.info("SKIP_STARTUP_MIGRATIONS set — skipping Alembic at startup")
        return
    if not (os.getenv("DATABASE_URL") or "").strip():
        logger.info("DATABASE_URL unset — skipping startup migrations")
        return

    ini = _ROOT / "alembic.ini"
    if not ini.is_file():
        logger.warning("alembic.ini not found at %s — skip startup migrations", ini)
        return

    root_str = str(_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

    from alembic.config import Config
    from alembic import command

    logger.info("Running Alembic upgrade head at startup (repo root=%s)...", root_str)
    cfg = Config(str(ini))

    db_url = (os.getenv("DATABASE_URL") or "").strip()
    try:
        if db_url.startswith(("postgres://", "postgresql://", "postgresql+")):
            # Con varios workers (WEB_CONCURRENCY>1) cada proceso corre el upgrade al arrancar;
            # el advisory lock serializa para que no compitan por el DDL/tabla alembic_version.
            from sqlalchemy import create_engine, text

            engine = create_engine(db_url, pool_pre_ping=True)
            try:
                with engine.connect() as conn:
                    conn.execute(text("SELECT pg_advisory_lock(913355)"))
                    try:
                        command.upgrade(cfg, "head")
                    finally:
                        conn.execute(text("SELECT pg_advisory_unlock(913355)"))
            finally:
                engine.dispose()
        else:
            command.upgrade(cfg, "head")
    finally:
        # alembic/env.py corre fileConfig(alembic.ini) que baja el root logger a WARNING;
        # sin esto, los logger.info de la app (timings de requests, etc.) desaparecen tras migrar.
        logging.getLogger().setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    logger.info("Alembic at startup: OK (head)")
