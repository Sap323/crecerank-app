"""Admin REST for UGC mention comment opportunities."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_real_actor_user
from app.database import get_db
from app.dashboard import ugc_mention_service as ugc
from app.plans import is_platform_admin
from app.setup.context import ensure_brand_accessible, get_active_brand
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/ugc-mentions", tags=["ugc-mentions"])


class GenerateBody(BaseModel):
    brand_id: str = Field("", max_length=64)


class CommentedBody(BaseModel):
    commented: bool = True


def _require_admin(real: User) -> None:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")


def _resolve_brand(db: Session, user: User, brand_id: str) -> Brand:
    bid = (brand_id or "").strip()
    if bid:
        selected = ensure_brand_accessible(db, user.id, bid)
        if not selected:
            raise HTTPException(status_code=404, detail="Marca no encontrada o sin acceso")
        return selected
    selected = get_active_brand(db, user)
    if not selected:
        raise HTTPException(status_code=404, detail="El usuario no tiene marcas")
    return selected


@router.get("/items")
def ugc_mention_list(
    brand_id: str = Query("", max_length=64),
    sort: str = Query("relevance", max_length=16),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    return ugc.list_items(db, brand, sort=sort)


@router.post("/generate")
def ugc_mention_generate(
    body: GenerateBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, body.brand_id)
    try:
        return ugc.start_generate(db, brand, admin_user_id=real.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/items")
def ugc_mention_clear(
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    try:
        return ugc.clear_items(db, brand)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.patch("/items/{item_id}")
def ugc_mention_patch(
    item_id: str,
    body: CommentedBody,
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, real, brand_id)
    try:
        return ugc.set_commented(db, brand, item_id, body.commented)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
