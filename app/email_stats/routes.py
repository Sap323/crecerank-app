"""
Rutas de métricas de email:
- POST /webhooks/resend            → eventos de Resend (firmados con Svix; RESEND_WEBHOOK_SECRET).
- GET  /admin/activity/email-stats → agregados por plantilla / tema + últimos envíos (solo admin).
- POST /admin/activity/email-stats/sync → fallback: consulta el último evento por API para mails recientes.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_real_actor_user
from app.database import get_db
from app.email_stats import service as svc
from app.plans import is_platform_admin

logger = logging.getLogger(__name__)

webhook_router = APIRouter()
admin_router = APIRouter()


def _require_admin(real: User = Depends(get_real_actor_user)) -> User:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return real


@webhook_router.post("/webhooks/resend", include_in_schema=False)
async def resend_webhook(request: Request, db: Session = Depends(get_db)):
    secret = svc.webhook_secret()
    if not secret:
        # Sin secreto no aceptamos escrituras anónimas: configurar RESEND_WEBHOOK_SECRET (Resend → Webhooks → Signing secret).
        raise HTTPException(status_code=503, detail="RESEND_WEBHOOK_SECRET no configurado")
    body = await request.body()
    if not svc.verify_svix_signature(secret, dict(request.headers), body):
        raise HTTPException(status_code=401, detail="Firma inválida")
    # Firmar el body crudo; parsear el mismo buffer (no request.json(), que podría re-serializar).
    try:
        payload = json.loads(body.decode("utf-8") or "null")
    except Exception:
        raise HTTPException(status_code=400, detail="JSON inválido")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload inválido")
    try:
        row = svc.apply_webhook_event(db, payload)
    except Exception:
        logger.exception("resend webhook: no se pudo aplicar el evento")
        db.rollback()
        raise HTTPException(status_code=500, detail="No se pudo registrar el evento")
    return {"ok": True, "recorded": bool(row), "type": payload.get("type")}


@webhook_router.post("/webhooks/calcom", include_in_schema=False)
async def calcom_webhook(request: Request, db: Session = Depends(get_db)):
    """Reserva en Cal.com. Firma HMAC en X-Cal-Signature-256 (CALCOM_WEBHOOK_SECRET)."""
    from app.auth.founder_intro import apply_calcom_webhook, calcom_webhook_secret, verify_calcom_signature

    secret = calcom_webhook_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="CALCOM_WEBHOOK_SECRET no configurado")
    body = await request.body()
    header = request.headers.get("x-cal-signature-256") or ""
    if not verify_calcom_signature(secret, body, header):
        raise HTTPException(status_code=401, detail="Firma inválida")
    try:
        payload = json.loads(body.decode("utf-8") or "null")
    except Exception:
        raise HTTPException(status_code=400, detail="JSON inválido")
    try:
        return apply_calcom_webhook(db, payload)
    except Exception:
        logger.exception("calcom webhook: no se pudo anotar la reserva")
        db.rollback()
        raise HTTPException(status_code=500, detail="No se pudo registrar la reserva")


@admin_router.get("/activity/email-stats", response_model=dict)
def email_stats(
    days: int = Query(30, ge=1, le=365),
    template: Optional[str] = Query(None, max_length=64),
    include_tests: bool = Query(False),
    recent_limit: int = Query(20, ge=1, le=100),
    recent_offset: int = Query(0, ge=0, le=10000),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    return svc.stats(
        db,
        days=days,
        template=(template or "").strip() or None,
        include_tests=include_tests,
        recent_limit=recent_limit,
        recent_offset=recent_offset,
    )


@admin_router.get("/activity/email-stats/upcoming-preview", response_model=dict)
def upcoming_email_preview(
    template: str = Query(..., min_length=1, max_length=64),
    to_email: Optional[str] = Query(None, max_length=255),
    send_on: Optional[str] = Query(None, max_length=16),
    user_id: Optional[str] = Query(None, max_length=64),
    brand_id: Optional[str] = Query(None, max_length=64),
    topic: Optional[str] = Query(None, max_length=32),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    from app.email_stats.upcoming import preview_upcoming_campaign_email

    out = preview_upcoming_campaign_email(
        db,
        to_email=to_email,
        template=template,
        send_on=send_on,
        user_id=user_id,
        brand_id=brand_id,
        topic=topic,
    )
    if not out:
        raise HTTPException(status_code=404, detail="No se pudo armar el preview")
    return out


@admin_router.post("/activity/email-stats/sync", response_model=dict)
def email_stats_sync(
    days: int = Query(14, ge=1, le=90),
    limit: int = Query(40, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(_require_admin),
):
    return svc.sync_from_resend(db, days=days, limit=limit)
