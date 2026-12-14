"""
Cache async para Authlib OAuth2: state en Postgres (tabla oauth_state_cache).

Si la migración no corrió en Render, hace fallback a memoria del proceso (un solo worker)
y loguea que hay que ejecutar: alembic upgrade head
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.auth.models import OAuthStateCache

logger = logging.getLogger(__name__)


def _missing_oauth_table(exc: BaseException | None, _seen: set[int] | None = None) -> bool:
    """Detecta relation oauth_state_cache does not exist (Postgres / SQLAlchemy)."""
    if exc is None:
        return False
    if _seen is None:
        _seen = set()
    eid = id(exc)
    if eid in _seen:
        return False
    _seen.add(eid)

    s = str(exc).lower()
    if "oauth_state_cache" in s and (
        "does not exist" in s or "undefinedtable" in s or "undefined_table" in s
    ):
        return True
    orig = getattr(exc, "orig", None)
    if orig is not None and _missing_oauth_table(orig, _seen):
        return True
    cause = getattr(exc, "__cause__", None)
    if cause is not None and _missing_oauth_table(cause, _seen):
        return True
    return False


def _fallback_to_memory_on_db_error(exc: BaseException) -> bool:
    """True solo si el fallo es tabla oauth_state_cache ausente (no otros errores SQL)."""
    return _missing_oauth_table(exc)


class DbOAuthCache:
    """Interfaz que espera authlib.integrations.starlette_client (get/set/delete async)."""

    expires_in_default = 3600

    def __init__(self) -> None:
        self._use_memory = False
        self._mem: dict[str, tuple[str, float]] = {}
        self._mem_lock = asyncio.Lock()

    async def _mem_get(self, key: str):
        async with self._mem_lock:
            now = time.time()
            k = str(key)
            if k not in self._mem:
                return None
            val, exp = self._mem[k]
            if exp < now:
                del self._mem[k]
                return None
            return val

    async def _mem_set(self, key, value, expires=None):
        async with self._mem_lock:
            sec = int(expires) if expires is not None else self.expires_in_default
            sec = max(60, min(sec, 7200))
            self._mem[str(key)] = (value, time.time() + sec)

    async def _mem_delete(self, key: str):
        async with self._mem_lock:
            self._mem.pop(str(key), None)

    def _db_get_sync(self, key: str):
        db: Session = SessionLocal()
        try:
            now = datetime.now(timezone.utc)
            k = str(key)
            row = db.query(OAuthStateCache).filter(OAuthStateCache.cache_key == k).first()
            if not row:
                return None
            if row.expires_at < now:
                db.delete(row)
                db.commit()
                return None
            return row.value
        finally:
            db.close()

    def _db_set_sync(self, key, value: str, expires):
        db = SessionLocal()
        try:
            now = datetime.now(timezone.utc)
            sec = int(expires) if expires is not None else self.expires_in_default
            exp = now + timedelta(seconds=max(60, min(sec, 7200)))
            k = str(key)
            row = db.query(OAuthStateCache).filter(OAuthStateCache.cache_key == k).first()
            if row:
                row.value = value
                row.expires_at = exp
            else:
                db.add(OAuthStateCache(cache_key=k, value=value, expires_at=exp))
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _db_delete_sync(self, key: str):
        db = SessionLocal()
        try:
            db.query(OAuthStateCache).filter(OAuthStateCache.cache_key == str(key)).delete()
            db.commit()
        finally:
            db.close()

    async def get(self, key):
        if self._use_memory:
            return await self._mem_get(key)
        try:
            return await asyncio.to_thread(self._db_get_sync, key)
        except ProgrammingError as e:
            if _fallback_to_memory_on_db_error(e):
                logger.warning(
                    "oauth_state_cache no existe en la base — usando memoria del proceso. "
                    "En Render Shell ejecutá: alembic upgrade head (o revisá que preDeployCommand lo corra)."
                )
                self._use_memory = True
                return await self._mem_get(key)
            raise
        except Exception as e:
            # Por si el error llega envuelto (poco habitual); no tragar otros fallos.
            if _fallback_to_memory_on_db_error(e):
                logger.warning(
                    "oauth_state_cache no disponible — fallback a memoria. alembic upgrade head"
                )
                self._use_memory = True
                return await self._mem_get(key)
            raise

    async def set(self, key, value, expires=None):
        if self._use_memory:
            await self._mem_set(key, value, expires)
            return
        try:
            await asyncio.to_thread(self._db_set_sync, key, value, expires)
        except ProgrammingError as e:
            if _fallback_to_memory_on_db_error(e):
                logger.warning(
                    "oauth_state_cache no existe — OAuth state en memoria. "
                    "Ejecutá: alembic upgrade head"
                )
                self._use_memory = True
                await self._mem_set(key, value, expires)
            else:
                raise
        except Exception as e:
            if _fallback_to_memory_on_db_error(e):
                self._use_memory = True
                await self._mem_set(key, value, expires)
            else:
                raise

    async def delete(self, key):
        if self._use_memory:
            await self._mem_delete(key)
            return
        try:
            await asyncio.to_thread(self._db_delete_sync, key)
        except ProgrammingError as e:
            if _fallback_to_memory_on_db_error(e):
                self._use_memory = True
                await self._mem_delete(key)
            else:
                raise
        except Exception as e:
            if _fallback_to_memory_on_db_error(e):
                self._use_memory = True
                await self._mem_delete(key)
            else:
                raise


oauth_db_cache = DbOAuthCache()
