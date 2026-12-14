"""Lecturas de solo consulta sobre la base de CreceRank.

Sirven para pausar la cosecha y para no bajar del piso de créditos.
Si fallan, la cosecha no envía tareas nuevas en ese tick.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.corpus.database import main_database_url

logger = logging.getLogger(__name__)

_engine: Optional[Engine] = None


def _reader() -> Optional[Engine]:
    global _engine
    url = main_database_url()
    if not url:
        return None
    if _engine is None:
        _engine = create_engine(url, pool_pre_ping=True, pool_size=1, max_overflow=0)
    return _engine


def client_scan_active() -> Optional[bool]:
    engine = _reader()
    if engine is None:
        return None
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT 1 FROM scans "
                    "WHERE execution_status IN ('queued', 'running', 'finalizing') "
                    "LIMIT 1"
                )
            ).first()
        return row is not None
    except Exception:
        logger.warning("corpus: no se pudo leer la cola de scans", exc_info=True)
        return None


def customer_credits_since(start: datetime) -> Optional[float]:
    engine = _reader()
    if engine is None:
        return None
    dialect = engine.dialect.name
    if dialect != "postgresql":
        return None
    try:
        with engine.connect() as conn:
            value = conn.execute(
                text(
                    """
                    SELECT COALESCE(SUM(
                        COALESCE(
                            NULLIF(summary->'api_costs'->'cloro'->>'credits_reported_sum', '')::double precision,
                            NULLIF(summary->'api_costs'->'cloro'->>'credits_for_usd_estimate', '')::double precision,
                            0
                        )
                    ), 0)
                    FROM scans
                    WHERE started_at >= :start
                    """
                ),
                {"start": start},
            ).scalar()
        return float(value or 0)
    except Exception:
        logger.warning("corpus: no se pudo sumar créditos de clientes", exc_info=True)
        return None


def reset_reader() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None
    os.environ.pop("CORPUS_READER_READY", None)
