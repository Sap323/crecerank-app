"""
Métricas de negocio para Actividad y análisis (solo admin).

Lee usuarios, marcas y análisis directo de las tablas de CreceRank, y el resto
(GA4, Polar, Resend, MailerLite, eventos PostHog) del esquema `dashboard`.
Ahrefs se actualiza acá: si el último intento tiene más de un día, pide DR y
keywords orgánicas de crecerank.com y guarda el snapshot. No depende del
dashboard interno.
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

REPORT_TZ = "America/Montevideo"
CURRENCY = "USD"
_TZ = ZoneInfo(REPORT_TZ)

_BILLING_EVENTS = (
    "signup_completed",
    "brand_created",
    "billing_page_viewed",
    "billing_purchase_clicked",
    "billing_checkout_started",
    "billing_checkout_success",
)


def today_in_tz(now: datetime | None = None) -> date:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(_TZ).date()


def resolve_range(range_key: str | None, today: date | None = None) -> dict[str, Any]:
    day = today or today_in_tz()
    key = (range_key or "30d").strip().lower()
    if key == "today":
        start = end = day
    elif key == "yesterday":
        start = end = day - timedelta(days=1)
    elif key == "7d":
        start, end = day - timedelta(days=6), day
    elif key == "90d":
        start, end = day - timedelta(days=89), day
    else:
        key = "30d"
        start, end = day - timedelta(days=29), day
    return {"range": key, "start": start, "end": end}


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text_value = str(value)
    return text_value or None


def _day(value: Any) -> str:
    raw = _iso(value) or ""
    return raw[:10]


def _num(value: Any) -> int:
    if value is None:
        return 0
    return int(value)


def _float(value: Any) -> float:
    if value is None:
        return 0.0
    return float(value)


def _rows(db: Session, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(row) for row in db.execute(text(sql), params).mappings().all()]


def _each_day(start: date, end: date) -> list[date]:
    days: list[date] = []
    cursor = start
    while cursor <= end:
        days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _add_days(day: str, n: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def _days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _start_of_iso_week(day: str) -> str:
    parsed = date.fromisoformat(day)
    return (parsed - timedelta(days=parsed.weekday())).isoformat()


def build_retention(
    users: list[dict[str, Any]],
    activity_by_email: dict[str, set[str]],
    today: str,
) -> dict[str, Any]:
    """Cohortes semanales: vuelta entre los días 7–13 y 14–20 después del registro."""
    by_week: dict[str, list[dict[str, Any]]] = {}
    for user in users:
        email = str(user.get("email") or "").strip()
        signup = _day(user.get("signup_day"))
        if not email or len(signup) != 10:
            continue
        by_week.setdefault(_start_of_iso_week(signup), []).append(
            {"email": email, "signup_day": signup}
        )

    rows: list[dict[str, Any]] = []
    for week_start, week_users in sorted(by_week.items(), reverse=True):
        week1_returned = week1_eligible = 0
        week2_returned = week2_eligible = 0
        for user in week_users:
            email = user["email"].strip().lower()
            days = activity_by_email.get(email) or set()
            signup = user["signup_day"]
            if today >= _add_days(signup, 14):
                week1_eligible += 1
                if _returned(signup, days, 7, 13):
                    week1_returned += 1
            if today >= _add_days(signup, 21):
                week2_eligible += 1
                if _returned(signup, days, 14, 20):
                    week2_returned += 1
        rows.append(
            {
                "week_start": week_start,
                "week_end": _add_days(week_start, 6),
                "size": len(week_users),
                "week1_returned": week1_returned,
                "week1_eligible": week1_eligible,
                "week1_complete": week1_eligible == len(week_users),
                "week2_returned": week2_returned,
                "week2_eligible": week2_eligible,
                "week2_complete": week2_eligible == len(week_users),
            }
        )
    return {
        "rows": rows,
        "week1_returned": sum(r["week1_returned"] for r in rows),
        "week1_eligible": sum(r["week1_eligible"] for r in rows),
        "week2_returned": sum(r["week2_returned"] for r in rows),
        "week2_eligible": sum(r["week2_eligible"] for r in rows),
    }


def _returned(signup: str, days: set[str], start_offset: int, end_offset: int) -> bool:
    for day in days:
        offset = _days_between(signup, day[:10])
        if start_offset <= offset <= end_offset:
            return True
    return False


def _empty_marketing() -> dict[str, Any]:
    return {
        "available": False,
        "polar": {
            "revenue_cents": 0,
            "active_subscriptions": 0,
            "paid_orders": 0,
            "series": [],
        },
        "ga4": {"sessions": 0, "leads": 0, "cr": 0},
        "ga4_sources": [],
        "ga4_channels": [],
        "resend": {
            "sent": 0,
            "delivered": 0,
            "opened": 0,
            "clicked": 0,
            "bounced": 0,
            "open_rate": 0,
            "templates": [],
        },
        "ahrefs": {
            "target": None,
            "domain_rating": 0,
            "ahrefs_rank": None,
            "org_keywords": 0,
            "org_traffic": 0,
            "updated_at": None,
            "series": [],
        },
        "mailerlite": {"name": None, "emails": [], "subscribers": []},
        "posthog_events": [],
        "sync": [],
    }


def load_metrics(db: Session, range_key: str | None) -> dict[str, Any]:
    window = resolve_range(range_key)
    start: date = window["start"]
    end: date = window["end"]
    params = {"start": start, "end": end, "tz": REPORT_TZ}
    business = _business(db, params, start, end)
    product = _product(db, params, today_in_tz().isoformat())
    try:
        marketing = _marketing(db, params)
        marketing["available"] = True
    except Exception:
        logger.exception("admin metrics: no se pudo leer el esquema dashboard")
        db.rollback()
        marketing = _empty_marketing()
    return {
        "range": window["range"],
        "start": start.isoformat(),
        "end": end.isoformat(),
        "timezone": REPORT_TZ,
        "currency": CURRENCY,
        **business,
        "product": product,
        **marketing,
    }


def _business(db: Session, params: dict[str, Any], start: date, end: date) -> dict[str, Any]:
    kpi = _rows(
        db,
        """
        SELECT
          (SELECT count(*) FROM users
             WHERE (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end) AS new_users,
          (SELECT count(*) FROM users
             WHERE (created_at AT TIME ZONE :tz)::date <= :end) AS total_users,
          (SELECT count(DISTINCT b.user_id) FROM scans s
             JOIN brands b ON b.id = s.brand_id
             WHERE (s.started_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
               AND s.source IS DISTINCT FROM 'daily_cron') AS active_users,
          (SELECT count(*) FROM brands
             WHERE (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end) AS new_brands,
          (SELECT count(*) FROM brands
             WHERE (created_at AT TIME ZONE :tz)::date <= :end) AS total_brands,
          (SELECT count(*) FROM scans
             WHERE (started_at AT TIME ZONE :tz)::date BETWEEN :start AND :end) AS new_scans,
          (SELECT count(*) FROM scans
             WHERE (started_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
               AND source = 'daily_cron') AS new_scans_auto,
          (SELECT count(*) FROM scans
             WHERE (started_at AT TIME ZONE :tz)::date <= :end) AS total_scans
        """,
        params,
    )[0]
    base = _rows(
        db,
        """
        SELECT
          (SELECT count(*) FROM users WHERE (created_at AT TIME ZONE :tz)::date < :start) AS users,
          (SELECT count(*) FROM brands WHERE (created_at AT TIME ZONE :tz)::date < :start) AS brands,
          (SELECT count(*) FROM scans WHERE (started_at AT TIME ZONE :tz)::date < :start) AS scans
        """,
        params,
    )[0]
    users_daily = {
        _day(r["d"]): _num(r["n"])
        for r in _rows(
            db,
            """
            SELECT (created_at AT TIME ZONE :tz)::date AS d, count(*) AS n
            FROM users
            WHERE (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
            GROUP BY 1
            """,
            params,
        )
    }
    brands_daily = {
        _day(r["d"]): _num(r["n"])
        for r in _rows(
            db,
            """
            SELECT (created_at AT TIME ZONE :tz)::date AS d, count(*) AS n
            FROM brands
            WHERE (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
            GROUP BY 1
            """,
            params,
        )
    }
    scans_daily = {
        _day(r["d"]): (_num(r["n"]), _num(r["auto"]))
        for r in _rows(
            db,
            """
            SELECT (started_at AT TIME ZONE :tz)::date AS d,
                   count(*) AS n,
                   count(*) FILTER (WHERE source = 'daily_cron') AS auto
            FROM scans
            WHERE (started_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
            GROUP BY 1
            """,
            params,
        )
    }
    active_daily = {
        _day(r["d"]): _num(r["n"])
        for r in _rows(
            db,
            """
            SELECT (s.started_at AT TIME ZONE :tz)::date AS d,
                   count(DISTINCT b.user_id) AS n
            FROM scans s
            JOIN brands b ON b.id = s.brand_id
            WHERE (s.started_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
              AND s.source IS DISTINCT FROM 'daily_cron'
            GROUP BY 1
            """,
            params,
        )
    }
    country = [
        {"country": r["country"] or "??", "count": _num(r["count"])}
        for r in _rows(
            db,
            """
            SELECT COALESCE(NULLIF(country_iso, ''), '??') AS country, count(*) AS count
            FROM brands
            WHERE (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
            GROUP BY 1
            ORDER BY count DESC
            LIMIT 8
            """,
            params,
        )
    ]
    cum_users = _num(base["users"])
    cum_brands = _num(base["brands"])
    cum_scans = _num(base["scans"])
    series = []
    for day in _each_day(start, end):
        key = day.isoformat()
        new_users = users_daily.get(key, 0)
        new_brands = brands_daily.get(key, 0)
        new_scans, new_scans_auto = scans_daily.get(key, (0, 0))
        cum_users += new_users
        cum_brands += new_brands
        cum_scans += new_scans
        series.append(
            {
                "date": key,
                "new_users": new_users,
                "cum_users": cum_users,
                "active_users": active_daily.get(key, 0),
                "new_brands": new_brands,
                "cum_brands": cum_brands,
                "new_scans": new_scans,
                "new_scans_auto": new_scans_auto,
                "cum_scans": cum_scans,
            }
        )
    new_users = [
        {
            "email": r["email"],
            "name": r["name"],
            "brand_url": r["brand_url"],
            "brand_name": r["brand_name"],
            "visibility_pct": None if r["vis"] is None else _float(r["vis"]),
            "has_phone": bool(r["has_phone"]),
            "created_at": _iso(r["created_at"]),
            "utm_source": r["utm_source"],
            "utm_medium": r["utm_medium"],
            "utm_campaign": r["utm_campaign"],
            "referrer": r["referrer"],
        }
        for r in _rows(
            db,
            """
            WITH latest AS (
              SELECT DISTINCT ON (brand_id) brand_id, visibility_pct
              FROM scans
              WHERE visibility_pct IS NOT NULL
              ORDER BY brand_id, started_at DESC
            )
            SELECT u.email, u.name, u.created_at,
                   b.url AS brand_url, b.official_name AS brand_name,
                   COALESCE(b.dashboard_visibility_override_pct, l.visibility_pct) AS vis,
                   (NULLIF(BTRIM(COALESCE(u.phone, '')), '') IS NOT NULL) AS has_phone,
                   NULLIF(BTRIM(COALESCE(u.signup_utm_source, '')), '') AS utm_source,
                   NULLIF(BTRIM(COALESCE(u.signup_utm_medium, '')), '') AS utm_medium,
                   NULLIF(BTRIM(COALESCE(u.signup_utm_campaign, '')), '') AS utm_campaign,
                   NULLIF(BTRIM(COALESCE(u.signup_referrer, '')), '') AS referrer
            FROM users u
            LEFT JOIN LATERAL (
              SELECT br.id, br.url, br.official_name, br.dashboard_visibility_override_pct
              FROM brands br
              WHERE br.user_id = u.id
              ORDER BY (br.id = u.active_brand_id) DESC NULLS LAST, br.created_at DESC
              LIMIT 1
            ) b ON true
            LEFT JOIN latest l ON l.brand_id = b.id
            WHERE (u.created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
            ORDER BY u.created_at DESC
            """,
            params,
        )
    ]
    return {
        "kpis": {
            "new_users": _num(kpi["new_users"]),
            "total_users": _num(kpi["total_users"]),
            "active_users": _num(kpi["active_users"]),
            "new_brands": _num(kpi["new_brands"]),
            "total_brands": _num(kpi["total_brands"]),
            "new_scans": _num(kpi["new_scans"]),
            "new_scans_auto": _num(kpi["new_scans_auto"]),
            "total_scans": _num(kpi["total_scans"]),
        },
        "series": series,
        "country": country,
        "new_users": new_users,
    }


def _product(db: Session, params: dict[str, Any], today: str) -> dict[str, Any]:
    signups = _rows(
        db,
        """
        SELECT u.email,
               (u.created_at AT TIME ZONE :tz)::date AS signup_day,
               EXISTS(
                 SELECT 1 FROM brands b
                 JOIN scans s ON s.brand_id = b.id
                 WHERE b.user_id = u.id AND s.source IS DISTINCT FROM 'daily_cron'
               ) AS has_scan
        FROM users u
        WHERE (u.created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
        """,
        params,
    )
    users = [
        {
            "email": r["email"],
            "signup_day": _day(r["signup_day"]),
            "has_scan": bool(r["has_scan"]),
        }
        for r in signups
        if r.get("email")
    ]
    activity: dict[str, set[str]] = {}
    for row in _rows(
        db,
        """
        SELECT u.email, (s.started_at AT TIME ZONE :tz)::date AS activity_day
        FROM users u
        JOIN brands b ON b.user_id = u.id
        JOIN scans s ON s.brand_id = b.id
        WHERE (u.created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
          AND s.source IS DISTINCT FROM 'daily_cron'
          AND (s.started_at AT TIME ZONE :tz)::date > (u.created_at AT TIME ZONE :tz)::date
        """,
        params,
    ):
        email = str(row["email"] or "").strip().lower()
        day = _day(row["activity_day"])
        if email and len(day) == 10:
            activity.setdefault(email, set()).add(day)
    return {
        "registros": len(signups),
        "scan_users": sum(1 for u in users if u["has_scan"]),
        "retention": build_retention(users, activity, today),
    }


def _marketing(db: Session, params: dict[str, Any]) -> dict[str, Any]:
    revenue = _rows(
        db,
        """
        SELECT COALESCE(SUM(amount_cents), 0) AS sum
        FROM dashboard.polar_events
        WHERE type LIKE 'order%'
          AND COALESCE(raw->>'status', 'paid') IN ('paid', 'partially_refunded')
          AND (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
        """,
        params,
    )[0]
    subs = _rows(
        db,
        """
        SELECT COUNT(*) AS count
        FROM dashboard.polar_events
        WHERE type LIKE 'subscription%' AND raw->>'status' = 'active'
        """,
        params,
    )[0]
    paid = _rows(
        db,
        """
        SELECT COUNT(DISTINCT COALESCE(customer_id, polar_id)) AS n
        FROM dashboard.polar_events
        WHERE type LIKE 'order%'
          AND COALESCE(raw->>'status', 'paid') IN ('paid', 'partially_refunded')
          AND COALESCE(raw->>'billingReason', 'subscription_create')
              IN ('subscription_create', 'purchase', 'order')
          AND (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
        """,
        params,
    )[0]
    polar_series = [
        {"date": _day(r["d"]), "revenue_cents": _num(r["sum"])}
        for r in _rows(
            db,
            """
            SELECT (created_at AT TIME ZONE :tz)::date AS d,
                   COALESCE(SUM(amount_cents), 0) AS sum
            FROM dashboard.polar_events
            WHERE type LIKE 'order%'
              AND COALESCE(raw->>'status', 'paid') IN ('paid', 'partially_refunded')
              AND (created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
            GROUP BY 1
            ORDER BY 1
            """,
            params,
        )
    ]
    ga4 = _rows(
        db,
        """
        SELECT COALESCE(SUM(sessions), 0) AS sessions, COALESCE(SUM(leads), 0) AS leads
        FROM dashboard.ga4_channel_daily
        WHERE date BETWEEN :start AND :end
        """,
        params,
    )[0]
    sessions = _num(ga4["sessions"])
    leads = _num(ga4["leads"])
    resend_rows = _rows(
        db,
        """
        WITH emails AS (
          SELECT
            email_id,
            MAX(subject) AS subject,
            MAX(
              (
                SELECT t->>'value'
                FROM jsonb_array_elements(
                  CASE
                    WHEN jsonb_typeof(COALESCE(raw->'tags', raw->'data'->'tags')) = 'array'
                      THEN COALESCE(raw->'tags', raw->'data'->'tags')
                    ELSE '[]'::jsonb
                  END
                ) AS t
                WHERE t->>'name' = 'template'
                LIMIT 1
              )
            ) AS template_tag,
            BOOL_OR(event IN ('email.sent', 'email.delivered', 'email.opened', 'email.clicked')) AS sent,
            BOOL_OR(event IN ('email.delivered', 'email.opened', 'email.clicked')) AS delivered,
            BOOL_OR(event = 'email.opened') AS opened,
            BOOL_OR(event = 'email.clicked') AS clicked,
            BOOL_OR(event = 'email.bounced') AS bounced
          FROM dashboard.resend_events
          WHERE (timestamp AT TIME ZONE :tz)::date BETWEEN :start AND :end
          GROUP BY email_id
        )
        SELECT
          CASE
            WHEN template_tag = 'scan_ready_success' THEN 'Informe listo'
            WHEN template_tag = 'scan_ready_error' THEN 'Informe con error'
            WHEN subject ILIKE '%terminado%' AND subject ILIKE '%análisis%' THEN 'Informe listo'
            WHEN subject ILIKE '%no se completó%' OR subject ILIKE '%revisa los resultados%' THEN 'Informe con error'
            WHEN subject ILIKE '%invitación%' THEN 'Invitación a marca'
            WHEN subject ILIKE '%completa tu registro%' OR subject ILIKE '%completar registro%' THEN 'Registro'
            ELSE 'Otros'
          END AS template,
          COUNT(*) FILTER (WHERE sent) AS sent,
          COUNT(*) FILTER (WHERE delivered) AS delivered,
          COUNT(*) FILTER (WHERE opened) AS opened,
          COUNT(*) FILTER (WHERE clicked) AS clicked,
          COUNT(*) FILTER (WHERE bounced) AS bounced
        FROM emails
        GROUP BY 1
        ORDER BY COUNT(*) FILTER (WHERE sent) DESC
        """,
        params,
    )
    templates = []
    for row in resend_rows:
        sent = _num(row["sent"])
        delivered = _num(row["delivered"])
        opened = _num(row["opened"])
        denom = delivered or sent
        templates.append(
            {
                "template": row["template"],
                "sent": sent,
                "delivered": delivered,
                "opened": opened,
                "clicked": _num(row["clicked"]),
                "bounced": _num(row["bounced"]),
                "open_rate": (opened / denom) if denom else 0,
            }
        )
    sent = sum(t["sent"] for t in templates)
    delivered = sum(t["delivered"] for t in templates)
    opened = sum(t["opened"] for t in templates)
    clicked = sum(t["clicked"] for t in templates)
    bounced = sum(t["bounced"] for t in templates)
    denom = delivered or sent
    ahrefs = _ahrefs(db)
    mailerlite = _mailerlite(db)
    events = [
        {"event": r["event_name"], "count": _num(r["count"])}
        for r in _rows(
            db,
            """
            SELECT event_name, COALESCE(SUM(count), 0) AS count
            FROM dashboard.posthog_event_daily
            WHERE date BETWEEN :start AND :end
            GROUP BY event_name
            """,
            params,
        )
        if r["event_name"] in _BILLING_EVENTS
    ]
    sync = [
        {
            "source": r["source"],
            "status": r["status"],
            "rows": _num(r["rows"]),
            "error": r["error"],
            "ran_at": _iso(r["ran_at"]),
        }
        for r in _rows(
            db,
            """
            SELECT DISTINCT ON (source) source, status, rows, error, ran_at
            FROM dashboard.sync_log
            ORDER BY source, ran_at DESC
            """,
            {},
        )
    ]
    ga4_sources: list[dict[str, Any]] = []
    try:
        ga4_sources = [
            {
                "source": r["source"] or "(direct)",
                "medium": r["medium"] or "(none)",
                "sessions": _num(r["sessions"]),
                "leads": _num(r["leads"]),
            }
            for r in _rows(
                db,
                """
                SELECT source, medium,
                       COALESCE(SUM(sessions), 0) AS sessions,
                       COALESCE(SUM(leads), 0) AS leads
                FROM dashboard.ga4_utm_daily
                WHERE date BETWEEN :start AND :end
                GROUP BY source, medium
                ORDER BY SUM(sessions) DESC
                """,
                params,
            )
        ]
    except Exception:
        logger.exception("admin metrics: no se pudo leer dashboard.ga4_utm_daily")
        db.rollback()
    ga4_channels: list[dict[str, Any]] = []
    try:
        ga4_channels = [
            {
                "channel": r["channel"] or "Unassigned",
                "sessions": _num(r["sessions"]),
                "leads": _num(r["leads"]),
            }
            for r in _rows(
                db,
                """
                SELECT channel,
                       COALESCE(SUM(sessions), 0) AS sessions,
                       COALESCE(SUM(leads), 0) AS leads
                FROM dashboard.ga4_channel_daily
                WHERE date BETWEEN :start AND :end
                GROUP BY channel
                ORDER BY SUM(sessions) DESC
                """,
                params,
            )
        ]
    except Exception:
        logger.exception("admin metrics: no se pudo leer dashboard.ga4_channel_daily")
        db.rollback()
    return {
        "polar": {
            "revenue_cents": _num(revenue["sum"]),
            "active_subscriptions": _num(subs["count"]),
            "paid_orders": _num(paid["n"]),
            "series": polar_series,
        },
        "ga4": {
            "sessions": sessions,
            "leads": leads,
            "cr": (leads / sessions) if sessions else 0,
        },
        "ga4_sources": ga4_sources,
        "ga4_channels": ga4_channels,
        "resend": {
            "sent": sent,
            "delivered": delivered,
            "opened": opened,
            "clicked": clicked,
            "bounced": bounced,
            "open_rate": (opened / denom) if denom else 0,
            "templates": templates,
        },
        "ahrefs": ahrefs,
        "mailerlite": mailerlite,
        "posthog_events": events,
        "sync": sync,
    }


_AHREFS_REFRESH_HOURS = 20


def own_ahrefs_target() -> str:
    raw = (os.getenv("AHREFS_TARGET") or "crecerank.com").strip().lower()
    for prefix in ("https://", "http://"):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
    raw = raw.split("/")[0]
    if raw.startswith("www."):
        raw = raw[4:]
    return raw or "crecerank.com"


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _ahrefs_attempt_is_recent(db: Session, now: datetime) -> bool:
    rows = _rows(
        db,
        """
        SELECT ran_at
        FROM dashboard.sync_log
        WHERE source = 'ahrefs'
        ORDER BY ran_at DESC
        LIMIT 1
        """,
        {},
    )
    if not rows or rows[0].get("ran_at") is None:
        return False
    ran = rows[0]["ran_at"]
    if not isinstance(ran, datetime):
        return False
    return now - _as_utc(ran) < timedelta(hours=_AHREFS_REFRESH_HOURS)


def refresh_ahrefs_snapshot(db: Session, *, force: bool = False, now: datetime | None = None) -> dict[str, Any]:
    """Pide el snapshot de Ahrefs de crecerank.com y lo guarda. No relanza errores."""
    try:
        return _refresh_ahrefs_snapshot(db, force=force, now=now or datetime.now(timezone.utc))
    except Exception:
        logger.exception("admin metrics: no se pudo actualizar Ahrefs")
        try:
            db.rollback()
        except Exception:
            pass
        return {"ok": False, "error": "refresh_failed"}


def _refresh_ahrefs_snapshot(db: Session, *, force: bool, now: datetime) -> dict[str, Any]:
    from app.dashboard.ahrefs_client import ahrefs_api_configured, fetch_domain_snapshot

    target = own_ahrefs_target()
    if not force and _ahrefs_attempt_is_recent(db, now):
        return {"ok": True, "skipped": True, "reason": "fresh", "target": target}
    if not ahrefs_api_configured():
        logger.info("admin metrics: Ahrefs sin API key, se mantiene el último snapshot")
        return {"ok": False, "skipped": True, "reason": "not_configured", "target": target}

    today = today_in_tz(now)
    snapshot = fetch_domain_snapshot(target, today.isoformat())
    if not snapshot:
        _record_ahrefs_sync(db, status="error", rows=0, error="Sin respuesta de Ahrefs")
        return {"ok": False, "target": target, "error": "empty"}

    db.execute(
        text(
            """
            INSERT INTO dashboard.ahrefs_metrics
              (target, date, domain_rating, ahrefs_rank, org_keywords, org_traffic, synced_at)
            VALUES
              (:target, :date, :domain_rating, :ahrefs_rank, :org_keywords, :org_traffic, now())
            ON CONFLICT (target, date) DO UPDATE SET
              domain_rating = EXCLUDED.domain_rating,
              ahrefs_rank = EXCLUDED.ahrefs_rank,
              org_keywords = EXCLUDED.org_keywords,
              org_traffic = EXCLUDED.org_traffic,
              synced_at = now()
            """
        ),
        {"target": target, "date": today, **snapshot},
    )
    db.commit()
    _record_ahrefs_sync(db, status="ok", rows=1, error=None)
    return {"ok": True, "skipped": False, "target": target, "date": today.isoformat(), **snapshot}


def _record_ahrefs_sync(db: Session, *, status: str, rows: int, error: str | None) -> None:
    db.execute(
        text(
            """
            INSERT INTO dashboard.sync_log (source, status, rows, error)
            VALUES ('ahrefs', :status, :rows, :error)
            """
        ),
        {"status": status, "rows": rows, "error": error},
    )
    db.commit()


def _ahrefs(db: Session) -> dict[str, Any]:
    refresh_ahrefs_snapshot(db)
    latest = _rows(
        db,
        """
        SELECT target, domain_rating, ahrefs_rank, org_keywords, org_traffic, synced_at
        FROM dashboard.ahrefs_metrics
        ORDER BY date DESC, synced_at DESC
        LIMIT 1
        """,
        {},
    )
    if not latest:
        return _empty_marketing()["ahrefs"]
    top = latest[0]
    history = _rows(
        db,
        """
        SELECT date AS d, domain_rating AS dr, org_keywords AS kw
        FROM dashboard.ahrefs_metrics
        WHERE target = :target
        ORDER BY date DESC
        LIMIT 30
        """,
        {"target": top["target"]},
    )
    history.reverse()
    return {
        "target": top["target"],
        "domain_rating": _float(top["domain_rating"]),
        "ahrefs_rank": None if top["ahrefs_rank"] is None else _num(top["ahrefs_rank"]),
        "org_keywords": _num(top["org_keywords"]),
        "org_traffic": _num(top["org_traffic"]),
        "updated_at": _iso(top["synced_at"]),
        "series": [
            {"date": _day(r["d"]), "domain_rating": _float(r["dr"]), "org_keywords": _num(r["kw"])}
            for r in history
        ],
    }


def _mailerlite(db: Session) -> dict[str, Any]:
    active = _rows(
        db,
        """
        SELECT e.automation_id, e.automation_name
        FROM dashboard.mailerlite_emails e
        JOIN dashboard.mailerlite_automations a ON a.id = e.automation_id
        WHERE a.enabled = true
        GROUP BY e.automation_id, e.automation_name
        ORDER BY SUM(e.sent) DESC
        LIMIT 1
        """,
        {},
    )
    emails: list[dict[str, Any]] = []
    name = None
    if active:
        name = active[0]["automation_name"]
        raw_emails = _rows(
            db,
            """
            SELECT name, subject, sent, open_rate, click_rate, unsubscribes_count
            FROM dashboard.mailerlite_emails
            WHERE automation_id = :automation_id
            ORDER BY sent DESC
            """,
            {"automation_id": active[0]["automation_id"]},
        )
        emails = [
            {
                "step": i + 1,
                "name": r["name"],
                "subject": r["subject"],
                "sent": _num(r["sent"]),
                "open_rate": _float(r["open_rate"]),
                "click_rate": _float(r["click_rate"]),
                "unsubscribes": _num(r["unsubscribes_count"]),
            }
            for i, r in enumerate(raw_emails)
        ]
    subscribers = [
        {
            "email": r["email"],
            "name": r["name"],
            "sent": _num(r["sent"]),
            "open_rate": _float(r["open_rate"]),
            "subscribed_at": _iso(r["subscribed_at"]),
        }
        for r in _rows(
            db,
            """
            SELECT email, name, sent, open_rate, subscribed_at
            FROM dashboard.mailerlite_subscribers
            ORDER BY subscribed_at DESC NULLS LAST
            LIMIT 10
            """,
            {},
        )
    ]
    return {"name": name, "emails": emails, "subscribers": subscribers}


def posthog_configured() -> bool:
    return bool(_posthog_key() and _posthog_project())


def _posthog_key() -> str:
    return (os.getenv("POSTHOG_API_KEY") or os.getenv("POSTHOG_PERSONAL_API_KEY") or "").strip()


def _posthog_project() -> str:
    return (os.getenv("POSTHOG_PROJECT_ID") or os.getenv("PUBLIC_POSTHOG_PROJECT_ID") or "").strip()


def _posthog_host() -> str:
    return (os.getenv("POSTHOG_HOST") or "https://us.posthog.com").rstrip("/")


def _hogql(query: str) -> list[list[Any]]:
    with httpx.Client(timeout=8.0) as client:
        response = client.post(
            f"{_posthog_host()}/api/projects/{_posthog_project()}/query/",
            headers={"Authorization": f"Bearer {_posthog_key()}"},
            json={"query": {"kind": "HogQLQuery", "query": query}},
        )
    response.raise_for_status()
    payload = response.json()
    results = payload.get("results") if isinstance(payload, dict) else None
    return results if isinstance(results, list) else []


def _date_filter(start: str, end: str) -> str:
    return (
        f"toDate(toTimeZone(timestamp, '{REPORT_TZ}')) >= '{start}' "
        f"AND toDate(toTimeZone(timestamp, '{REPORT_TZ}')) <= '{end}'"
    )


def load_posthog_live(db: Session, range_key: str | None) -> dict[str, Any]:
    window = resolve_range(range_key)
    start = window["start"].isoformat()
    end = window["end"].isoformat()
    if not posthog_configured():
        return {
            "configured": False,
            "billing": None,
            "native": None,
            "product": None,
            "signup_attribution": [],
            "error": None,
        }
    date_sql = _date_filter(start, end)
    out: dict[str, Any] = {
        "configured": True,
        "billing": None,
        "native": None,
        "product": None,
        "signup_attribution": [],
        "error": None,
    }
    errors: list[str] = []
    try:
        out["billing"] = _live_billing(date_sql)
    except Exception as exc:
        errors.append(str(exc)[:180])
    try:
        out["native"] = _live_native(date_sql, start, end)
    except Exception as exc:
        errors.append(str(exc)[:180])
    try:
        out["product"] = _live_product(db, date_sql, start, end)
    except Exception as exc:
        errors.append(str(exc)[:180])
    try:
        out["signup_attribution"] = _live_signup_attribution(db, date_sql, start, end)
    except Exception as exc:
        errors.append(str(exc)[:180])
    if errors and not any(out[key] for key in ("billing", "native", "product")):
        out["error"] = errors[0]
    elif errors:
        out["error"] = errors[0]
    return out


def _live_billing(date_sql: str) -> dict[str, int]:
    names = ", ".join(f"'{name}'" for name in _BILLING_EVENTS)
    query = f"""
      SELECT
        count(DISTINCT if(event = 'signup_completed', person_id, NULL)),
        count(DISTINCT if(event = 'brand_created', person_id, NULL)),
        count(DISTINCT if(event = 'billing_page_viewed', person_id, NULL)),
        count(DISTINCT if(event = 'billing_purchase_clicked', person_id, NULL)),
        count(DISTINCT if(event = 'billing_checkout_started', person_id, NULL)),
        count(DISTINCT if(event = 'billing_checkout_success', person_id, NULL))
      FROM events
      WHERE event IN ({names}) AND {date_sql}
    """
    row = (_hogql(query) or [[]])[0]
    keys = (
        "signup_completed",
        "brand_created",
        "billing_page_viewed",
        "billing_purchase_clicked",
        "billing_checkout_started",
        "billing_checkout_success",
    )
    return {key: _num(row[i] if i < len(row) else 0) for i, key in enumerate(keys)}


def _live_native(date_sql: str, start: str, end: str) -> dict[str, Any]:
    new_person = (
        f"toDate(toTimeZone(person.created_at, '{REPORT_TZ}')) >= '{start}' "
        f"AND toDate(toTimeZone(person.created_at, '{REPORT_TZ}')) <= '{end}'"
    )
    query = f"""
      SELECT
        multiIf(
          properties.$raw_user_agent ILIKE '%CreceRankNative-iOS%', 'ios',
          properties.$raw_user_agent ILIKE '%CreceRankNative-Android%', 'android',
          'other'
        ) AS app,
        count(DISTINCT if(event = '$identify' AND {new_person}, person_id, NULL)),
        count(DISTINCT if(event = 'brand_created', person_id, NULL)),
        count(DISTINCT person_id)
      FROM events
      WHERE {date_sql}
        AND (
          properties.$raw_user_agent ILIKE '%CreceRankNative-iOS%'
          OR properties.$raw_user_agent ILIKE '%CreceRankNative-Android%'
        )
      GROUP BY app
    """
    platforms = {
        "ios": {"signups": 0, "brands": 0, "active_users": 0},
        "android": {"signups": 0, "brands": 0, "active_users": 0},
    }
    for row in _hogql(query):
        app = str(row[0] if row else "")
        if app not in platforms:
            continue
        platforms[app] = {
            "signups": _num(row[1] if len(row) > 1 else 0),
            "brands": _num(row[2] if len(row) > 2 else 0),
            "active_users": _num(row[3] if len(row) > 3 else 0),
        }
    return platforms


def _live_product(db: Session, date_sql: str, start: str, end: str) -> dict[str, Any]:
    new_person = (
        f"toDate(toTimeZone(person.created_at, '{REPORT_TZ}')) >= '{start}' "
        f"AND toDate(toTimeZone(person.created_at, '{REPORT_TZ}')) <= '{end}'"
    )
    visitors = _hogql(
        f"""
        SELECT count(DISTINCT if({new_person}, person_id, NULL))
        FROM events
        WHERE {date_sql}
        """
    )
    app_users = _num((visitors or [[0]])[0][0] if visitors else 0)
    emails = [
        str(r["email"]).strip().lower().replace("'", "''")
        for r in _rows(
            db,
            """
            SELECT u.email
            FROM users u
            WHERE (u.created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
              AND u.email IS NOT NULL
              AND EXISTS(
                SELECT 1 FROM brands b
                JOIN scans s ON s.brand_id = b.id
                WHERE b.user_id = u.id AND s.source IS DISTINCT FROM 'daily_cron'
              )
            LIMIT 400
            """,
            {"start": date.fromisoformat(start), "end": date.fromisoformat(end), "tz": REPORT_TZ},
        )
        if str(r["email"] or "").strip()
    ]
    result_viewers = 0
    if emails:
        email_list = ", ".join(f"'{email}'" for email in emails)
        viewed = _hogql(
            f"""
            SELECT count(DISTINCT person_id)
            FROM events
            WHERE event = '$pageview'
              AND {date_sql}
              AND (
                properties.$host = 'app.crecerank.com'
                OR properties.$pathname LIKE '/dashboard%'
              )
              AND lower(toString(person.properties.email)) IN ({email_list})
            """
        )
        result_viewers = _num((viewed or [[0]])[0][0] if viewed else 0)
    return {"app_users": app_users, "result_viewers": result_viewers}


def _live_signup_attribution(db: Session, date_sql: str, start: str, end: str) -> list[dict[str, Any]]:
    emails = [
        str(r["email"]).strip().lower().replace("'", "''")
        for r in _rows(
            db,
            """
            SELECT u.email
            FROM users u
            WHERE (u.created_at AT TIME ZONE :tz)::date BETWEEN :start AND :end
              AND u.email IS NOT NULL
            LIMIT 400
            """,
            {"start": date.fromisoformat(start), "end": date.fromisoformat(end), "tz": REPORT_TZ},
        )
        if str(r["email"] or "").strip()
    ]
    if not emails:
        return []
    email_list = ", ".join(f"'{email}'" for email in emails)
    rows = _hogql(
        f"""
        SELECT
          lower(toString(person.properties.email)),
          any(person.properties.$initial_utm_source),
          any(person.properties.$initial_utm_medium),
          any(person.properties.$initial_utm_campaign),
          any(person.properties.$initial_referring_domain)
        FROM events
        WHERE {date_sql}
          AND lower(toString(person.properties.email)) IN ({email_list})
        GROUP BY 1
        """
    )
    out: list[dict[str, Any]] = []
    for row in rows:
        email = str(row[0] if row else "").strip().lower()
        if not email:
            continue

        def blank(value: Any) -> str | None:
            text_value = str(value or "").strip()
            if not text_value or text_value.lower() in {"null", "undefined"}:
                return None
            return text_value

        out.append(
            {
                "email": email,
                "source": blank(row[1] if len(row) > 1 else None),
                "medium": blank(row[2] if len(row) > 2 else None),
                "campaign": blank(row[3] if len(row) > 3 else None),
                "referring_domain": blank(row[4] if len(row) > 4 else None),
            }
        )
    return out
