"""Pendientes del piloto automático para el cliente (Accionables GEO)."""
from __future__ import annotations

from typing import Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.access import require_active_trial_or_paid
from app.auth.models import User
from app.dashboard.piloto_mails import action_batches as batches
from app.database import get_db
from app.setup.context import get_active_brand
from app.setup.models import Brand

router = APIRouter(
    prefix="/piloto-actions",
    tags=["dashboard-piloto-actions"],
    dependencies=[Depends(require_active_trial_or_paid)],
)


def _active_brand(db: Session, user: User) -> Brand:
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    return brand


@router.get("")
@router.get("/")
def list_piloto_actions(
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    brand = _active_brand(db, user)
    batches.ensure_published_mention(db, brand)
    rows = batches.list_batches_for_brand(db, brand.id, include_confirmed=True, limit=20)
    achieved_rows = batches.list_achieved_for_brand(db, brand.id)
    pending = [batches.batch_to_dict(r) for r in rows if r.status == "pending"]
    recent = [batches.batch_to_dict(r) for r in rows if r.status == "confirmed"]
    achieved = [batches.batch_to_dict(r) for r in achieved_rows]
    return {
        "brand_id": brand.id,
        "pending": pending,
        "recent": recent,
        "achieved": achieved,
        "pending_count": len(pending),
    }


class ConfirmPilotoBody(BaseModel):
    choices: Dict[str, str] = Field(default_factory=dict)


@router.post("/{batch_id}/confirm")
def confirm_piloto_actions(
    batch_id: str,
    body: ConfirmPilotoBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_active_trial_or_paid),
):
    brand = _active_brand(db, user)
    batch = batches.get_batch_for_brand(db, brand_id=brand.id, batch_id=str(batch_id or "").strip())
    if not batch:
        raise HTTPException(status_code=404, detail="Propuesta no encontrada")
    if batch.status == "confirmed":
        return {"result": "already_confirmed", "batch": batches.batch_to_dict(batch)}
    if batch.status != "pending":
        raise HTTPException(status_code=400, detail="Esta propuesta ya no acepta cambios")
    try:
        batches.confirm_batch_choices(db, batch, body.choices or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    batches.notify_admin_after_confirm(
        db,
        batch,
        actor_email=str(getattr(user, "email", "") or ""),
    )
    return {"result": "confirmed", "batch": batches.batch_to_dict(batch)}
