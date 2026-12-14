"""
Una marca por dominio por usuario: misma URL base (host sin www) no puede repetirse.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session
from urllib.parse import urlparse

from app.setup.models import Brand


def normalized_brand_url_key(url: str) -> str:
    """
    Clave estable para comparar: host sin www, en minúsculas.
    https://www.Ejemplo.com y http://ejemplo.com → mismo valor.
    """
    u = (url or "").strip()
    if not u:
        return ""
    if not u.lower().startswith(("http://", "https://")):
        u = "https://" + u
    try:
        p = urlparse(u)
    except Exception:
        return ""
    host = (p.netloc or p.path or "").split("/")[0].lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def brand_url_conflict_for_user(
    db: Session,
    user_id: str,
    url: str,
    *,
    exclude_brand_id: Optional[str] = None,
) -> Optional[Brand]:
    """Si otro proyecto del usuario ya usa ese dominio, devuelve esa marca."""
    key = normalized_brand_url_key(url)
    if not key:
        return None
    q = db.query(Brand).filter(Brand.user_id == user_id)
    for b in q.all():
        if exclude_brand_id and b.id == exclude_brand_id:
            continue
        if normalized_brand_url_key(b.url) == key:
            return b
    return None
