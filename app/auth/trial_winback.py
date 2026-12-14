"""
Mails al ciclo de la prueba gratis (plan prueba).

  ending_tomorrow  — vence mañana (calendario Uruguay)
  expired_d2       — se venció hace 2 días
  expired_d14      — se venció hace 14 días

Una vez por usuario y por mail. Sigue en plan prueba (si pagó, no se manda).

POST /internal/cron/trial-winback  (header X-Cron-Secret).
Requiere TRIAL_WINBACK_CRON_ENABLED=1.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.auth.email_resend import (
    KIND_TRIAL_ENDING,
    KIND_TRIAL_EXPIRED_D14,
    KIND_TRIAL_EXPIRED_D2,
    send_trial_winback_email,
)
from app.auth.models import User
from app.plans import PLAN_EQUIPO, PLAN_PRUEBA, is_platform_admin, stored_plan, trial_end_utc

logger = logging.getLogger(__name__)

UY = ZoneInfo("America/Montevideo")

KIND_BY_OFFSET = {
    1: KIND_TRIAL_ENDING,
    -2: KIND_TRIAL_EXPIRED_D2,
    -14: KIND_TRIAL_EXPIRED_D14,
}

SENT_ATTR = {
    KIND_TRIAL_ENDING: "trial_ending_nudge_sent_at",
    KIND_TRIAL_EXPIRED_D2: "trial_expired_d2_nudge_sent_at",
    KIND_TRIAL_EXPIRED_D14: "trial_expired_d14_nudge_sent_at",
}


def trial_winback_cron_enabled() -> bool:
    return (os.getenv("TRIAL_WINBACK_CRON_ENABLED") or "").strip().lower() in (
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


def trial_calendar_offset_days(user: User, now: Optional[datetime] = None) -> Optional[int]:
    """Días hasta el fin de prueba (UY). 1 = mañana; 0 = hoy; negativo = ya venció."""
    end = trial_end_utc(user)
    if end is None:
        return None
    return (end.astimezone(UY).date() - _now_uy(now).date()).days


def _competitor_display_name(row: dict) -> str:
    for key in ("name", "display_name", "brand", "label"):
        val = (row.get(key) or "").strip()
        if val:
            return val[:60]
    return ""


def _iter_competitor_rows(summary: Optional[dict]) -> List[dict]:
    if not isinstance(summary, dict):
        return []
    out: List[dict] = []
    raw = summary.get("competitors")
    if isinstance(raw, list):
        out.extend(r for r in raw if isinstance(r, dict))
    by_prompt = summary.get("competitors_by_prompt")
    if isinstance(by_prompt, dict):
        for rows in by_prompt.values():
            if isinstance(rows, list):
                out.extend(r for r in rows if isinstance(r, dict))
    return out


def pick_top_rival_name(summary: Optional[dict]) -> Optional[str]:
    best_name = None
    best_vis = -1.0
    for row in _iter_competitor_rows(summary):
        if row.get("is_own_brand"):
            continue
        name = _competitor_display_name(row)
        if not name:
            continue
        try:
            vis = float(row.get("visibility_pct") or 0)
        except (TypeError, ValueError):
            vis = 0.0
        if vis > best_vis:
            best_vis = vis
            best_name = name
    return best_name


def _brand_ids_for_user(db: Session, user_id: str) -> List[str]:
    from app.setup.models import Brand, BrandMember

    owned = [bid for (bid,) in db.query(Brand.id).filter(Brand.user_id == user_id).all()]
    if owned:
        return owned
    return [bid for (bid,) in db.query(BrandMember.brand_id).filter(BrandMember.user_id == user_id).all()]


def rival_name_for_user(db: Session, user_id: str) -> Optional[str]:
    from app.dashboard.models import Scan

    brand_ids = _brand_ids_for_user(db, user_id)
    if not brand_ids:
        return None
    scan = (
        db.query(Scan)
        .filter(Scan.brand_id.in_(brand_ids), Scan.finished_at.isnot(None))
        .order_by(Scan.finished_at.desc())
        .first()
    )
    if scan is None:
        return None
    name = pick_top_rival_name(scan.summary if isinstance(scan.summary, dict) else None)
    if name:
        return name
    cache = getattr(scan, "panel_cache", None)
    if isinstance(cache, dict):
        core = cache.get("core") if isinstance(cache.get("core"), dict) else cache
        comps = core.get("competitors") if isinstance(core, dict) else None
        return pick_top_rival_name({"competitors": comps or []})
    return None


def winback_kind_for_offset(offset_days: Optional[int]) -> Optional[str]:
    if offset_days is None:
        return None
    return KIND_BY_OFFSET.get(offset_days)


def skip_reason_for_winback(
    user: User,
    *,
    kind: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Optional[str]:
    email = (getattr(user, "email", None) or "").strip()
    if not email or "@" not in email:
        return "no_email"
    if is_platform_admin(user) or stored_plan(user) == PLAN_EQUIPO:
        return "admin_or_equipo"
    if stored_plan(user) != PLAN_PRUEBA:
        return "not_trial"
    offset = trial_calendar_offset_days(user, now)
    resolved = kind or winback_kind_for_offset(offset)
    if not resolved:
        return "wrong_day"
    attr = SENT_ATTR.get(resolved)
    if attr and getattr(user, attr, None) is not None:
        return "already_sent"
    expected = {v: k for k, v in KIND_BY_OFFSET.items()}.get(resolved)
    if expected is None or offset != expected:
        return "wrong_day"
    return None


def list_winback_candidates(db: Session, now: Optional[datetime] = None) -> List[User]:
    current = _aware(now) or datetime.now(timezone.utc)
    oldest = current - timedelta(days=16)
    newest = current + timedelta(days=2)
    return (
        db.query(User)
        .filter(
            User.plan == PLAN_PRUEBA,
            User.trial_ends_at.isnot(None),
            User.trial_ends_at >= oldest,
            User.trial_ends_at <= newest,
        )
        .order_by(User.trial_ends_at.asc())
        .all()
    )


def _mark_sent(user: User, kind: str) -> None:
    attr = SENT_ATTR.get(kind)
    if attr:
        setattr(user, attr, datetime.now(timezone.utc))


def run_trial_winback_cron(
    db: Session,
    *,
    dry_run: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    now_uy = _now_uy(now)
    if not trial_winback_cron_enabled() and not dry_run:
        return {
            "ok": True,
            "skipped": True,
            "reason": "Set TRIAL_WINBACK_CRON_ENABLED=1",
            "weekday": now_uy.weekday(),
        }

    skipped: Dict[str, int] = {}
    queued: List[Dict[str, str]] = []
    sent = 0
    failed = 0

    for user in list_winback_candidates(db, now_uy):
        offset = trial_calendar_offset_days(user, now_uy)
        kind = winback_kind_for_offset(offset)
        reason = skip_reason_for_winback(user, kind=kind, now=now_uy)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        assert kind is not None
        rival = rival_name_for_user(db, user.id) if kind == KIND_TRIAL_EXPIRED_D14 else None
        queued.append({"user_id": user.id, "email": user.email, "kind": kind})
        if dry_run:
            continue
        ok = send_trial_winback_email(
            user.email,
            kind,
            name=user.name,
            rival_name=rival,
        )
        if not ok:
            failed += 1
            skipped["send_failed"] = skipped.get("send_failed", 0) + 1
            logger.warning("trial-winback: falló el envío a %s kind=%s", user.email, kind)
            continue
        _mark_sent(user, kind)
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
    }
