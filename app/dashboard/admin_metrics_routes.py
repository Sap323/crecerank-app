"""Métricas de negocio en Actividad y análisis. Solo admin de plataforma."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_real_actor_user
from app.dashboard.admin_metrics import load_metrics, load_posthog_live
from app.database import get_db
from app.plans import is_platform_admin

router = APIRouter()


def _require_admin(real: User = Depends(get_real_actor_user)) -> User:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return real


@router.get("/activity/metrics")
def activity_metrics(
    range_key: str = Query("30d", alias="range", max_length=16),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    return load_metrics(db, range_key)


@router.get("/activity/metrics/live")
def activity_metrics_live(
    range_key: str = Query("30d", alias="range", max_length=16),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    return load_posthog_live(db, range_key)
