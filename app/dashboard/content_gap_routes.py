"""Admin REST endpoints for the content-gap pipeline (platform admins only)."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_current_user, get_real_actor_user
from app.database import get_db
from app.dashboard import content_gap_service as cg
from app.plans import is_platform_admin
from app.setup.context import ensure_brand_accessible, get_active_brand
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/content-gap", tags=["content-gap"])


class Step1Body(BaseModel):
    brand_id: str = Field("", max_length=64)
    country_iso: str = Field("", max_length=2)
    extra_keywords: List[str] = Field(default_factory=list)


class StepRunBody(BaseModel):
    run_id: str = Field(..., min_length=8, max_length=64)
    keyword_ids: Optional[List[str]] = None


class PatchKeywordsBody(BaseModel):
    approved_ids: Optional[List[str]] = None
    selected_serp_ids: Optional[List[str]] = None
    selected_idea_ids: Optional[List[str]] = None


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


def _run_for_user(db: Session, user: User, run_id: str):
    try:
        run = cg._require_run(db, run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Corrida no encontrada")
    brand = ensure_brand_accessible(db, user.id, run.brand_id)
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada o sin acceso")
    return run, brand


@router.get("/providers")
def content_gap_providers(
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    return cg.providers_status()


@router.get("/runs")
def content_gap_list_runs(
    brand_id: str = Query("", max_length=64),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, brand_id)
    return {"brand_id": brand.id, "country_iso": brand.country_iso, "runs": cg.list_runs(db, brand.id, limit=limit)}


@router.get("/runs/{run_id}")
def content_gap_get_run(
    run_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    return cg.get_run_payload(db, run.id, brand=brand)


@router.patch("/runs/{run_id}/keywords")
def content_gap_patch_keywords(
    run_id: str,
    body: PatchKeywordsBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    try:
        return cg.patch_keyword_flags(
            db,
            run,
            approved_ids=body.approved_ids,
            selected_serp_ids=body.selected_serp_ids,
            selected_idea_ids=body.selected_idea_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/runs/{run_id}/stop")
def content_gap_stop_run(
    run_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    payload = cg.stop_run(db, run)
    payload["brand_label"] = (
        getattr(brand, "official_name", None) or getattr(brand, "url", None) or ""
    )
    return payload


@router.post("/step1-extract")
def content_gap_step1(
    body: Step1Body,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, body.brand_id)
    extras = [str(x).strip() for x in (body.extra_keywords or []) if str(x).strip()][:80]
    return cg.step1_extract(
        db,
        brand,
        admin_user_id=real.id,
        country_iso=(body.country_iso or "").strip().upper()[:2] or None,
        extra_keywords=extras,
    )


@router.post("/step2-volume-compare")
def content_gap_step2(
    body: StepRunBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, _brand = _run_for_user(db, user, body.run_id)
    try:
        return cg.start_step2(db, run, body.keyword_ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/step3-serp-difficulty")
def content_gap_step3(
    body: StepRunBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, _brand = _run_for_user(db, user, body.run_id)
    try:
        return cg.start_step3(db, run, body.keyword_ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/step4-generate-ideas")
def content_gap_step4(
    body: StepRunBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, _brand = _run_for_user(db, user, body.run_id)
    try:
        return cg.start_step4(db, run, body.keyword_ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
