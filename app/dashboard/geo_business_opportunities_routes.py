"""Oportunidades de negocio (cliente): buscar y ver, independiente del digest GEO."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.access import require_active_trial_or_paid
from app.auth.models import User
from app.dashboard import geo_business_opportunities_service as svc
from app.database import get_db
from app.setup.context import get_active_brand
from app.setup.models import Brand

router = APIRouter(
    prefix="/geo-business-opportunities",
    tags=["dashboard-geo-business-opportunities"],
    dependencies=[Depends(require_active_trial_or_paid)],
)


def _active_brand(db: Session, user: User) -> Brand:
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    return brand


@router.get("")
@router.get("/")
def geo_business_opportunities_latest(
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    brand = _active_brand(db, user)
    return svc.public_payload(brand)


@router.post("/generate")
def geo_business_opportunities_generate(
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    brand = _active_brand(db, user)
    return svc.start_generate(db, brand)
