"""
JWT de acceso para la SPA cuando la cookie de sesión no persiste (Safari/Chrome móvil, cross-origin).

No reemplaza la cookie para impersonación admin (sigue usando sesión).
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Optional

from jose import JWTError, jwt

ALGORITHM = "HS256"
# Mismo secreto que SessionMiddleware; en prod debe ser largo y aleatorio.
ACCESS_TOKEN_EXPIRE_SECONDS = 14 * 24 * 60 * 60
TOKEN_TYPE_CLAIM = "crecerank_access"


def _secret() -> str:
    return (os.getenv("SECRET_KEY") or "change-me-in-production-min-32-chars").strip()


def create_access_token(user_id: str) -> str:
    now = int(datetime.now(timezone.utc).timestamp())
    exp = now + ACCESS_TOKEN_EXPIRE_SECONDS
    payload = {
        "sub": user_id,
        "exp": exp,
        "iat": now,
        "typ": TOKEN_TYPE_CLAIM,
    }
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


def decode_access_token_user_id(token: str) -> Optional[str]:
    if not token or not str(token).strip():
        return None
    try:
        payload = jwt.decode(str(token).strip(), _secret(), algorithms=[ALGORITHM])
        if payload.get("typ") != TOKEN_TYPE_CLAIM:
            return None
        sub = payload.get("sub")
        return str(sub) if sub else None
    except JWTError:
        return None
