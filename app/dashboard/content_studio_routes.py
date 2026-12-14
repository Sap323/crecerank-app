"""Admin REST for the content-studio testing tab, plus paid-user dashboard routes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.access import require_active_trial_or_paid
from app.auth.models import User
from app.auth.native_client import is_native_free_client
from app.auth.routes import get_current_user, get_real_actor_user
from app.database import get_db
from app.dashboard import content_studio_service as cs
from app.plans import is_platform_admin, is_trial_plan_user
from app.setup.context import ensure_brand_accessible, get_active_brand
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/content-studio", tags=["content-studio"])
user_router = APIRouter(
    prefix="/content-studio",
    tags=["dashboard-content-studio"],
    dependencies=[Depends(require_active_trial_or_paid)],
)


class AnalyzeBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    country_iso: str = Field("", max_length=2)


class GenerateBody(BaseModel):
    keyword_id: str = Field(..., min_length=8, max_length=64)


def _require_admin(real: User) -> None:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")


def _require_paid_studio(request: Request, user: User) -> None:
    if is_platform_admin(user) or is_native_free_client(request):
        return
    if is_trial_plan_user(user):
        raise HTTPException(
            status_code=402,
            detail="Necesitás un plan de pago para generar artículos.",
        )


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
        run = cs._require_run(db, run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Corrida no encontrada")
    brand = ensure_brand_accessible(db, user.id, run.brand_id)
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada o sin acceso")
    return run, brand


@router.get("/latest")
def content_studio_latest(
    brand_id: str = "",
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, brand_id)
    payload = cs.latest_for_brand(db, brand.id, brand=brand)
    return {"brand_id": brand.id, "country_iso": brand.country_iso, "run": payload}


@router.get("/runs")
def content_studio_list_runs(
    brand_id: str = "",
    limit: int = 10,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, brand_id)
    return {"brand_id": brand.id, "runs": cs.list_runs(db, brand.id, limit=limit)}


@router.get("/runs/{run_id}")
def content_studio_get_run(
    run_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    return cs.get_run_payload(db, run.id, brand=brand)


@router.post("/analyze")
def content_studio_analyze(
    body: AnalyzeBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, body.brand_id)
    try:
        return cs.start_analyze(
            db,
            brand,
            admin_user_id=real.id,
            country_iso=(body.country_iso or "").strip().upper()[:2] or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.post("/runs/{run_id}/generate")
def content_studio_generate(
    run_id: str,
    body: GenerateBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    try:
        payload = cs.start_generate(db, run, body.keyword_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    payload["brand_label"] = getattr(brand, "official_name", None) or getattr(brand, "url", None) or ""
    return payload


@router.post("/runs/{run_id}/generate-images")
def content_studio_generate_images(
    run_id: str,
    body: GenerateBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    try:
        payload = cs.start_generate_images(db, run, body.keyword_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    payload["brand_label"] = getattr(brand, "official_name", None) or getattr(brand, "url", None) or ""
    return payload


@router.post("/runs/{run_id}/stop")
def content_studio_stop(
    run_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    payload = cs.stop_run(db, run)
    payload["brand_label"] = getattr(brand, "official_name", None) or getattr(brand, "url", None) or ""
    return payload


@user_router.get("/latest")
def user_content_studio_latest(
    request: Request,
    brand_id: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    _require_paid_studio(request, user)
    brand = _resolve_brand(db, user, brand_id)
    payload = cs.latest_for_brand(db, brand.id, brand=brand)
    return {"brand_id": brand.id, "country_iso": brand.country_iso, "run": payload}


@user_router.get("/runs/{run_id}")
def user_content_studio_get_run(
    request: Request,
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    _require_paid_studio(request, user)
    run, brand = _run_for_user(db, user, run_id)
    return cs.get_run_payload(db, run.id, brand=brand)


@user_router.post("/analyze")
def user_content_studio_analyze(
    request: Request,
    body: AnalyzeBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    _require_paid_studio(request, user)
    brand = _resolve_brand(db, user, body.brand_id)
    try:
        return cs.start_analyze(
            db,
            brand,
            admin_user_id=user.id,
            country_iso=(body.country_iso or "").strip().upper()[:2] or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@user_router.post("/runs/{run_id}/generate")
def user_content_studio_generate(
    request: Request,
    run_id: str,
    body: GenerateBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    _require_paid_studio(request, user)
    run, brand = _run_for_user(db, user, run_id)
    try:
        payload = cs.start_generate(db, run, body.keyword_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    payload["brand_label"] = getattr(brand, "official_name", None) or getattr(brand, "url", None) or ""
    return payload


@user_router.post("/runs/{run_id}/stop")
def user_content_studio_stop(
    request: Request,
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    _require_paid_studio(request, user)
    run, brand = _run_for_user(db, user, run_id)
    payload = cs.stop_run(db, run)
    payload["brand_label"] = getattr(brand, "official_name", None) or getattr(brand, "url", None) or ""
    return payload
