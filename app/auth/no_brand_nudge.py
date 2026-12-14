"""
Mails a quienes se registraron y no crearon ninguna marca.

Dos plantillas, según dónde se quedaron:
  never_started    — no cerraron el onboarding post-registro (ni siquiera vieron el form de URL)
  setup_abandoned  — vieron / saltaron el onboarding y no enviaron el paso 1 (no hay fila en brands)

Una sola vez por usuario, dentro de las primeras 24 h desde el alta.
El cron es horario (`0 * * * *` UTC): el primer tick después del registro
cae siempre en esa ventana. No saltea días de MailerLite.

POST /internal/cron/no-brand-nudge  (header X-Cron-Secret).
Requiere NO_BRAND_NUDGE_CRON_ENABLED=1.
Campaña única a cuentas viejas: ?backlog=true (ignora el tope de 24 h).
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.auth.email_resend import (
    KIND_NEVER_STARTED,
    KIND_SETUP_ABANDONED,
    send_no_brand_nudge_email,
)
from app.auth.models import User
from app.auth.service import user_owns_any_brand
from app.plans import PLAN_EQUIPO, has_active_subscription_access, is_platform_admin, stored_plan
from app.auth.email_resend import _email_app_url
from app.setup.brand_access import user_has_shared_brand_access

logger = logging.getLogger(__name__)

UY = ZoneInfo("America/Montevideo")

# Tope duro: el mail sale en el primer cron horario, siempre antes de cumplir 24 h.
MAX_HOURS_AFTER_SIGNUP = 24


def no_brand_nudge_cron_enabled() -> bool:
    return (os.getenv("NO_BRAND_NUDGE_CRON_ENABLED") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _now_uy(now: Optional[datetime] = None) -> datetime:
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(UY)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def nudge_kind_for_user(user: User) -> str:
    if getattr(user, "post_registration_onboarding_completed_at", None) is not None:
        return KIND_SETUP_ABANDONED
    return KIND_NEVER_STARTED


def hours_since_signup(user: User, now: Optional[datetime] = None) -> Optional[float]:
    created = _aware(getattr(user, "created_at", None))
    if created is None:
        return None
    current = _aware(now) or datetime.now(timezone.utc)
    return (current - created).total_seconds() / 3600.0


def next_nudge_cron_at(now: Optional[datetime] = None) -> datetime:
    """Próxima hora en punto UTC. El cron de producción es `0 * * * *`."""
    current = _aware(now) or datetime.now(timezone.utc)
    slot = current.replace(minute=0, second=0, microsecond=0)
    if slot <= current:
        slot += timedelta(hours=1)
    return slot


def skip_reason_for_nudge(
    user: User,
    *,
    owns_brand: bool,
    is_member: bool,
    now: Optional[datetime] = None,
    include_backlog: bool = False,
) -> Optional[str]:
    """None = hay que mandar. Si no, clave del motivo."""
    if getattr(user, "no_brand_nudge_sent_at", None) is not None:
        return "already_sent"
    email = (getattr(user, "email", None) or "").strip()
    if not email or "@" not in email:
        return "no_email"
    if is_platform_admin(user) or stored_plan(user) == PLAN_EQUIPO:
        return "admin_or_equipo"
    if not has_active_subscription_access(user):
        return "no_access"
    if owns_brand:
        return "has_brand"
    if is_member:
        return "brand_member"
    hours = hours_since_signup(user, now)
    if hours is None:
        return "no_created_at"
    if hours < 0:
        return "too_soon"
    if include_backlog:
        return None
    if hours > MAX_HOURS_AFTER_SIGNUP:
        return "too_old"
    return None


def _setup_url() -> str:
    return _email_app_url().rstrip("/") + "/setup"


def list_nudge_candidates(
    db: Session,
    now: Optional[datetime] = None,
    *,
    include_backlog: bool = False,
) -> List[User]:
    """Usuarios que todavía no recibieron el mail (cron: solo las últimas 24 h)."""
    q = db.query(User).filter(User.no_brand_nudge_sent_at.is_(None), User.created_at.isnot(None))
    if not include_backlog:
        current = _aware(now) or datetime.now(timezone.utc)
        oldest = current - timedelta(hours=MAX_HOURS_AFTER_SIGNUP)
        q = q.filter(User.created_at >= oldest)
    return q.order_by(User.created_at.asc()).all()


def run_no_brand_nudge_cron(
    db: Session,
    *,
    dry_run: bool = False,
    now: Optional[datetime] = None,
    include_backlog: bool = False,
) -> Dict[str, Any]:
    now_uy = _now_uy(now)
    if not no_brand_nudge_cron_enabled() and not dry_run:
        return {
            "ok": True,
            "skipped": True,
            "reason": "Set NO_BRAND_NUDGE_CRON_ENABLED=1",
            "weekday": now_uy.weekday(),
        }

    skipped: Dict[str, int] = {}
    queued: List[Dict[str, str]] = []
    sent = 0
    failed = 0
    users = list_nudge_candidates(db, now_uy, include_backlog=include_backlog)

    for user in users:
        owns = user_owns_any_brand(db, user.id)
        member = user_has_shared_brand_access(db, user.id)
        reason = skip_reason_for_nudge(
            user,
            owns_brand=owns,
            is_member=member,
            now=now_uy,
            include_backlog=include_backlog,
        )
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        kind = nudge_kind_for_user(user)
        queued.append({"user_id": user.id, "email": user.email, "kind": kind})
        if dry_run:
            continue
        ok = send_no_brand_nudge_email(
            user.email,
            kind,
            name=user.name,
            setup_url=_setup_url(),
        )
        if not ok:
            failed += 1
            skipped["send_failed"] = skipped.get("send_failed", 0) + 1
            logger.warning("no-brand-nudge: falló el envío a %s kind=%s", user.email, kind)
            continue
        user.no_brand_nudge_sent_at = datetime.now(timezone.utc)
        user.no_brand_nudge_kind = kind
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
        "weekday": now_uy.weekday(),
        "include_backlog": include_backlog,
    }
