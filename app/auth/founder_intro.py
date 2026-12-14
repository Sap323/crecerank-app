"""
Mail del fundador, una hora después del registro.

Va por Resend, no por MailerLite. El asunto y el cuerpo usan la marca de esa
cuenta (nombre y web). El enlace a Cal.com lleva el id del usuario; el webhook
BOOKING_CREATED anota si reservaron a partir de ese mail.

POST /internal/cron/founder-intro  (header X-Cron-Secret).
Requiere FOUNDER_INTRO_CRON_ENABLED=1.
Programar cada 15 minutos.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.auth.models import User
from app.dashboard.ahrefs_client import domain_from_brand_url
from app.plans import PLAN_EQUIPO, is_platform_admin, stored_plan
from app.setup.context import list_user_brands
from app.setup.models import Brand

logger = logging.getLogger(__name__)

UY = ZoneInfo("America/Montevideo")
TEMPLATE = "founder_intro"
CAL_BOOKING_URL = "https://cal.com/crecerank/demo"
MIN_HOURS_AFTER_SIGNUP = 1.0
MAX_HOURS_AFTER_SIGNUP = 48.0


def founder_intro_cron_enabled() -> bool:
    return (os.getenv("FOUNDER_INTRO_CRON_ENABLED") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def calcom_webhook_secret() -> str:
    return (os.getenv("CALCOM_WEBHOOK_SECRET") or "").strip()


def cal_api_key() -> str:
    return (os.getenv("CAL_API_KEY") or os.getenv("CALCOM_API_KEY") or "").strip()


def verify_calcom_signature(secret: str, body: bytes, header: str) -> bool:
    """HMAC-SHA256 hex del body crudo. Cal.com lo manda en X-Cal-Signature-256."""
    got = (header or "").strip().lower()
    if got.startswith("sha256="):
        got = got[7:]
    if not secret or not got:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return secrets.compare_digest(expected, got)


def _now(now: Optional[datetime] = None) -> datetime:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current


def hours_since_signup(user: User, now: Optional[datetime] = None) -> Optional[float]:
    created = getattr(user, "created_at", None)
    if created is None:
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (_now(now) - created).total_seconds() / 3600.0


def brand_for_founder_intro(db: Session, user: User) -> Optional[Brand]:
    """Marca activa si tiene web; si no, la primera marca propia con URL."""
    brands = [b for b in list_user_brands(db, user.id) if (getattr(b, "url", None) or "").strip()]
    if not brands:
        return None
    active = getattr(user, "active_brand_id", None)
    for brand in brands:
        if brand.id == active:
            return brand
    return brands[0]


def company_and_web(brand: Brand) -> Tuple[str, str]:
    web = domain_from_brand_url(getattr(brand, "url", "") or "")
    company = (getattr(brand, "official_name", None) or "").strip() or web
    return company, web


def booking_url_for(user: User) -> str:
    """Link de Cal.com con el mail, el nombre y el id, para saber quién reservó."""
    params = {
        "utm_source": "crecerank",
        "utm_medium": "email",
        "utm_campaign": TEMPLATE,
        "utm_content": str(user.id),
    }
    name = (getattr(user, "name", None) or "").strip()
    email = (getattr(user, "email", None) or "").strip()
    if name:
        params["name"] = name
    if email:
        params["email"] = email
    meta = f"metadata[source]={quote(TEMPLATE)}&metadata[user_id]={quote(str(user.id))}"
    return f"{CAL_BOOKING_URL}?{urlencode(params)}&{meta}"


def founder_intro_subject(company: str) -> str:
    return f"Tengo mi agenda abierta para ti y {company}"


def build_founder_intro_email(user: User, *, company: str, web: str) -> Tuple[str, str, str]:
    url = booking_url_for(user)
    subject = founder_intro_subject(company)
    text = (
        "Hola, soy Sebastián, fundador de CreceRank.\n\n"
        "Quiero que le saques el máximo provecho a CreceRank. Si te sirve, charlamos 15 minutos "
        f"y vemos cómo hacer que {web} aparezca más en las respuestas de la IA.\n\n"
        f"Elegir un horario: {url}\n\n"
        "Saludos,\n"
        "Sebastián"
    )
    href = escape(url, quote=True)
    web_html = escape(web)
    html = f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">
<tr>
<td style="padding:0;margin:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-size:15px;line-height:1.55;color:#222222;">
<p style="margin:0 0 16px 0;">Hola, soy Sebastián, fundador de CreceRank.</p>
<p style="margin:0 0 16px 0;">Quiero que le saques el máximo provecho a CreceRank. Si te sirve, charlamos 15 minutos y vemos cómo hacer que {web_html} aparezca más en las respuestas de la IA.</p>
<p style="margin:0 0 16px 0;"><a href="{href}" style="color:#155eef;text-decoration:underline;">Elegir un horario</a></p>
<p style="margin:0;">Saludos,<br>Sebastián</p>
</td>
</tr>
</table>
</body>
</html>"""
    return subject, html, text


def skip_reason_for_founder_intro(
    user: User,
    *,
    brand: Optional[Brand],
    now: Optional[datetime] = None,
) -> Optional[str]:
    """None = hay que mandar."""
    if getattr(user, "founder_intro_sent_at", None) is not None:
        return "already_sent"
    email = (getattr(user, "email", None) or "").strip()
    if "@" not in email:
        return "no_email"
    if is_platform_admin(user) or stored_plan(user) == PLAN_EQUIPO:
        return "admin_or_equipo"
    hours = hours_since_signup(user, now)
    if hours is None:
        return "no_created_at"
    if hours < MIN_HOURS_AFTER_SIGNUP:
        return "too_soon"
    if hours > MAX_HOURS_AFTER_SIGNUP:
        return "too_old"
    if brand is None:
        return "no_brand"
    company, web = company_and_web(brand)
    if not company or not web:
        return "no_brand"
    return None


def list_founder_intro_candidates(db: Session, now: Optional[datetime] = None) -> List[User]:
    current = _now(now)
    oldest = current - timedelta(hours=MAX_HOURS_AFTER_SIGNUP)
    newest = current - timedelta(hours=MIN_HOURS_AFTER_SIGNUP)
    return (
        db.query(User)
        .filter(
            User.founder_intro_sent_at.is_(None),
            User.created_at.isnot(None),
            User.created_at >= oldest,
            User.created_at <= newest,
        )
        .order_by(User.created_at.asc())
        .all()
    )


def scheduled_send_at(user: User) -> Optional[datetime]:
    created = getattr(user, "created_at", None)
    if created is None:
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return created + timedelta(hours=MIN_HOURS_AFTER_SIGNUP)


def run_founder_intro_cron(
    db: Session,
    *,
    dry_run: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    current = _now(now)
    booking_sync: Optional[Dict[str, Any]] = None
    if not dry_run:
        booking_sync = sync_founder_intro_bookings(db)
    if not founder_intro_cron_enabled() and not dry_run:
        return {
            "ok": True,
            "skipped": True,
            "reason": "Set FOUNDER_INTRO_CRON_ENABLED=1",
            "bookings": booking_sync,
        }

    from app.auth.email_resend import send_email

    skipped: Dict[str, int] = {}
    queued: List[Dict[str, str]] = []
    sent = 0
    failed = 0
    for user in list_founder_intro_candidates(db, current):
        brand = brand_for_founder_intro(db, user)
        reason = skip_reason_for_founder_intro(user, brand=brand, now=current)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        company, web = company_and_web(brand)
        subject, html, text = build_founder_intro_email(user, company=company, web=web)
        queued.append(
            {
                "user_id": user.id,
                "email": user.email,
                "company": company,
                "web": web,
                "subject": subject,
            }
        )
        if dry_run:
            continue
        ok = send_email(
            user.email,
            subject,
            html,
            text,
            tags=[{"name": "template", "value": TEMPLATE}],
        )
        if not ok:
            failed += 1
            skipped["send_failed"] = skipped.get("send_failed", 0) + 1
            logger.warning("founder-intro: falló el envío a %s", user.email)
            continue
        user.founder_intro_sent_at = datetime.now(timezone.utc)
        db.commit()
        sent += 1

    return {
        "ok": True,
        "skipped": False,
        "dry_run": dry_run,
        "sent": sent,
        "failed": failed,
        "queued": len(queued),
        "recipients": queued[:40],
        "skipped_by_reason": skipped,
        "bookings": booking_sync,
    }


def _fetch_cal_bookings() -> List[dict]:
    """Reservas recientes de la cuenta. Cal.com bloquea clientes sin User-Agent."""
    import httpx

    key = cal_api_key()
    headers = {
        "Authorization": f"Bearer {key}",
        "cal-api-version": "2024-08-13",
        "Accept": "application/json",
        "User-Agent": "CreceRank/1.0",
    }
    rows: List[dict] = []
    skip = 0
    with httpx.Client(timeout=30.0) as client:
        for _ in range(5):
            response = client.get(
                "https://api.cal.com/v2/bookings",
                headers=headers,
                params=[
                    ("status", "upcoming"),
                    ("status", "past"),
                    ("status", "cancelled"),
                    ("take", "100"),
                    ("skip", str(skip)),
                    ("sortCreated", "desc"),
                ],
            )
            response.raise_for_status()
            body = response.json()
            chunk = body.get("data") if isinstance(body, dict) else None
            if not isinstance(chunk, list) or not chunk:
                break
            rows.extend(row for row in chunk if isinstance(row, dict))
            page = body.get("pagination") if isinstance(body, dict) else None
            if not isinstance(page, dict) or not page.get("hasNextPage"):
                break
            skip += len(chunk)
    return rows


def _event_for_cal_booking(row: dict) -> str:
    status = str(row.get("status") or "").lower()
    if status in ("cancelled", "canceled", "rejected"):
        return "BOOKING_CANCELLED"
    return "BOOKING_CREATED"


def sync_founder_intro_bookings(db: Session) -> Dict[str, Any]:
    """Cruza las reservas de Cal.com con quien recibió el mail del fundador."""
    if not cal_api_key():
        return {"ok": True, "skipped": True, "reason": "CAL_API_KEY no configurada"}
    try:
        rows = _fetch_cal_bookings()
    except Exception as exc:
        logger.warning("founder-intro: no se pudieron leer las reservas de Cal.com: %s", exc)
        return {"ok": False, "error": str(exc)[:200]}
    recorded = 0
    for row in rows:
        result = apply_calcom_webhook(
            db,
            {"triggerEvent": _event_for_cal_booking(row), "payload": row},
        )
        if result.get("recorded") and result.get("reason") != "idempotent":
            recorded += 1
    return {"ok": True, "seen": len(rows), "recorded": recorded}


def _payload_dict(body: Any) -> Dict[str, Any]:
    if isinstance(body, dict):
        inner = body.get("payload")
        if isinstance(inner, dict):
            return inner
        return body
    return {}


def _meta(payload: Dict[str, Any]) -> Dict[str, Any]:
    meta = payload.get("metadata")
    return meta if isinstance(meta, dict) else {}


def _attendee_email(payload: Dict[str, Any]) -> str:
    attendees = payload.get("attendees") or []
    if isinstance(attendees, list):
        for row in attendees:
            if isinstance(row, dict):
                email = str(row.get("email") or "").strip()
                if email:
                    return email
    responses = payload.get("responses")
    if isinstance(responses, dict):
        email_field = responses.get("email")
        if isinstance(email_field, dict):
            return str(email_field.get("value") or "").strip()
        if isinstance(email_field, str):
            return email_field.strip()
    return ""


def _attributed_user_id(payload: Dict[str, Any]) -> str:
    meta = _meta(payload)
    campaign = str(meta.get("utm_campaign") or payload.get("utm_campaign") or "").strip()
    source = str(meta.get("source") or "").strip()
    user_id = str(meta.get("user_id") or meta.get("utm_content") or payload.get("utm_content") or "").strip()
    if campaign == TEMPLATE or source == TEMPLATE or user_id:
        return user_id
    return ""


def _find_user(db: Session, *, user_id: str, email: str) -> Optional[User]:
    if user_id:
        row = db.query(User).filter(User.id == user_id).first()
        if row is not None:
            return row
    if email and "@" in email:
        return db.query(User).filter(User.email.ilike(email)).first()
    return None


def founder_intro_upcoming_rows(
    db: Session,
    now: Optional[datetime] = None,
    days_ahead: int = 7,
) -> List[Dict[str, Any]]:
    """Quién recibiría el mail del fundador. Vacío si el cron no está habilitado."""
    if not founder_intro_cron_enabled():
        return []
    current = _now(now)
    horizon = current + timedelta(days=max(0, days_ahead))
    oldest = current - timedelta(hours=MAX_HOURS_AFTER_SIGNUP)
    newest = horizon - timedelta(hours=MIN_HOURS_AFTER_SIGNUP)
    users = (
        db.query(User)
        .filter(
            User.founder_intro_sent_at.is_(None),
            User.created_at.isnot(None),
            User.created_at >= oldest,
            User.created_at <= newest,
        )
        .order_by(User.created_at.asc())
        .all()
    )
    rows: List[Dict[str, Any]] = []
    for user in users:
        send_at = scheduled_send_at(user)
        if send_at is None or send_at > horizon:
            continue
        when = send_at if send_at > current else current
        brand = brand_for_founder_intro(db, user)
        if skip_reason_for_founder_intro(user, brand=brand, now=when):
            continue
        company, web = company_and_web(brand)
        local = send_at.astimezone(UY)
        rows.append(
            {
                "send_on": local.date().isoformat(),
                "send_at": local.strftime("%H:%M"),
                "campaign": TEMPLATE,
                "template": TEMPLATE,
                "kind": TEMPLATE,
                "user_id": user.id,
                "to_email": user.email,
                "name": (user.name or "").strip() or None,
                "subject": founder_intro_subject(company),
                "company": company,
                "web": web,
                "cal_booked": getattr(user, "founder_intro_booked_at", None) is not None,
            }
        )
    return rows


def apply_calcom_webhook(db: Session, body: Any) -> Dict[str, Any]:
    """
    Anota la reserva si el evento viene del mail del fundador.
    Cal.com: triggerEvent BOOKING_CREATED / BOOKING_RESCHEDULED / BOOKING_CANCELLED.
    """
    if not isinstance(body, dict):
        return {"ok": True, "recorded": False, "reason": "payload"}
    event = str(body.get("triggerEvent") or body.get("type") or "").strip().upper()
    payload = _payload_dict(body)
    uid = str(payload.get("uid") or payload.get("bookingId") or "").strip()[:128]
    email = _attendee_email(payload)
    meta = _meta(payload)
    user_id = _attributed_user_id(payload)
    from_link = bool(user_id) or str(meta.get("utm_campaign") or "") == TEMPLATE or str(meta.get("source") or "") == TEMPLATE
    user = _find_user(db, user_id=user_id, email=email)
    if user is None:
        return {"ok": True, "recorded": False, "reason": "user"}
    if not from_link and getattr(user, "founder_intro_sent_at", None) is None:
        return {"ok": True, "recorded": False, "reason": "not_from_email"}

    if event in ("BOOKING_CREATED", "BOOKING_RESCHEDULED", "BOOKING_PAID"):
        if uid and getattr(user, "founder_intro_booking_uid", None) == uid and getattr(user, "founder_intro_booked_at", None):
            return {"ok": True, "recorded": True, "reason": "idempotent", "user_id": user.id}
        user.founder_intro_booked_at = datetime.now(timezone.utc)
        if uid:
            user.founder_intro_booking_uid = uid
        db.commit()
        _audit_booking(user, action="founder_intro.booked", uid=uid, email=email)
        return {"ok": True, "recorded": True, "user_id": user.id, "event": event}

    if event == "BOOKING_CANCELLED" and uid and getattr(user, "founder_intro_booking_uid", None) == uid:
        user.founder_intro_booked_at = None
        user.founder_intro_booking_uid = None
        db.commit()
        _audit_booking(user, action="founder_intro.booking_cancelled", uid=uid, email=email)
        return {"ok": True, "recorded": True, "user_id": user.id, "event": event}

    return {"ok": True, "recorded": False, "reason": "ignored", "event": event}


def _audit_booking(user: User, *, action: str, uid: str, email: str) -> None:
    try:
        from app.audit.service import record_audit_event

        record_audit_event(
            category="email",
            action=action,
            actor_user_id=user.id,
            subject_user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            detail={"booking_uid": uid or None, "attendee_email": email or None, "source": TEMPLATE},
        )
    except Exception:
        logger.debug("founder-intro: no se pudo auditar %s", action, exc_info=True)
