"""Próximos mails automáticos (sin marca, ciclo de prueba y digest GEO) para el panel de Actividad."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.auth.email_resend import (
    KIND_NEVER_STARTED,
    KIND_SETUP_ABANDONED,
    KIND_TRIAL_ENDING,
    KIND_TRIAL_EXPIRED_D14,
    KIND_TRIAL_EXPIRED_D2,
    TRIAL_WINBACK_CODE,
    _NO_BRAND_NUDGE_COPY,
    build_no_brand_nudge_email,
    build_trial_winback_email,
    format_rival_name,
)
from app.auth.founder_intro import founder_intro_upcoming_rows
from app.auth.models import User
from app.auth.no_brand_nudge import (
    list_nudge_candidates,
    next_nudge_cron_at,
    nudge_kind_for_user,
    skip_reason_for_nudge,
)
from app.auth.service import user_owns_any_brand
from app.auth.trial_winback import (
    list_winback_candidates,
    rival_name_for_user,
    skip_reason_for_winback,
    trial_calendar_offset_days,
    winback_kind_for_offset,
)
from app.setup.brand_access import user_has_shared_brand_access

UY = ZoneInfo("America/Montevideo")
CRON_HOUR_UY = 11
DIGEST_HOUR_UY = 10
MAX_UPCOMING = 200

_TRIAL_SUBJECT = {
    KIND_TRIAL_ENDING: "Mañana dejas de recibir recomendaciones de visibilidad IA",
    KIND_TRIAL_EXPIRED_D2: "Te perdiste un secreto para aparecer primero en ChatGPT",
}


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _cron_instant(day, *, hour: int = CRON_HOUR_UY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=UY)


def _trial_subject(kind: str, rival_name: Optional[str] = None) -> str:
    if kind == KIND_TRIAL_EXPIRED_D14:
        return f"{format_rival_name(rival_name, start=True)} subió +12% su visibilidad IA"
    return _TRIAL_SUBJECT.get(kind) or kind


def _next_saved_digest_topic(subjects: Dict[str, Any], *, paid: bool, last_topics: List[str]) -> Optional[str]:
    """Siguiente tema con pendientes, con la misma rotación que el envío real."""
    from app.dashboard.geo_digest_email import TOPICS, TRIAL_TOPICS

    cycle = list(TOPICS if paid else TRIAL_TOPICS)
    available: List[str] = []
    for topic in cycle:
        info = subjects.get(topic) or {}
        try:
            pending = int(info.get("pending") or 0)
        except (TypeError, ValueError):
            pending = 0
        if pending > 0:
            available.append(topic)
    if not available:
        return None
    last = next((topic for topic in last_topics if topic in cycle), None)
    if last is None:
        return available[0]
    start = cycle.index(last) + 1
    ordered = cycle[start:] + cycle[:start]
    for topic in ordered:
        if topic in available:
            return topic
    return available[0]


def _digest_snapshot(db: Session, user: User, brand: Any) -> Dict[str, Any]:
    """Asuntos guardados del último digest terminado, para predecir el próximo tema."""
    from app.dashboard.geo_digest_service import STATUS_DONE, recent_real_digest_topics, recipient_context
    from app.dashboard.models import GeoDigestRun

    run = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand.id, GeoDigestRun.status == STATUS_DONE)
        .order_by(GeoDigestRun.created_at.desc())
        .first()
    )
    subjects = dict((run.sections or {}).get("email_subjects") or {}) if run else {}
    name = (getattr(brand, "official_name", None) or "").strip()
    if not name:
        from app.dashboard.ahrefs_client import domain_from_brand_url

        name = domain_from_brand_url(getattr(brand, "url", "") or "") or "tu marca"
    return {
        "subjects": subjects,
        "brand_name": name,
        "paid": bool(recipient_context(user).get("paid")),
        "last_topics": list(recent_real_digest_topics(db, brand.id)),
    }


def list_upcoming_digest_emails(
    db: Session,
    *,
    start,
    days_ahead: int,
) -> List[Dict[str, Any]]:
    """
    Como máximo un mail por cliente en el mes, el primer miércoles o viernes que le toque, a las 10:00 UY.
    Solo si el último digest ya tiene un tema pendiente y su asunto. Sin eso no hay mail que mostrar.
    """
    from app.dashboard.geo_digest_cron import digest_cron_candidates, digest_cron_weekday_ok, geo_digest_cron_enabled

    if not geo_digest_cron_enabled():
        return []
    days = []
    for delta in range(days_ahead + 1):
        day = start + timedelta(days=delta)
        fake = _cron_instant(day, hour=DIGEST_HOUR_UY)
        if digest_cron_weekday_ok(fake):
            days.append((day, fake))
    if not days:
        return []

    snapshots: Dict[str, Dict[str, Any]] = {}
    out: List[Dict[str, Any]] = []
    shown_this_month: set[tuple[str, int, int]] = set()
    for day, fake in days:
        pairs, _skipped = digest_cron_candidates(db, fake)
        for user, brand in pairs:
            month_key = (str(getattr(user, "id", None) or user.email or ""), day.year, day.month)
            if month_key in shown_this_month:
                continue
            shown_this_month.add(month_key)
            snap = snapshots.get(brand.id)
            if snap is None:
                snap = _digest_snapshot(db, user, brand)
                snapshots[brand.id] = snap
            topic = _next_saved_digest_topic(
                snap["subjects"], paid=snap["paid"], last_topics=snap["last_topics"]
            )
            info = (snap["subjects"].get(topic) or {}) if topic else {}
            subject = str(info.get("subject") or "").strip()
            # Sin tema y asunto del último análisis no hay mail que mostrar
            # (el relleno "Digest GEO de {marca}" no se puede previsualizar ni confirmar).
            if not topic or not subject:
                continue
            out.append(
                {
                    "send_on": day.isoformat(),
                    "send_at": f"{DIGEST_HOUR_UY:02d}:00",
                    "campaign": "geo_digest",
                    "template": "geo_digest",
                    "topic": topic,
                    "kind": topic,
                    "user_id": user.id,
                    "brand_id": brand.id,
                    "to_email": (user.email or "").strip(),
                    "name": (user.name or "").strip() or None,
                    "brand_name": snap["brand_name"],
                    "subject": subject,
                }
            )
            if topic:
                snap["last_topics"] = [topic, *snap["last_topics"]]
    return out


def list_upcoming_campaign_emails(
    db: Session,
    *,
    days_ahead: int = 7,
    now: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Quién recibiría mail en los próximos `days_ahead` días (11:00 prueba, hora siguiente sin marca, 10:00 digest)."""
    current = _aware(now) or datetime.now(timezone.utc)
    start = current.astimezone(UY).date()
    ahead = max(0, min(int(days_ahead), 14))
    out: List[Dict[str, Any]] = []
    seen = set()
    for row in founder_intro_upcoming_rows(db, current, ahead):
        key = (row["send_on"], row["template"], row["to_email"])
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
        if len(out) >= MAX_UPCOMING:
            return out
    # El mail sin marca se manda una vez, en el próximo cron horario, si la cuenta tiene menos de 24 h.
    nudge_slot = next_nudge_cron_at(current)
    nudge_slot_uy = nudge_slot.astimezone(UY)
    for user in list_nudge_candidates(db, nudge_slot):
        owns = user_owns_any_brand(db, user.id)
        member = user_has_shared_brand_access(db, user.id)
        if skip_reason_for_nudge(user, owns_brand=owns, is_member=member, now=nudge_slot):
            continue
        kind = nudge_kind_for_user(user)
        template = (
            "no_brand_nudge_setup_abandoned"
            if kind == KIND_SETUP_ABANDONED
            else "no_brand_nudge_never_started"
        )
        key = (nudge_slot_uy.date().isoformat(), template, user.email)
        if key in seen:
            continue
        seen.add(key)
        copy = _NO_BRAND_NUDGE_COPY.get(kind) or _NO_BRAND_NUDGE_COPY[KIND_NEVER_STARTED]
        out.append(
            {
                "send_on": nudge_slot_uy.date().isoformat(),
                "send_at": f"{nudge_slot_uy.hour:02d}:00",
                "campaign": "no_brand_nudge",
                "template": template,
                "kind": kind,
                "user_id": user.id,
                "to_email": user.email,
                "name": (user.name or "").strip() or None,
                "subject": copy["subject"],
            }
        )
        if len(out) >= MAX_UPCOMING:
            return out

    digest_by_day: Dict[str, List[Dict[str, Any]]] = {}
    for row in list_upcoming_digest_emails(db, start=start, days_ahead=ahead):
        digest_by_day.setdefault(row["send_on"], []).append(row)

    for delta in range(ahead + 1):
        day = start + timedelta(days=delta)
        fake = _cron_instant(day)
        send_on = day.isoformat()

        for row in digest_by_day.get(send_on, []):
            key = (send_on, row["template"], row.get("brand_id") or row["to_email"], row.get("topic"))
            if key in seen:
                continue
            seen.add(key)
            out.append(row)
            if len(out) >= MAX_UPCOMING:
                return out

        for user in list_winback_candidates(db, fake):
            offset = trial_calendar_offset_days(user, fake)
            kind = winback_kind_for_offset(offset)
            if skip_reason_for_winback(user, kind=kind, now=fake):
                continue
            assert kind is not None
            template = f"trial_winback_{kind}"
            key = (send_on, template, user.email)
            if key in seen:
                continue
            seen.add(key)
            rival = rival_name_for_user(db, user.id) if kind == KIND_TRIAL_EXPIRED_D14 else None
            out.append(
                {
                    "send_on": send_on,
                    "send_at": "11:00",
                    "campaign": "trial_winback",
                    "template": template,
                    "kind": kind,
                    "user_id": user.id,
                    "to_email": user.email,
                    "name": (user.name or "").strip() or None,
                    "subject": _trial_subject(kind, rival),
                    "discount_code": TRIAL_WINBACK_CODE if kind != KIND_TRIAL_ENDING else None,
                }
            )
            if len(out) >= MAX_UPCOMING:
                return out

    return out


_TRIAL_KINDS = {KIND_TRIAL_ENDING, KIND_TRIAL_EXPIRED_D2, KIND_TRIAL_EXPIRED_D14}


def preview_upcoming_campaign_email(
    db: Session,
    *,
    to_email: Optional[str] = None,
    template: str,
    send_on: Optional[str] = None,
    user_id: Optional[str] = None,
    brand_id: Optional[str] = None,
    topic: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """HTML del mail que saldría, sin enviarlo."""
    tpl = (template or "").strip()
    if tpl == "geo_digest":
        return _preview_geo_digest_email(
            db,
            to_email=to_email,
            send_on=send_on,
            user_id=user_id,
            brand_id=brand_id,
            topic=topic,
        )

    user = None
    uid = (user_id or "").strip()
    if uid:
        user = db.query(User).filter(User.id == uid).first()
    email = (to_email or "").strip().lower()
    if user is None and email:
        user = db.query(User).filter(User.email.ilike(email)).first()
    if user is None:
        return None

    if tpl == "founder_intro":
        from app.auth.founder_intro import brand_for_founder_intro, build_founder_intro_email, company_and_web

        brand = brand_for_founder_intro(db, user)
        if brand is None:
            return None
        company, web = company_and_web(brand)
        if not company or not web:
            return None
        subj, html, text = build_founder_intro_email(user, company=company, web=web)
        kind = "founder_intro"
    elif tpl.startswith("no_brand_nudge_"):
        kind = KIND_SETUP_ABANDONED if "setup_abandoned" in tpl else KIND_NEVER_STARTED
        subj, html, text = build_no_brand_nudge_email(kind, name=user.name)
    elif tpl.startswith("trial_winback_"):
        kind = tpl[len("trial_winback_") :]
        if kind not in _TRIAL_KINDS:
            return None
        rival = rival_name_for_user(db, user.id) if kind == KIND_TRIAL_EXPIRED_D14 else None
        subj, html, text = build_trial_winback_email(kind, name=user.name, rival_name=rival)
    else:
        return None

    return {
        "send_on": send_on,
        "template": tpl,
        "kind": kind,
        "user_id": user.id,
        "to_email": user.email,
        "name": (user.name or "").strip() or None,
        "subject": subj,
        "html": html,
        "text": text,
    }


def _preview_geo_digest_email(
    db: Session,
    *,
    to_email: Optional[str],
    send_on: Optional[str],
    user_id: Optional[str],
    brand_id: Optional[str],
    topic: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Arma el mail del tema que tocaría, con el último digest terminado de esa marca."""
    from app.dashboard.geo_digest_email import build_topic_email
    from app.dashboard.geo_digest_service import STATUS_DONE, latest_run
    from app.setup.models import Brand

    bid = (brand_id or "").strip()
    if not bid:
        return None
    brand = db.query(Brand).filter(Brand.id == bid).first()
    if brand is None:
        return None
    payload = latest_run(db, brand)
    if not payload or payload.get("status") != STATUS_DONE:
        return None
    chosen = (topic or "").strip()
    if not chosen:
        user = db.query(User).filter(User.id == (user_id or brand.user_id or "")).first()
        snap = _digest_snapshot(db, user or brand, brand) if user else {"subjects": {}, "paid": True, "last_topics": []}
        chosen = _next_saved_digest_topic(snap["subjects"], paid=snap["paid"], last_topics=snap["last_topics"]) or ""
    if not chosen:
        return None
    mail = build_topic_email(payload, chosen)
    owner_email = (to_email or "").strip() or (payload.get("recipient") or {}).get("email") or ""
    return {
        "send_on": send_on,
        "template": "geo_digest",
        "topic": chosen,
        "kind": chosen,
        "user_id": user_id or getattr(brand, "user_id", None),
        "brand_id": brand.id,
        "to_email": owner_email or None,
        "name": (getattr(brand, "official_name", None) or "").strip() or None,
        "subject": mail["subject"],
        "html": mail["html"],
        "text": mail["text"],
    }
