"""Digest GEO para el cliente (Accionables GEO): generar y ver las 5 secciones, sin mail."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.access import require_active_trial_or_paid
from app.auth.models import User
from app.dashboard import geo_digest_service as svc
from app.database import get_db
from app.setup.context import get_active_brand
from app.setup.models import Brand

router = APIRouter(
    prefix="/geo-digest",
    tags=["dashboard-geo-digest"],
    dependencies=[Depends(require_active_trial_or_paid)],
)


def _active_brand(db: Session, user: User) -> Brand:
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    return brand


@router.get("")
@router.get("/")
def geo_digest_latest(
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    brand = _active_brand(db, user)
    return {
        "run": svc.for_user_payload(
            svc.latest_run(db, brand, include_previous=False, include_recipient=False)
        )
    }


@router.get("/{run_id}")
def geo_digest_run(
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    brand = _active_brand(db, user)
    try:
        return svc.for_user_payload(svc.get_run(db, brand, run_id))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/generate")
def geo_digest_generate(
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    brand = _active_brand(db, user)
    try:
        return svc.for_user_payload(svc.start_generate(db, brand, admin_user_id=user.id, auto_send=False))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
