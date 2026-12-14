"""Invitaciones y miembros de marca compartida (dueño / dueño invitado / invitado)."""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth.routes import get_current_user
from app.auth.access import require_active_trial_or_paid
from app.auth.models import User
from app.audit.service import record_audit_event
from app.setup.models import Brand, BrandInvite, BrandMember
from app.setup.brand_access import (
    ROLE_CO_OWNER,
    ROLE_VIEWER,
    brand_role_for_user,
    list_owned_brands,
)
from app.setup.context import ensure_brand_owned, list_accessible_brands
from app.public_env import get_app_url
from app.auth.email_resend import send_brand_share_invite_email, send_brand_share_accepted_owner_email

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(require_active_trial_or_paid)])


class CreateShareInviteBody(BaseModel):
    role: str = Field(..., description="co_owner | viewer")
    notify_email: Optional[str] = None


class AcceptShareInviteBody(BaseModel):
    token: str


def _invite_ttl_days() -> int:
    return 7


def _normalize_invite_role(role: str) -> str:
    r = (role or "").strip()
    if r == ROLE_CO_OWNER:
        return ROLE_CO_OWNER
    if r == ROLE_VIEWER:
        return ROLE_VIEWER
    raise HTTPException(status_code=400, detail="Rol inválido: usá co_owner o viewer.")


def _require_owner(db: Session, user_id: str, brand_id: str) -> Brand:
    b = ensure_brand_owned(db, user_id, brand_id)
    if not b:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    return b


@router.post("/brands/{brand_id}/share-invites")
def create_share_invite(
    brand_id: str,
    body: CreateShareInviteBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    bid = (brand_id or "").strip()
    brand = _require_owner(db, user.id, bid)
    role = _normalize_invite_role(body.role)
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    exp = now + timedelta(days=_invite_ttl_days())
    inv = BrandInvite(
        brand_id=brand.id,
        token=token,
        role=role,
        created_by_user_id=user.id,
        notify_email=(body.notify_email or "").strip() or None,
        expires_at=exp,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    base = (get_app_url() or "").rstrip("/")
    invite_url = f"{base}/invitacion-marca?token={token}"
    record_audit_event(
        category="brand_share",
        action="brand_share.invite_created",
        actor_user_id=user.id,
        subject_user_id=None,
        resource_type="brand",
        resource_id=brand.id,
        detail={
            "invite_id": inv.id,
            "role": role,
            "notify_email": inv.notify_email,
            "expires_at": exp.isoformat(),
        },
    )
    if inv.notify_email:
        ok = send_brand_share_invite_email(
            to_email=inv.notify_email,
            invite_url=invite_url,
            brand_url=(brand.url or "").strip(),
            inviter_name=(user.name or user.email or "").strip(),
            role_label="Dueño invitado" if role == ROLE_CO_OWNER else "Solo lectura",
        )
        if not ok:
            logger.warning("No se pudo enviar email de invitación a %s", inv.notify_email)
    return {
        "invite_url": invite_url,
        "expires_at": exp.isoformat(),
        "role": role,
    }


@router.post("/brand-share/accept")
def accept_share_invite(
    body: AcceptShareInviteBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    tok = (body.token or "").strip()
    if not tok:
        raise HTTPException(status_code=400, detail="Falta el token de invitación.")
    inv = db.query(BrandInvite).filter(BrandInvite.token == tok).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invitación no encontrada o ya usada.")
    now = datetime.now(timezone.utc)
    if inv.consumed_at is not None:
        raise HTTPException(status_code=400, detail="Esta invitación ya fue usada.")
    if inv.expires_at and inv.expires_at < now:
        raise HTTPException(status_code=400, detail="La invitación expiró.")
    brand = db.query(Brand).filter(Brand.id == inv.brand_id).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada.")
    if brand.user_id == user.id:
        raise HTTPException(status_code=400, detail="Ya sos el dueño de esta marca.")
    if brand_role_for_user(db, user.id, brand.id):
        raise HTTPException(status_code=400, detail="Ya tenés acceso a esta marca.")
    role = _normalize_invite_role(inv.role)
    m = BrandMember(
        brand_id=brand.id,
        user_id=user.id,
        role=role,
        invited_by_user_id=inv.created_by_user_id,
    )
    db.add(m)
    inv.consumed_at = now
    inv.consumed_by_user_id = user.id
    user.active_brand_id = brand.id
    db.add(user)
    db.commit()
    owner = db.query(User).filter(User.id == brand.user_id).first()
    record_audit_event(
        category="brand_share",
        action="brand_share.invite_accepted",
        actor_user_id=user.id,
        subject_user_id=brand.user_id,
        resource_type="brand",
        resource_id=brand.id,
        detail={"role": role, "invite_id": inv.id},
    )
    if owner and owner.email:
        send_brand_share_accepted_owner_email(
            to_email=owner.email,
            accepter_email=(user.email or "").strip(),
            accepter_name=(user.name or "").strip(),
            brand_url=(brand.url or "").strip(),
            role_label="Dueño invitado" if role == ROLE_CO_OWNER else "Solo lectura",
        )
    return {"ok": True, "brand_id": brand.id, "role": role}


@router.get("/brands/{brand_id}/members")
def list_brand_members(
    brand_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    bid = (brand_id or "").strip()
    brand = _require_owner(db, user.id, bid)
    rows = db.query(BrandMember).filter(BrandMember.brand_id == brand.id).all()
    out = []
    for r in rows:
        u = db.query(User).filter(User.id == r.user_id).first()
        out.append(
            {
                "user_id": r.user_id,
                "email": (u.email if u else "") or "",
                "name": (u.name if u else None),
                "role": r.role,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    owner = db.query(User).filter(User.id == brand.user_id).first()
    return {
        "owner": {
            "user_id": brand.user_id,
            "email": (owner.email if owner else "") or "",
            "name": (owner.name if owner else None),
        },
        "members": out,
    }


@router.delete("/brands/{brand_id}/members/{member_user_id}")
def revoke_brand_member(
    brand_id: str,
    member_user_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    bid = (brand_id or "").strip()
    mid = (member_user_id or "").strip()
    brand = _require_owner(db, user.id, bid)
    if mid == brand.user_id:
        raise HTTPException(status_code=400, detail="No podés quitar al dueño de la marca.")
    m = (
        db.query(BrandMember)
        .filter(BrandMember.brand_id == brand.id, BrandMember.user_id == mid)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Miembro no encontrado.")
    db.delete(m)
    db.commit()
    record_audit_event(
        category="brand_share",
        action="brand_share.member_revoked",
        actor_user_id=user.id,
        subject_user_id=mid,
        resource_type="brand",
        resource_id=brand.id,
        detail={"revoked_user_id": mid},
    )
    # Si la marca activa del revocado era esta, limpiar (best effort)
    other = db.query(User).filter(User.id == mid).first()
    if other and getattr(other, "active_brand_id", None) == brand.id:
        owned = list_owned_brands(db, mid)
        other.active_brand_id = owned[0].id if owned else None
        db.add(other)
        db.commit()
    return {"ok": True}


@router.delete("/brands/{brand_id}/my-access")
def leave_shared_brand(
    brand_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """El invitado deja de ver la marca. El dueño, los análisis y el resto de miembros no cambian."""
    bid = (brand_id or "").strip()
    if not bid:
        raise HTTPException(status_code=400, detail="Falta la marca.")
    brand = db.query(Brand).filter(Brand.id == bid).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada.")
    if brand.user_id == user.id:
        raise HTTPException(
            status_code=400,
            detail="No puedes quitarte el acceso de una marca tuya. Si ya no la quieres, elimínala.",
        )
    m = (
        db.query(BrandMember)
        .filter(BrandMember.brand_id == brand.id, BrandMember.user_id == user.id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="No tienes acceso compartido a esta marca.")
    role = (m.role or "").strip()
    db.delete(m)
    db.flush()
    if getattr(user, "active_brand_id", None) == brand.id:
        remaining = list_accessible_brands(db, user.id)
        user.active_brand_id = remaining[0].brand.id if remaining else None
        db.add(user)
    db.commit()
    record_audit_event(
        category="brand_share",
        action="brand_share.member_left",
        actor_user_id=user.id,
        subject_user_id=brand.user_id,
        resource_type="brand",
        resource_id=brand.id,
        detail={"role": role, "left_user_id": user.id},
    )
    return {"ok": True, "active_brand_id": getattr(user, "active_brand_id", None)}


@router.get("/profile-brand-share-log")
def profile_brand_share_log(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    limit: int = 50,
):
    from app.audit.models import AuditEvent

    lim = min(100, max(1, limit))
    q = (
        db.query(AuditEvent)
        .filter(AuditEvent.category == "brand_share")
        .filter(
            (AuditEvent.actor_user_id == user.id)
            | (AuditEvent.subject_user_id == user.id)
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(lim)
        .all()
    )
    out = []
    for ev in q:
        out.append(
            {
                "id": ev.id,
                "created_at": ev.created_at.isoformat() if ev.created_at else None,
                "action": ev.action,
                "resource_id": ev.resource_id,
                "detail": ev.detail,
                "actor_user_id": ev.actor_user_id,
                "subject_user_id": ev.subject_user_id,
            }
        )
    return {"events": out}
