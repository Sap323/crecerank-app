"""Admin API: conectar WordPress y crear borradores desde el Piloto."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.database import get_db
from app.dashboard.cms import connections as conn_svc
from app.dashboard.cms.publish import create_wordpress_draft_for_project, create_wordpress_draft_raw
from app.dashboard.cms.wordpress import WordPressError
from app.dashboard.autopilot import pipeline as pipe
from app.plans import is_platform_admin
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/cms", tags=["admin-cms"])


def get_real_actor_user(request: Request, db: Session = Depends(get_db)) -> User:
    from app.auth.routes import get_real_actor_user as _get

    return _get(request, db)


def _require_admin(real: User) -> None:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")


def _brand(db: Session, brand_id: str) -> Brand:
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    return brand


@router.get("/wordpress")
def admin_get_wordpress(
    brand_id: str = Query(..., max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    _brand(db, brand_id)
    row = conn_svc.get_connection(db, brand_id)
    return conn_svc.connection_public_dict(row)


class ConnectWordpressBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    site_url: str = Field(..., max_length=512)
    username: str = Field(..., max_length=190)
    app_password: str = Field(..., max_length=128)


@router.post("/wordpress/connect")
def admin_connect_wordpress(
    body: ConnectWordpressBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Guarda Application Password cifrado tras probar /users/me."""
    _require_admin(real)
    _brand(db, body.brand_id.strip())
    try:
        row = conn_svc.upsert_wordpress_connection(
            db,
            body.brand_id.strip(),
            site_url=body.site_url,
            username=body.username,
            app_password=body.app_password,
        )
    except WordPressError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return conn_svc.connection_public_dict(row)


class BrandOnlyBody(BaseModel):
    brand_id: str = Field(..., max_length=64)


@router.post("/wordpress/test")
def admin_test_wordpress(
    body: BrandOnlyBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    _brand(db, body.brand_id.strip())
    try:
        row = conn_svc.retest_wordpress_connection(db, body.brand_id.strip())
    except WordPressError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return conn_svc.connection_public_dict(row)


@router.post("/wordpress/disconnect")
def admin_disconnect_wordpress(
    body: BrandOnlyBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    _brand(db, body.brand_id.strip())
    ok = conn_svc.disconnect_wordpress(db, body.brand_id.strip())
    return {"disconnected": ok, **conn_svc.connection_public_dict(None)}


class DraftFromProjectBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    code: str = Field(..., max_length=32)


@router.post("/wordpress/draft-from-project")
def admin_draft_from_project(
    body: DraftFromProjectBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Crea borrador WP desde un proyecto Autopilot (new_page / own_data / …)."""
    _require_admin(real)
    brand = _brand(db, body.brand_id.strip())
    project = pipe.get_project(db, brand.id, body.code.strip())
    if not project:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado")
    result = create_wordpress_draft_for_project(db, brand, project)
    if not result.get("published"):
        raise HTTPException(status_code=400, detail=result.get("detail") or result.get("reason") or "No se pudo")
    return result


class DraftRawBody(BaseModel):
    brand_id: str = Field(..., max_length=64)
    title: str = Field(..., max_length=280)
    content_html: str = Field(..., max_length=500_000)
    excerpt: Optional[str] = Field("", max_length=500)


@router.post("/wordpress/draft")
def admin_draft_raw(
    body: DraftRawBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Borrador WP desde HTML del Piloto (artículo de la simulación)."""
    _require_admin(real)
    _brand(db, body.brand_id.strip())
    result = create_wordpress_draft_raw(
        db,
        body.brand_id.strip(),
        title=body.title.strip(),
        content_html=body.content_html,
        excerpt=(body.excerpt or "").strip(),
    )
    if not result.get("published"):
        raise HTTPException(status_code=400, detail=result.get("detail") or result.get("reason") or "No se pudo")
    return result
