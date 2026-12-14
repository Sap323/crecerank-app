"""Conexión al Postgres del corpus. No usa el engine de CreceRank."""

from __future__ import annotations

import os
from typing import Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db_url import normalize_database_url, with_render_ssl

CorpusBase = declarative_base()

_engine: Optional[Engine] = None
_session_factory = None


def corpus_url_raw() -> str:
    return (os.getenv("CORPUS_DATABASE_URL") or "").strip()


def corpus_available() -> bool:
    return bool(corpus_url_raw())


def prepare_corpus_url() -> str:
    raw = corpus_url_raw()
    if not raw:
        raise RuntimeError("CORPUS_DATABASE_URL no está definida")
    url = normalize_database_url(raw)
    if url.startswith("sqlite"):
        return url
    return with_render_ssl(url)


def main_database_url() -> str:
    raw = (os.getenv("DATABASE_URL") or "").strip()
    if not raw:
        return ""
    url = normalize_database_url(raw)
    if url.startswith("sqlite"):
        return url
    return with_render_ssl(url)


def assert_corpus_is_separate() -> None:
    corpus = prepare_corpus_url()
    main = main_database_url()
    if main and corpus == main:
        raise RuntimeError(
            "CORPUS_DATABASE_URL tiene que ser una base distinta de DATABASE_URL"
        )


def reset_corpus_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_corpus_engine() -> Engine:
    global _engine
    if _engine is not None:
        return _engine
    url = prepare_corpus_url()
    worker = (os.getenv("CORPUS_PROCESS") or "").strip() == "worker"
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs["poolclass"] = StaticPool
    elif worker:
        kwargs["pool_size"] = 4
        kwargs["max_overflow"] = 2
    else:
        kwargs["pool_size"] = 2
        kwargs["max_overflow"] = 0
        kwargs["connect_args"] = {"options": "-c statement_timeout=2000"}
    _engine = create_engine(url, **kwargs)
    return _engine


def corpus_session():
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            autocommit=False, autoflush=False, bind=get_corpus_engine()
        )
    return _session_factory()
