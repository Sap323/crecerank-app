"""Admin REST: mails del piloto (solo plan Profesional, envío manual)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_real_actor_user
from app.dashboard.piloto_mails import service as svc
from app.database import get_db
from app.plans import is_platform_admin
from app.setup.models import Brand

router = APIRouter(prefix="/admin/testing/piloto-mails", tags=["piloto-mails"])


def _require_admin(real: User) -> None:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")


def _brand(db: Session, brand_id: str) -> Brand:
    bid = (brand_id or "").strip()
    brand = db.query(Brand).filter(Brand.id == bid).first() if bid else None
    if brand is None:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    return brand


class SendMail1Body(BaseModel):
    brand_id: str = Field(..., max_length=64)
    # "owner" | "me" | email explícito
    to: str = Field("owner", max_length=255)
    force: bool = True


@router.get("/brands")
def piloto_mail_brands(
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Cola: solo marcas con dueño plan Profesional."""
    _require_admin(real)
    rows = svc.list_profesional_brands(db, limit=limit)
    return {
        "count": len(rows),
        "ready_count": sum(1 for r in rows if r.get("ready")),
        "brands": rows,
    }


@router.get("/mail1/preview")
def piloto_mail1_preview(
    brand_id: str = Query(..., max_length=64),
    format: str = Query("json", max_length=8),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _brand(db, brand_id)
    payload = svc.build_mail1_payload(db, brand)
    if (format or "").strip().lower() == "html":
        return HTMLResponse(content=payload["html"])
    return {
        "brand_id": payload["brand_id"],
        "brand_name": payload["brand_name"],
        "subject": payload["subject"],
        "gate": payload["gate"],
        "audit": payload["audit"],
        "visibility_pct": payload.get("visibility_pct"),
        "gsc_impressions": payload.get("gsc_impressions"),
        "last_scan_at": payload.get("last_scan_at"),
        "html": payload["html"],
    }


@router.post("/mail1/send")
def piloto_mail1_send(
    body: SendMail1Body,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    brand = _brand(db, body.brand_id)
    from app.dashboard.piloto_mails.eligibility import brand_mail1_eligible

    gate = brand_mail1_eligible(db, brand)
    to_raw = (body.to or "owner").strip()
    to_emails = None
    if to_raw.lower() == "me":
        to_email = (real.email or "").strip()
    elif to_raw.lower() in ("owner", "access", ""):
        from app.dashboard.piloto_mails.service import _access_emails_for_brand

        to_emails = _access_emails_for_brand(db, brand)
        to_email = (to_emails[0] if to_emails else "") or (gate.get("owner_email") or "")
        if to_email and not to_emails and not svc._is_internal_piloto_email(to_email):
            to_emails = [to_email]
    else:
        to_email = to_raw
    try:
        result = svc.send_mail1(
            db,
            brand,
            to_email=to_email,
            to_emails=to_emails,
            admin_user=real,
            force=bool(body.force),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return result


@router.get("/metrics")
def piloto_mail_metrics(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    _require_admin(real)
    return svc.metrics_for_piloto_mails(db, days=days)


@router.get("/sends/{send_id}")
def piloto_mail_send_detail(
    send_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Detalle de un envío: HTML + apertura/clic (Resend)."""
    _require_admin(real)
    try:
        return svc.get_piloto_send_detail(db, send_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


class AdminBatchItemActionBody(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=80)
    action: str = Field(..., min_length=2, max_length=16)  # todo | done | skip


@router.post("/batches/{batch_id}/admin-action")
def piloto_batch_admin_action(
    batch_id: str,
    body: AdminBatchItemActionBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Operador marca una acción del piloto como hecha / saltada / por hacer."""
    _require_admin(real)
    from app.dashboard.piloto_mails import action_batches as batches
    from app.dashboard.piloto_mails.models import PilotoActionBatch

    batch = db.query(PilotoActionBatch).filter(PilotoActionBatch.id == batch_id).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    try:
        updated = batches.set_admin_item_action(
            db,
            batch,
            item_id=body.item_id,
            action=body.action,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "batch": batches.batch_to_dict(updated)}


@router.post("/batches/{batch_id}/dismiss")
def piloto_batch_dismiss(
    batch_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Descarta un lote pending (p. ej. prueba) para que el cliente no lo vea."""
    _require_admin(real)
    from app.dashboard.piloto_mails import action_batches as batches
    from app.dashboard.piloto_mails.models import PilotoActionBatch

    batch = db.query(PilotoActionBatch).filter(PilotoActionBatch.id == batch_id).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Lote no encontrado")
    try:
        updated = batches.dismiss_pending_batch(db, batch)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "batch": batches.batch_to_dict(updated)}
