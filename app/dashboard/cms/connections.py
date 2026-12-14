"""CRUD de site_connections + helpers de snapshot."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.dashboard.cms.crypto import decrypt_site_secret, encrypt_site_secret
from app.dashboard.cms.models import SiteConnection
from app.dashboard.cms.wordpress import WordPressError, normalize_site_url, probe_connection

PLATFORM_WORDPRESS = "wordpress"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_connection(
    db: Session, brand_id: str, *, platform: str = PLATFORM_WORDPRESS
) -> Optional[SiteConnection]:
    return (
        db.query(SiteConnection)
        .filter(SiteConnection.brand_id == brand_id, SiteConnection.platform == platform)
        .first()
    )


def connection_public_dict(row: Optional[SiteConnection]) -> Dict[str, Any]:
    if row is None:
        return {"connected": False, "platform": PLATFORM_WORDPRESS}
    meta = row.meta if isinstance(row.meta, dict) else {}
    return {
        "connected": row.status == "connected",
        "platform": row.platform,
        "site_url": row.site_url,
        "username": row.username,
        "status": row.status,
        "last_error": row.last_error or "",
        "last_checked_at": row.last_checked_at.isoformat() if row.last_checked_at else None,
        "display_name": meta.get("display_name") or row.username,
        "can_edit_posts": bool(meta.get("can_edit_posts")),
    }


def upsert_wordpress_connection(
    db: Session,
    brand_id: str,
    *,
    site_url: str,
    username: str,
    app_password: str,
) -> SiteConnection:
    site_url = normalize_site_url(site_url)
    username = (username or "").strip()
    app_password = (app_password or "").strip().replace(" ", "")
    if not username:
        raise ValueError("Falta el usuario de WordPress")
    if len(app_password) < 8:
        raise ValueError("Usa un Application Password de WordPress (no la clave del admin)")

    probe = probe_connection(site_url=site_url, username=username, app_password=app_password)
    row = get_connection(db, brand_id)
    if row is None:
        row = SiteConnection(brand_id=brand_id, platform=PLATFORM_WORDPRESS)
        db.add(row)
    row.site_url = site_url
    row.username = username
    row.secret_enc = encrypt_site_secret(app_password)
    row.status = "connected"
    row.last_error = None
    row.last_checked_at = _utc_now()
    row.meta = {
        "display_name": probe.get("display_name"),
        "user_id": probe.get("user_id"),
        "roles": probe.get("roles") or [],
        "can_edit_posts": bool(probe.get("can_edit_posts")),
    }
    db.commit()
    db.refresh(row)
    return row


def retest_wordpress_connection(db: Session, brand_id: str) -> SiteConnection:
    row = get_connection(db, brand_id)
    if row is None:
        raise ValueError("No hay conexión WordPress para esta marca")
    secret = decrypt_site_secret(row.secret_enc)
    if not secret:
        raise ValueError("No se pudo leer el Application Password guardado")
    try:
        probe = probe_connection(site_url=row.site_url, username=row.username, app_password=secret)
    except WordPressError as exc:
        row.status = "error"
        row.last_error = str(exc)
        row.last_checked_at = _utc_now()
        db.commit()
        db.refresh(row)
        raise
    row.status = "connected"
    row.last_error = None
    row.last_checked_at = _utc_now()
    meta = dict(row.meta or {})
    meta.update(
        {
            "display_name": probe.get("display_name"),
            "user_id": probe.get("user_id"),
            "roles": probe.get("roles") or [],
            "can_edit_posts": bool(probe.get("can_edit_posts")),
        }
    )
    row.meta = meta
    db.commit()
    db.refresh(row)
    return row


def disconnect_wordpress(db: Session, brand_id: str) -> bool:
    row = get_connection(db, brand_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def wordpress_credentials(db: Session, brand_id: str) -> Optional[Dict[str, str]]:
    row = get_connection(db, brand_id)
    if row is None or row.status == "disconnected":
        return None
    secret = decrypt_site_secret(row.secret_enc)
    if not secret:
        return None
    return {
        "site_url": row.site_url,
        "username": row.username,
        "app_password": secret,
    }
