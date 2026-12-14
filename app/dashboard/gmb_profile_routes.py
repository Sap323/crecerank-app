"""Admin REST for the Google Maps profile testing tab."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_current_user, get_real_actor_user
from app.dashboard import gmb_profile as gmb
from app.database import get_db
from app.plans import is_platform_admin
from app.setup.context import ensure_brand_accessible, get_active_brand
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/google-maps", tags=["google-maps-profile"])


class AnalyzeBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    keyword: str = Field("", max_length=700)
    country_iso: str = Field("", max_length=2)


class RejectBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    place_id: str = Field("", max_length=256)
    keyword: str = Field("", max_length=700)
    country_iso: str = Field("", max_length=2)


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


def _run_analyze(db: Session, brand: Brand, *, keyword: str = "", country_iso: str = "", extra_excluded: list[str] | None = None):
    cache = gmb.load_profile_cache(brand)
    excluded = list(cache.get("excluded_place_ids") or [])
    for pid in extra_excluded or []:
        if pid and pid not in excluded:
            excluded.append(pid)
    try:
        result = gmb.analyze_brand(
            brand,
            keyword=(keyword or "").strip(),
            country_iso=(country_iso or "").strip().upper()[:2],
            exclude_place_ids=excluded,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    gmb.save_profile_cache(db, brand, result=result, excluded_place_ids=excluded)
    return result


@router.get("/latest")
def google_maps_latest(
    brand_id: str = "",
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, brand_id)
    cache = gmb.load_profile_cache(brand)
    return {
        "brand_id": brand.id,
        "updated_at": cache.get("updated_at"),
        "excluded_place_ids": cache.get("excluded_place_ids") or [],
        "result": cache.get("result"),
    }


@router.post("/analyze")
def google_maps_analyze(
    body: AnalyzeBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, body.brand_id)
    return _run_analyze(db, brand, keyword=body.keyword, country_iso=body.country_iso)


@router.post("/reject")
def google_maps_reject(
    body: RejectBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    _require_admin(real)
    brand = _resolve_brand(db, user, body.brand_id)
    cache = gmb.load_profile_cache(brand)
    pid = gmb._text(body.place_id)
    if not pid:
        profile = ((cache.get("result") or {}).get("profile") or {}) if isinstance(cache.get("result"), dict) else {}
        pid = gmb._text(profile.get("place_id"))
    if not pid:
        raise HTTPException(status_code=400, detail="No hay una ficha para rechazar")
    return _run_analyze(
        db,
        brand,
        keyword=body.keyword,
        country_iso=body.country_iso,
        extra_excluded=[pid],
    )
