"""Admin REST: análisis de competidores en Testing."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_current_user, get_real_actor_user
from app.database import get_db
from app.dashboard import competitor_intel_service as intel
from app.plans import is_platform_admin
from app.setup.context import ensure_brand_accessible, get_active_brand
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/competitor-intel", tags=["competitor-intel"])


class AnalyzeBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    country_iso: str = Field("", max_length=2)
    category: str = Field("", max_length=160)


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
        run = intel._require_run(db, run_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Corrida no encontrada")
    brand = ensure_brand_accessible(db, user.id, run.brand_id)
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada o sin acceso")
    return run, brand


@router.get("/latest")
def competitor_intel_latest(
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, brand_id)
    return {
        "brand_id": brand.id,
        "country_iso": brand.country_iso,
        "run": intel.latest_for_brand(db, brand.id, brand=brand),
    }


@router.get("/runs/{run_id}")
def competitor_intel_get_run(
    run_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    return intel.get_run_payload(db, run.id, brand=brand)


@router.post("/analyze")
def competitor_intel_analyze(
    body: AnalyzeBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, body.brand_id)
    return intel.start_analyze(
        db,
        brand,
        admin_user_id=real.id,
        country_iso=(body.country_iso or "").strip().upper()[:2] or None,
        category=(body.category or "").strip(),
    )


@router.post("/runs/{run_id}/stop")
def competitor_intel_stop(
    run_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    run, brand = _run_for_user(db, user, run_id)
    payload = intel.stop_run(db, run)
    payload["brand_label"] = getattr(brand, "official_name", None) or getattr(brand, "url", None) or ""
    return payload
