"""Rutas de referidos: click público, panel del referido y admin."""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.database import get_db
from app.referrals.service import (
    fields_from_body,
    list_partners,
    mark_commission_paid,
    my_referral,
    normalize_visitor_id,
    partner_detail,
    record_click,
    save_partner,
    search_users,
)

public_router = APIRouter()
router = APIRouter()

VISITOR_COOKIE = "cr_ref_vid"


class ClickBody(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    visitor_id: Optional[str] = None


class PartnerBody(BaseModel):
    user_id: Optional[str] = None
    slug: str
    active: bool = True
    discount_type: str = "none"
    discount_percent: Optional[int] = None
    discount_amount_cents: Optional[int] = None
    discount_duration: str = "once"
    discount_duration_months: Optional[int] = None
    commission_percent: int = 0
    commission_scope: str = "first_payment"
    polar_discount_id: Optional[str] = None
    signup_plan: str = ""


def _saved_referral(db, partner):
    detail = partner_detail(db, partner.id)
    warning = getattr(partner, "polar_warning", None)
    if detail is not None:
        detail["polar_warning"] = warning
    return {"ok": True, "referral": detail, "polar_warning": warning}


def _admin(request: Request, db: Session) -> User:
    from app.auth.routes import get_real_actor_user
    from app.plans import is_platform_admin

    real = get_real_actor_user(request, db)
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo un administrador puede hacer esto.")
    return real


def _user(request: Request, db: Session) -> User:
    from app.auth.routes import get_current_user

    return get_current_user(request, db)


def _value_error(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@public_router.post("/referrals/click")
def referral_click(body: ClickBody, request: Request, db: Session = Depends(get_db)):
    visitor = normalize_visitor_id(request.cookies.get(VISITOR_COOKIE)) or normalize_visitor_id(body.visitor_id)
    minted = False
    if not visitor:
        visitor = uuid.uuid4().hex
        minted = True
    counted = record_click(db, body.code, visitor)
    db.commit()
    resp = JSONResponse({"ok": True, "counted": counted})
    if minted or not request.cookies.get(VISITOR_COOKIE):
        resp.set_cookie(
            VISITOR_COOKIE,
            visitor,
            max_age=60 * 60 * 24 * 365,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
            path="/",
        )
    return resp


@router.get("/me/referral")
def my_referral_panel(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    payload = my_referral(db, user)
    if payload is None:
        raise HTTPException(status_code=404, detail="Tu cuenta no es de referido.")
    return payload


@router.get("/admin/referrals")
def admin_list_referrals(request: Request, db: Session = Depends(get_db)):
    _admin(request, db)
    return {"referrals": list_partners(db)}


@router.get("/admin/referrals/candidates")
def admin_referral_candidates(
    request: Request,
    db: Session = Depends(get_db),
    q: str = Query("", max_length=120),
):
    _admin(request, db)
    return {"users": search_users(db, q)}


@router.get("/admin/referrals/{partner_id}")
def admin_referral_detail(partner_id: str, request: Request, db: Session = Depends(get_db)):
    _admin(request, db)
    detail = partner_detail(db, partner_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="No encontramos ese referido.")
    return detail


@router.post("/admin/referrals")
def admin_create_referral(body: PartnerBody, request: Request, db: Session = Depends(get_db)):
    _admin(request, db)
    user_id = (body.user_id or "").strip()
    if not user_id:
        raise HTTPException(status_code=400, detail="Elige un usuario.")
    try:
        partner = save_partner(db, user_id=user_id, fields=fields_from_body(body))
    except ValueError as e:
        raise _value_error(e) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return _saved_referral(db, partner)


@router.patch("/admin/referrals/{partner_id}")
def admin_update_referral(
    partner_id: str,
    body: PartnerBody,
    request: Request,
    db: Session = Depends(get_db),
):
    from app.referrals.models import ReferralPartner

    _admin(request, db)
    partner = db.query(ReferralPartner).filter(ReferralPartner.id == partner_id).first()
    if partner is None:
        raise HTTPException(status_code=404, detail="No encontramos ese referido.")
    try:
        saved = save_partner(db, user_id=partner.user_id, fields=fields_from_body(body), partner=partner)
    except ValueError as e:
        raise _value_error(e) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return _saved_referral(db, saved)


@router.post("/admin/referrals/commissions/{commission_id}/paid")
def admin_mark_commission_paid(commission_id: str, request: Request, db: Session = Depends(get_db)):
    _admin(request, db)
    try:
        row = mark_commission_paid(db, commission_id)
    except ValueError as e:
        raise _value_error(e) from e
    return {"ok": True, "id": row.id, "status": row.status}
