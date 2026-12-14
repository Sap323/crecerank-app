"""
Cron del digest GEO: mié/vie (hora Uruguay), como máximo un mail por cliente al mes.

POST /internal/cron/geo-digest  (header X-Cron-Secret).
Requiere GEO_DIGEST_CRON_ENABLED=1.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth.models import User
from app.dashboard.geo_digest_email import DIGEST_SEND_WEEKDAYS, DIGEST_SEND_WEEKDAYS_PREFERRED, MAILERLITE_SKIP_DAYS
from app.dashboard.models import GeoDigestRun
from app.plans import is_platform_admin, user_eligible_for_weekly_auto_scan
from app.setup.context import list_user_brands
from app.setup.models import Brand

logger = logging.getLogger(__name__)

UY = ZoneInfo("America/Montevideo")
_batch_lock = threading.Lock()
_batch_running = False


def geo_digest_cron_enabled() -> bool:
    return (os.getenv("GEO_DIGEST_CRON_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")


def _now_uy(now: Optional[datetime] = None) -> datetime:
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(UY)


def digest_cron_weekday_ok(now: Optional[datetime] = None, *, preferred_only: bool = True) -> bool:
    wd = _now_uy(now).weekday()
    allowed = DIGEST_SEND_WEEKDAYS_PREFERRED if preferred_only else DIGEST_SEND_WEEKDAYS
    return wd in allowed


def days_since_signup(user: User, now: Optional[datetime] = None) -> Optional[int]:
    created = getattr(user, "created_at", None)
    if created is None:
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (_now_uy(now).date() - created.astimezone(UY).date()).days


def mailerlite_collision_today(user: User, now: Optional[datetime] = None) -> bool:
    days = days_since_signup(user, now)
    return days is not None and days in MAILERLITE_SKIP_DAYS


def _same_uy_day(dt: Optional[datetime], now: Optional[datetime] = None) -> bool:
    if dt is None:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(UY).date() == _now_uy(now).date()


def _month_start_uy(now: Optional[datetime] = None) -> datetime:
    n = _now_uy(now)
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _sent_in_this_month(dt: Optional[datetime], month_start: datetime) -> bool:
    if dt is None:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(UY) >= month_start


def _run_sent_this_month(run: GeoDigestRun, month_start: datetime) -> bool:
    if _sent_in_this_month(run.email_sent_at, month_start):
        return True
    for entry in run.email_log or []:
        if not isinstance(entry, dict) or entry.get("test") or entry.get("skipped"):
            continue
        sent_at = entry.get("sent_at")
        if not sent_at:
            continue
        try:
            parsed = datetime.fromisoformat(str(sent_at).replace("Z", "+00:00"))
        except ValueError:
            continue
        if _sent_in_this_month(parsed, month_start):
            return True
    return False


def users_sent_digest_this_month(
    db: Session,
    brand_owner: Dict[str, str],
    now: Optional[datetime] = None,
) -> set[str]:
    """Dueños que ya recibieron un digest real en el mes calendario de Uruguay."""
    if not brand_owner:
        return set()
    month_start = _month_start_uy(now)
    month_utc = month_start.astimezone(timezone.utc)
    rows = (
        db.query(GeoDigestRun)
        .filter(
            GeoDigestRun.brand_id.in_(list(brand_owner)),
            or_(GeoDigestRun.email_sent_at >= month_utc, GeoDigestRun.created_at >= month_utc),
        )
        .all()
    )
    sent: set[str] = set()
    for run in rows:
        if not _run_sent_this_month(run, month_start):
            continue
        owner = brand_owner.get(run.brand_id)
        if owner:
            sent.add(owner)
    return sent


def _sent_real_digest_today(db: Session, brand_id: str, now: Optional[datetime] = None) -> bool:
    rows = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand_id)
        .order_by(GeoDigestRun.created_at.desc())
        .limit(6)
        .all()
    )
    for r in rows:
        if _same_uy_day(r.email_sent_at, now):
            return True
        for e in r.email_log or []:
            if not isinstance(e, dict) or e.get("test") or e.get("skipped"):
                continue
            sent_at = e.get("sent_at")
            if not sent_at:
                continue
            try:
                parsed = datetime.fromisoformat(str(sent_at).replace("Z", "+00:00"))
            except ValueError:
                continue
            if _same_uy_day(parsed, now):
                return True
    return False


def _eligible_owned_brands(db: Session) -> List[tuple[User, Brand]]:
    users = db.query(User).order_by(User.created_at.asc()).all()
    out: List[tuple[User, Brand]] = []
    for user in users:
        if is_platform_admin(user) or not user_eligible_for_weekly_auto_scan(user):
            continue
        for brand in list_user_brands(db, user.id):
            if not (brand.url or "").strip():
                continue
            out.append((user, brand))
    return out


def digest_cron_candidates(
    db: Session, now: Optional[datetime] = None
) -> tuple[List[tuple[User, Brand]], Dict[str, int]]:
    """Marcas a las que ese día el cron les armaría el digest, y por qué se salteó al resto."""
    now_uy = _now_uy(now)
    skipped: Dict[str, int] = {}
    eligible = _eligible_owned_brands(db)
    brand_owner = {brand.id: user.id for user, brand in eligible if brand.id and user.id}
    already = users_sent_digest_this_month(db, brand_owner, now_uy)
    queued_users: set[str] = set()
    out: List[tuple[User, Brand]] = []
    ordered = sorted(
        eligible,
        key=lambda pair: (
            pair[0].id or "",
            0 if pair[1].id == getattr(pair[0], "active_brand_id", None) else 1,
            pair[1].id or "",
        ),
    )
    for user, brand in ordered:
        if user.id in already or user.id in queued_users:
            skipped["already_sent_this_month"] = skipped.get("already_sent_this_month", 0) + 1
            continue
        if mailerlite_collision_today(user, now_uy):
            skipped["mailerlite"] = skipped.get("mailerlite", 0) + 1
            continue
        email = (user.email or "").strip()
        if "@" not in email:
            skipped["no_owner_email"] = skipped.get("no_owner_email", 0) + 1
            continue
        if _sent_real_digest_today(db, brand.id, now_uy):
            skipped["already_sent_today"] = skipped.get("already_sent_today", 0) + 1
            continue
        queued_users.add(user.id)
        out.append((user, brand))
    return out, skipped


def run_geo_digest_cron(
    db: Session,
    *,
    dry_run: bool = False,
    force_weekday: bool = False,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Encola la corrida (un hilo). HTTP vuelve enseguida.
    Por marca: genera el digest y manda un solo tema al dueño.
    """
    from app.dashboard import geo_digest_service as svc

    now_uy = _now_uy(now)
    if not geo_digest_cron_enabled():
        return {
            "ok": True,
            "skipped": True,
            "reason": "Set GEO_DIGEST_CRON_ENABLED=1",
            "weekday": now_uy.weekday(),
        }
    if not force_weekday and not digest_cron_weekday_ok(now_uy):
        return {
            "ok": True,
            "skipped": True,
            "reason": "weekday",
            "weekday": now_uy.weekday(),
            "note": "Solo miércoles y viernes (hora Uruguay), y como máximo un mail por cliente al mes.",
        }

    pairs, skipped = digest_cron_candidates(db, now_uy)
    jobs: List[str] = []
    for _user, brand in pairs:
        current = (
            db.query(GeoDigestRun)
            .filter(GeoDigestRun.brand_id == brand.id, GeoDigestRun.status == svc.STATUS_RUNNING)
            .first()
        )
        if current:
            skipped["running"] = skipped.get("running", 0) + 1
            continue
        jobs.append(brand.id)

    if dry_run:
        return {
            "ok": True,
            "skipped": False,
            "dry_run": True,
            "queued": len(jobs),
            "brand_ids": jobs[:40],
            "skipped_by_reason": skipped,
            "weekday": now_uy.weekday(),
        }

    global _batch_running
    with _batch_lock:
        if _batch_running:
            return {"ok": True, "skipped": True, "reason": "batch_already_running", "queued": 0, "skipped_by_reason": skipped}
        _batch_running = True

    def _worker(brand_ids: List[str]) -> None:
        global _batch_running
        from app.database import SessionLocal

        s = SessionLocal()
        try:
            for bid in brand_ids:
                brand = s.query(Brand).filter(Brand.id == bid).first()
                if not brand:
                    continue
                try:
                    svc.start_generate(s, brand, admin_user_id=None, auto_send=True, wait=True)
                except Exception:
                    logger.exception("geo-digest cron failed brand=%s", bid)
                    try:
                        s.rollback()
                    except Exception:
                        pass
        finally:
            s.close()
            with _batch_lock:
                _batch_running = False

    if jobs:
        threading.Thread(target=_worker, args=(jobs,), daemon=True, name="geo-digest-cron").start()
    else:
        with _batch_lock:
            _batch_running = False

    return {
        "ok": True,
        "skipped": False,
        "queued": len(jobs),
        "brand_ids": jobs[:40],
        "skipped_by_reason": skipped,
        "weekday": now_uy.weekday(),
        "note": "Generación + envío en background; un tema, como máximo una vez por cliente al mes.",
    }
