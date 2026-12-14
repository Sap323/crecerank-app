"""Links, atribución, cupón Polar y comisión. Sin transferencias automáticas."""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User
from app.plans import PLAN_CORTESIA, is_platform_admin
from app.referrals.models import ReferralCommission, ReferralEvent, ReferralPartner

logger = logging.getLogger(__name__)

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])$")
_VISITOR_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_SCOPES = frozenset({"first_payment", "every_renewal"})
_DURATIONS = frozenset({"once", "forever", "repeating"})
_DISCOUNT_TYPES = frozenset({"none", "percentage", "fixed_usd"})


def normalize_slug(value: Optional[str]) -> Optional[str]:
    slug = (value or "").strip().lower()
    if not slug or not _SLUG_RE.match(slug):
        return None
    return slug


def normalize_visitor_id(value: Optional[str]) -> Optional[str]:
    raw = (value or "").strip()
    if not raw or not _VISITOR_RE.match(raw):
        return None
    return raw


def referral_link(slug: str) -> str:
    from app.public_env import get_app_url

    return f"{get_app_url()}/?ref={slug}"


def partner_by_slug(db: Session, slug: str) -> Optional[ReferralPartner]:
    clean = normalize_slug(slug)
    if not clean:
        return None
    return db.query(ReferralPartner).filter(ReferralPartner.slug == clean).first()


def partner_for_user(db: Session, user_id: str) -> Optional[ReferralPartner]:
    if not user_id:
        return None
    return db.query(ReferralPartner).filter(ReferralPartner.user_id == user_id).first()


def record_click(db: Session, slug: str, visitor_id: str) -> bool:
    """Una visita por navegador y referido. Un slug pausado o desconocido no cuenta."""
    partner = partner_by_slug(db, slug)
    visitor = normalize_visitor_id(visitor_id)
    if not partner or not partner.active or not visitor:
        return False
    exists = (
        db.query(ReferralEvent.id)
        .filter(
            ReferralEvent.partner_id == partner.id,
            ReferralEvent.kind == "click",
            ReferralEvent.visitor_id == visitor,
        )
        .first()
    )
    if exists:
        return False
    try:
        with db.begin_nested():
            db.add(
                ReferralEvent(
                    partner_id=partner.id,
                    kind="click",
                    visitor_id=visitor,
                )
            )
            db.flush()
    except IntegrityError:
        return False
    return True


def attribute_new_user(db: Session, user: User, code: Optional[str]) -> bool:
    """Atribuye solo una cuenta nueva. No pisa una atribución previa ni acepta auto-referido."""
    slug = normalize_slug(code)
    if not slug or user is None or not getattr(user, "id", None):
        return False
    if getattr(user, "referred_by_partner_id", None):
        return False
    partner = partner_by_slug(db, slug)
    if not partner or not partner.active or partner.user_id == user.id:
        return False
    try:
        with db.begin_nested():
            user.referred_by_partner_id = partner.id
            if (partner.signup_plan or "") == PLAN_CORTESIA and not is_platform_admin(user):
                user.plan = PLAN_CORTESIA
                user.trial_ends_at = None
            db.add(
                ReferralEvent(
                    partner_id=partner.id,
                    kind="signup",
                    user_id=user.id,
                )
            )
            db.flush()
    except IntegrityError:
        return False
    return True


def _active_checkout_partner(db: Session, user: User) -> Optional[ReferralPartner]:
    partner_id = getattr(user, "referred_by_partner_id", None)
    if not partner_id:
        return None
    partner = db.query(ReferralPartner).filter(ReferralPartner.id == partner_id).first()
    if not partner or not partner.active:
        return None
    return partner


def checkout_discount_id(db: Session, user: User) -> Optional[str]:
    """ID de Polar solo si es un UUID. Un código como pacs20 no se manda como ID."""
    partner = _active_checkout_partner(db, user)
    if partner is None:
        return None
    discount_id = (partner.polar_discount_id or "").strip()
    if discount_id and _UUID_RE.match(discount_id):
        return discount_id
    return None


def checkout_discount_code(db: Session, user: User) -> Optional[str]:
    """Código del cupón (pacs20) cuando no hay un ID de Polar."""
    partner = _active_checkout_partner(db, user)
    if partner is None:
        return None
    discount_id = (partner.polar_discount_id or "").strip()
    if discount_id and _UUID_RE.match(discount_id):
        return None
    code = (partner.polar_discount_code or "").strip()
    if code:
        return code
    if discount_id:
        return discount_id
    return None


def discount_for_me(db: Session, user: User) -> Optional[dict]:
    if not checkout_discount_id(db, user) and not checkout_discount_code(db, user):
        return None
    partner = db.query(ReferralPartner).filter(ReferralPartner.id == user.referred_by_partner_id).first()
    if not partner:
        return None
    return _discount_public(partner)


def _as_text(value: object) -> str:
    if value is None:
        return ""
    return str(getattr(value, "value", value)).strip()


def _order_amount_cents(order: object) -> int:
    for attr in ("total_amount", "net_amount"):
        raw = getattr(order, attr, None)
        if raw is None or raw == "":
            continue
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            continue
    return 0


def _order_currency(order: object) -> str:
    raw = _as_text(getattr(order, "currency", None)).upper()
    return raw if raw in ("USD", "EUR") else "USD"


def record_polar_commission(db: Session, user: User, order: object, *, plan_code: str = "") -> bool:
    """
    Una fila por order de Polar, sobre el monto cobrado.
    first_payment ignora renovaciones. Un referido pausado sigue cobrando comisión
    de quien ya estaba atribuido.
    """
    partner_id = getattr(user, "referred_by_partner_id", None)
    order_id = _as_text(getattr(order, "id", None))[:64]
    if not partner_id or not order_id or not getattr(user, "id", None):
        return False
    partner = db.query(ReferralPartner).filter(ReferralPartner.id == partner_id).first()
    if not partner:
        return False
    if db.query(ReferralCommission.id).filter(ReferralCommission.polar_order_id == order_id).first():
        return False
    scope = (partner.commission_scope or "first_payment").strip()
    if scope != "every_renewal":
        prior = (
            db.query(ReferralCommission.id)
            .filter(ReferralCommission.user_id == user.id, ReferralCommission.partner_id == partner.id)
            .first()
        )
        if prior:
            return False
    amount = _order_amount_cents(order)
    percent = int(partner.commission_percent or 0)
    commission = int(round(amount * percent / 100.0))
    try:
        with db.begin_nested():
            db.add(
                ReferralCommission(
                    partner_id=partner.id,
                    user_id=user.id,
                    polar_order_id=order_id,
                    plan_code=(plan_code or "").strip()[:32] or None,
                    amount_cents=amount,
                    commission_cents=commission,
                    currency=_order_currency(order),
                    status="pending",
                )
            )
            db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def record_apple_sale(db: Session, user: User) -> bool:
    """La compra en la App Store cuenta como venta y no genera comisión."""
    partner_id = getattr(user, "referred_by_partner_id", None)
    if not partner_id or not getattr(user, "id", None):
        return False
    exists = (
        db.query(ReferralEvent.id)
        .filter(
            ReferralEvent.user_id == user.id,
            ReferralEvent.kind == "sale",
            ReferralEvent.source == "apple",
        )
        .first()
    )
    if exists:
        return False
    try:
        with db.begin_nested():
            db.add(
                ReferralEvent(
                    partner_id=partner_id,
                    kind="sale",
                    user_id=user.id,
                    source="apple",
                )
            )
            db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def _discount_signature(partner: ReferralPartner) -> tuple:
    return (
        (partner.discount_type or "none").strip(),
        int(partner.discount_percent or 0),
        int(partner.discount_amount_cents or 0),
        (partner.discount_duration or "once").strip(),
        int(partner.discount_duration_months or 0),
    )


def _wants_discount(data: dict) -> bool:
    kind = data["discount_type"]
    if kind == "percentage":
        return int(data["discount_percent"] or 0) > 0
    if kind == "fixed_usd":
        return int(data["discount_amount_cents"] or 0) > 0
    return False


def validate_partner_fields(raw: dict) -> dict:
    slug = normalize_slug(raw.get("slug"))
    if not slug:
        raise ValueError("El link debe tener entre 2 y 32 caracteres: letras, números y guiones.")
    discount_type = (raw.get("discount_type") or "none").strip().lower()
    if discount_type not in _DISCOUNT_TYPES:
        raise ValueError("El descuento debe ser porcentaje, monto fijo o ninguno.")
    duration = (raw.get("discount_duration") or "once").strip().lower()
    if duration not in _DURATIONS:
        raise ValueError("La duración del descuento no es válida.")
    scope = (raw.get("commission_scope") or "first_payment").strip().lower()
    if scope not in _SCOPES:
        raise ValueError("La comisión debe ser de la primera venta o de cada renovación.")
    try:
        percent = int(raw.get("discount_percent") or 0)
        amount = int(raw.get("discount_amount_cents") or 0)
        months = int(raw.get("discount_duration_months") or 0)
        commission = int(raw.get("commission_percent") or 0)
    except (TypeError, ValueError) as e:
        raise ValueError("Los números del descuento y de la comisión tienen que ser enteros.") from e
    if percent < 0 or percent > 100 or commission < 0 or commission > 100:
        raise ValueError("El porcentaje tiene que estar entre 0 y 100.")
    if amount < 0:
        raise ValueError("El monto del descuento no puede ser negativo.")
    if discount_type == "percentage" and percent == 0:
        discount_type = "none"
    if discount_type == "fixed_usd" and amount == 0:
        discount_type = "none"
    if discount_type == "none":
        percent = 0
        amount = 0
    if discount_type != "none" and duration == "repeating" and months < 1:
        raise ValueError("Indica cuántos meses dura el descuento.")
    if months < 0 or months > 36:
        raise ValueError("Los meses del descuento tienen que estar entre 1 y 36.")
    signup_plan = (raw.get("signup_plan") or "").strip().lower()
    if signup_plan not in ("", PLAN_CORTESIA):
        raise ValueError("El acceso de alta tiene que ser el plan Inicial incluido o ninguno.")
    active = bool(raw.get("active", True))
    return {
        "slug": slug,
        "active": active,
        "discount_type": discount_type,
        "discount_percent": percent or None,
        "discount_amount_cents": amount or None,
        "discount_duration": duration if discount_type != "none" else "once",
        "discount_duration_months": months if duration == "repeating" and discount_type != "none" else None,
        "commission_percent": commission,
        "commission_scope": scope,
        "signup_plan": signup_plan,
    }


def _apply_fields(partner: ReferralPartner, data: dict) -> None:
    partner.slug = data["slug"]
    partner.active = data["active"]
    partner.discount_type = data["discount_type"]
    partner.discount_percent = data["discount_percent"]
    partner.discount_amount_cents = data["discount_amount_cents"]
    partner.discount_duration = data["discount_duration"]
    partner.discount_duration_months = data["discount_duration_months"]
    partner.commission_percent = data["commission_percent"]
    partner.commission_scope = data["commission_scope"]
    partner.signup_plan = data["signup_plan"]
    partner.updated_at = datetime.now(timezone.utc)


def _manual_coupon(raw: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """(id UUID, código). pacs20 es un código. Un UUID es el ID interno de Polar."""
    clean = (raw or "").strip()
    if not clean:
        return None, None
    if _UUID_RE.match(clean):
        return clean, None
    if len(clean) > 64 or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]*$", clean):
        raise ValueError("Pega el código del cupón, por ejemplo pacs20.")
    return None, clean


def _sync_polar_discount(
    partner: ReferralPartner,
    previous: Optional[tuple],
    previous_polar_id: Optional[str],
    manual_id: Optional[str],
    manual_code: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    """
    Si hay un código o un ID pegado a mano, no llama a Polar.
    Si no, intenta crear el cupón. Un token vencido no impide guardar el referido.
    Devuelve (id anterior para borrar, aviso).
    """
    wants = _wants_discount(
        {
            "discount_type": partner.discount_type,
            "discount_percent": partner.discount_percent,
            "discount_amount_cents": partner.discount_amount_cents,
        }
    )
    old_id = (previous_polar_id or "").strip() or None
    if not wants:
        partner.polar_discount_id = None
        partner.polar_discount_code = None
        return old_id, None
    if manual_id or manual_code:
        if manual_id:
            if manual_id != old_id:
                partner.polar_discount_code = None
            partner.polar_discount_id = manual_id
        else:
            partner.polar_discount_id = None
            partner.polar_discount_code = manual_code
        return None, None
    current = _discount_signature(partner)
    if previous == current and old_id:
        partner.polar_discount_id = old_id
        return None, None
    from app.billing.polar_discounts import create_discount

    code = "REF" + uuid.uuid4().hex[:12].upper()
    try:
        created = create_discount(
            name=f"Referido {partner.slug}"[:120],
            code=code,
            discount_type=partner.discount_type,
            duration=partner.discount_duration,
            percent=float(partner.discount_percent) if partner.discount_type == "percentage" else None,
            amount_cents_usd=int(partner.discount_amount_cents) if partner.discount_type == "fixed_usd" else None,
            duration_in_months=partner.discount_duration_months if partner.discount_duration == "repeating" else None,
        )
    except Exception:
        logger.warning("No se pudo crear el cupón Polar del referido %s", partner.slug, exc_info=True)
        partner.polar_discount_id = old_id
        if not old_id:
            partner.polar_discount_code = None
        return None, (
            "El referido se guardó. Polar no creó el cupón. "
            "Crea el descuento en Polar y pega el código, por ejemplo pacs20."
        )
    new_id = _as_text((created or {}).get("id") if isinstance(created, dict) else "")[:64]
    new_code = _as_text((created or {}).get("code") if isinstance(created, dict) else "")[:64] or code
    if not new_id:
        partner.polar_discount_id = old_id
        return None, "El referido se guardó. Polar no devolvió el cupón. Pega el código a mano."
    partner.polar_discount_id = new_id
    partner.polar_discount_code = new_code
    if old_id and old_id != new_id:
        return old_id, None
    return None, None


def _delete_polar_quiet(discount_id: Optional[str]) -> None:
    did = (discount_id or "").strip()
    if not did:
        return
    try:
        from app.billing.polar_discounts import delete_discount

        delete_discount(did)
    except Exception:
        logger.warning("No se pudo borrar el cupón Polar %s", did, exc_info=True)


def save_partner(db: Session, *, user_id: str, fields: dict, partner: Optional[ReferralPartner] = None) -> ReferralPartner:
    data = validate_partner_fields(fields)
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise ValueError("No encontramos ese usuario.")
    slug_owner = db.query(ReferralPartner).filter(ReferralPartner.slug == data["slug"]).first()
    if slug_owner and (partner is None or slug_owner.id != partner.id):
        raise ValueError("Ese link ya lo usa otro referido.")
    is_new = partner is None
    if is_new:
        existing = partner_for_user(db, user_id)
        if existing:
            raise ValueError("Ese usuario ya es referido. Edítalo en la lista.")
        partner = ReferralPartner(user_id=user_id)
        db.add(partner)
    previous = None if is_new else _discount_signature(partner)
    previous_polar_id = None if is_new else partner.polar_discount_id
    manual_id, manual_code = _manual_coupon(fields.get("polar_discount_id"))
    _apply_fields(partner, data)
    stale_id, warning = _sync_polar_discount(partner, previous, previous_polar_id, manual_id, manual_code)
    new_polar_id = (partner.polar_discount_id or "").strip()
    try:
        db.commit()
    except Exception:
        db.rollback()
        if new_polar_id and new_polar_id != (previous_polar_id or "") and not manual_id:
            _delete_polar_quiet(new_polar_id)
        raise
    db.refresh(partner)
    partner.polar_warning = warning
    if stale_id and not manual_id:
        _delete_polar_quiet(stale_id)
    return partner


def mark_commission_paid(db: Session, commission_id: str) -> ReferralCommission:
    row = db.query(ReferralCommission).filter(ReferralCommission.id == commission_id).first()
    if row is None:
        raise ValueError("No encontramos esa comisión.")
    if row.status != "paid":
        row.status = "paid"
        row.paid_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
    return row


def _discount_public(partner: ReferralPartner) -> Optional[dict]:
    if (partner.discount_type or "none") == "none":
        return None
    if partner.discount_type == "percentage" and not partner.discount_percent:
        return None
    if partner.discount_type == "fixed_usd" and not partner.discount_amount_cents:
        return None
    return {
        "type": partner.discount_type,
        "percent": partner.discount_percent,
        "amount_cents": partner.discount_amount_cents,
        "duration": partner.discount_duration,
        "months": partner.discount_duration_months,
    }


def _money_buckets(rows: list[ReferralCommission], status: str) -> list[dict]:
    totals: dict[str, int] = {}
    for row in rows:
        if row.status != status:
            continue
        cur = (row.currency or "USD").upper()
        totals[cur] = totals.get(cur, 0) + int(row.commission_cents or 0)
    return [{"currency": cur, "cents": cents} for cur, cents in sorted(totals.items())]


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def partner_stats(db: Session, partner: ReferralPartner) -> dict:
    events = db.query(ReferralEvent).filter(ReferralEvent.partner_id == partner.id).all()
    commissions = (
        db.query(ReferralCommission)
        .filter(ReferralCommission.partner_id == partner.id)
        .order_by(ReferralCommission.created_at.desc())
        .all()
    )
    clicks = sum(1 for e in events if e.kind == "click")
    signups = sum(1 for e in events if e.kind == "signup")
    apple_sales = sum(1 for e in events if e.kind == "sale" and e.source == "apple")
    return {
        "clicks": clicks,
        "signups": signups,
        "sales": len(commissions) + apple_sales,
        "commission_pending": _money_buckets(commissions, "pending"),
        "commission_paid": _money_buckets(commissions, "paid"),
    }


def partner_summary(db: Session, partner: ReferralPartner, user: Optional[User] = None) -> dict:
    if user is None:
        user = db.query(User).filter(User.id == partner.user_id).first()
    stats = partner_stats(db, partner)
    return {
        "id": partner.id,
        "user_id": partner.user_id,
        "email": user.email if user else "",
        "name": user.name if user else "",
        "slug": partner.slug,
        "link": referral_link(partner.slug),
        "active": bool(partner.active),
        "discount_type": partner.discount_type,
        "discount_percent": partner.discount_percent,
        "discount_amount_cents": partner.discount_amount_cents,
        "discount_duration": partner.discount_duration,
        "discount_duration_months": partner.discount_duration_months,
        "polar_discount_id": partner.polar_discount_id,
        "polar_discount_code": partner.polar_discount_code,
        "commission_percent": partner.commission_percent,
        "commission_scope": partner.commission_scope,
        "signup_plan": partner.signup_plan or "",
        "created_at": _iso(partner.created_at),
        **stats,
    }


def list_partners(db: Session) -> list[dict]:
    partners = db.query(ReferralPartner).order_by(ReferralPartner.created_at.desc()).all()
    if not partners:
        return []
    users = {
        u.id: u
        for u in db.query(User).filter(User.id.in_([p.user_id for p in partners])).all()
    }
    return [partner_summary(db, p, users.get(p.user_id)) for p in partners]


def partner_detail(db: Session, partner_id: str) -> Optional[dict]:
    partner = db.query(ReferralPartner).filter(ReferralPartner.id == partner_id).first()
    if partner is None:
        return None
    summary = partner_summary(db, partner)
    signup_events = (
        db.query(ReferralEvent)
        .filter(ReferralEvent.partner_id == partner.id, ReferralEvent.kind == "signup")
        .order_by(ReferralEvent.created_at.desc())
        .all()
    )
    user_ids = {e.user_id for e in signup_events if e.user_id}
    commissions = (
        db.query(ReferralCommission)
        .filter(ReferralCommission.partner_id == partner.id)
        .order_by(ReferralCommission.created_at.desc())
        .all()
    )
    user_ids.update(c.user_id for c in commissions)
    apple = (
        db.query(ReferralEvent)
        .filter(
            ReferralEvent.partner_id == partner.id,
            ReferralEvent.kind == "sale",
            ReferralEvent.source == "apple",
        )
        .all()
    )
    user_ids.update(e.user_id for e in apple if e.user_id)
    emails = {
        u.id: u.email
        for u in db.query(User).filter(User.id.in_(list(user_ids) or [""])).all()
    }
    summary["registrations"] = [
        {
            "user_id": e.user_id,
            "email": emails.get(e.user_id or "", ""),
            "created_at": _iso(e.created_at),
        }
        for e in signup_events
    ]
    sales = [
        {
            "id": c.id,
            "user_id": c.user_id,
            "email": emails.get(c.user_id, ""),
            "source": "polar",
            "plan_code": c.plan_code,
            "amount_cents": c.amount_cents,
            "commission_cents": c.commission_cents,
            "currency": c.currency,
            "status": c.status,
            "created_at": _iso(c.created_at),
            "paid_at": _iso(c.paid_at),
        }
        for c in commissions
    ]
    sales.extend(
        {
            "id": e.id,
            "user_id": e.user_id,
            "email": emails.get(e.user_id or "", ""),
            "source": "apple",
            "plan_code": None,
            "amount_cents": None,
            "commission_cents": None,
            "currency": None,
            "status": None,
            "created_at": _iso(e.created_at),
            "paid_at": None,
        }
        for e in apple
    )
    sales.sort(key=lambda row: row["created_at"] or "", reverse=True)
    summary["sales_detail"] = sales
    return summary


def my_referral(db: Session, user: User) -> Optional[dict]:
    partner = partner_for_user(db, user.id)
    if partner is None:
        return None
    summary = partner_summary(db, partner, user)
    commissions = (
        db.query(ReferralCommission)
        .filter(ReferralCommission.partner_id == partner.id)
        .order_by(ReferralCommission.created_at.desc())
        .all()
    )
    apple = (
        db.query(ReferralEvent)
        .filter(
            ReferralEvent.partner_id == partner.id,
            ReferralEvent.kind == "sale",
            ReferralEvent.source == "apple",
        )
        .all()
    )
    sales = [
        {
            "source": "polar",
            "plan_code": c.plan_code,
            "amount_cents": c.amount_cents,
            "commission_cents": c.commission_cents,
            "currency": c.currency,
            "status": c.status,
            "created_at": _iso(c.created_at),
        }
        for c in commissions
    ]
    sales.extend(
        {
            "source": "apple",
            "plan_code": None,
            "amount_cents": None,
            "commission_cents": None,
            "currency": None,
            "status": None,
            "created_at": _iso(e.created_at),
        }
        for e in apple
    )
    sales.sort(key=lambda row: row["created_at"] or "", reverse=True)
    return {
        "slug": summary["slug"],
        "active": summary["active"],
        "link": summary["link"],
        "discount": _discount_public(partner),
        "commission_percent": summary["commission_percent"],
        "commission_scope": summary["commission_scope"],
        "clicks": summary["clicks"],
        "signups": summary["signups"],
        "sales": summary["sales"],
        "commission_pending": summary["commission_pending"],
        "commission_paid": summary["commission_paid"],
        "sales_detail": sales,
    }


def search_users(db: Session, q: str, limit: int = 15) -> list[dict]:
    term = (q or "").strip()
    if len(term) < 2:
        return []
    like = f"%{term.lower()}%"
    rows = (
        db.query(User)
        .filter((User.email.ilike(like)) | (User.name.ilike(like)))
        .order_by(User.created_at.desc())
        .limit(limit)
        .all()
    )
    partner_ids = {
        p.user_id
        for p in db.query(ReferralPartner).filter(ReferralPartner.user_id.in_([u.id for u in rows] or [""])).all()
    }
    return [
        {
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "is_referrer": u.id in partner_ids,
        }
        for u in rows
    ]


def fields_from_body(body: Any) -> dict:
    return {
        "slug": getattr(body, "slug", None),
        "active": getattr(body, "active", True),
        "discount_type": getattr(body, "discount_type", None),
        "discount_percent": getattr(body, "discount_percent", None),
        "discount_amount_cents": getattr(body, "discount_amount_cents", None),
        "discount_duration": getattr(body, "discount_duration", None),
        "discount_duration_months": getattr(body, "discount_duration_months", None),
        "commission_percent": getattr(body, "commission_percent", None),
        "commission_scope": getattr(body, "commission_scope", None),
        "polar_discount_id": getattr(body, "polar_discount_id", None),
        "signup_plan": getattr(body, "signup_plan", None),
    }
