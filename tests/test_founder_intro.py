"""Mail del fundador, 1 h después del alta, y la reserva en Cal.com."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.auth.founder_intro import (
    apply_calcom_webhook,
    booking_url_for,
    build_founder_intro_email,
    run_founder_intro_cron,
    skip_reason_for_founder_intro,
    sync_founder_intro_bookings,
    verify_calcom_signature,
)
from app.plans import PLAN_EQUIPO, PLAN_PRUEBA

NOW = datetime(2026, 10, 8, 15, 0, tzinfo=timezone.utc)


def _user(**kwargs):
    data = {
        "id": "u1",
        "email": "ana@example.com",
        "name": "Ana",
        "plan": PLAN_PRUEBA,
        "created_at": NOW - timedelta(hours=1, minutes=10),
        "active_brand_id": "b1",
        "founder_intro_sent_at": None,
        "founder_intro_booked_at": None,
        "founder_intro_booking_uid": None,
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


def _brand(**kwargs):
    data = {
        "id": "b1",
        "url": "https://www.inmobiliaria-demo.com",
        "official_name": "Inmobiliaria Demo",
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_founder_intro_copy_uses_company_and_web():
    user = _user()
    subject, html, text = build_founder_intro_email(user, company="Inmobiliaria Demo", web="inmobiliaria-demo.com")
    assert subject == "Tengo mi agenda abierta para ti y Inmobiliaria Demo"
    assert "hacer que inmobiliaria-demo.com aparezca" in text
    assert "Hola, soy Sebastián, fundador de CreceRank." in text
    assert "Saludos,\nSebastián" in text
    assert ">Elegir un horario</a>" in html
    assert "utm_campaign=founder_intro" in text
    assert "utm_content=u1" in text
    assert "inmobiliaria-demo.com" in html
    link = booking_url_for(user)
    assert html.count("cal.com") == 1
    assert link.startswith("https://cal.com/crecerank/demo?")
    assert "email=ana%40inmobiliaria-demo.com" in link
    assert "metadata[user_id]=u1" in link


def test_founder_intro_waits_one_hour_and_needs_a_brand():
    brand = _brand()
    assert skip_reason_for_founder_intro(_user(), brand=brand, now=NOW) is None
    early = _user(created_at=NOW - timedelta(minutes=30))
    assert skip_reason_for_founder_intro(early, brand=brand, now=NOW) == "too_soon"
    assert skip_reason_for_founder_intro(_user(), brand=None, now=NOW) == "no_brand"
    old = _user(created_at=NOW - timedelta(hours=49))
    assert skip_reason_for_founder_intro(old, brand=brand, now=NOW) == "too_old"
    sent = _user(founder_intro_sent_at=NOW)
    assert skip_reason_for_founder_intro(sent, brand=brand, now=NOW) == "already_sent"
    equipo = _user(plan=PLAN_EQUIPO)
    assert skip_reason_for_founder_intro(equipo, brand=brand, now=NOW) == "admin_or_equipo"


def test_founder_intro_cron_dry_run_does_not_send():
    user = _user()
    brand = _brand()
    db = MagicMock()
    with patch("app.auth.founder_intro.list_founder_intro_candidates", return_value=[user]), patch(
        "app.auth.founder_intro.brand_for_founder_intro", return_value=brand
    ), patch("app.auth.email_resend.send_email") as send:
        out = run_founder_intro_cron(db, dry_run=True, now=NOW)
    send.assert_not_called()
    assert out["queued"] == 1
    assert out["sent"] == 0
    assert out["recipients"][0]["subject"] == "Tengo mi agenda abierta para ti y Inmobiliaria Demo"
    assert out["recipients"][0]["web"] == "inmobiliaria-demo.com"
    assert user.founder_intro_sent_at is None


def test_calcom_signature_and_booking_attribution():
    import hashlib
    import hmac

    body = b'{"triggerEvent":"BOOKING_CREATED"}'
    secret = "cal-secret"
    good = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_calcom_signature(secret, body, good) is True
    assert verify_calcom_signature(secret, body, "nope") is False

    user = _user(founder_intro_sent_at=NOW - timedelta(minutes=20))
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = user
    payload = {
        "triggerEvent": "BOOKING_CREATED",
        "payload": {
            "uid": "book-1",
            "attendees": [{"email": "ana@example.com", "name": "Ana"}],
            "metadata": {"utm_campaign": "founder_intro", "user_id": "u1"},
        },
    }
    with patch("app.auth.founder_intro._audit_booking"):
        out = apply_calcom_webhook(db, payload)
    assert out["recorded"] is True
    assert user.founder_intro_booking_uid == "book-1"
    assert user.founder_intro_booked_at is not None

    with patch("app.auth.founder_intro._audit_booking"):
        again = apply_calcom_webhook(db, payload)
    assert again["reason"] == "idempotent"

    stranger = _user(founder_intro_sent_at=None, founder_intro_booked_at=None, founder_intro_booking_uid=None)
    db.query.return_value.filter.return_value.first.return_value = stranger
    other = {
        "triggerEvent": "BOOKING_CREATED",
        "payload": {"uid": "book-2", "attendees": [{"email": "otra@x.com"}]},
    }
    assert apply_calcom_webhook(db, other)["reason"] == "not_from_email"
    assert stranger.founder_intro_booked_at is None


def test_sync_bookings_uses_cal_api(monkeypatch):
    user = _user(founder_intro_sent_at=NOW - timedelta(minutes=20))
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = user
    monkeypatch.setenv("CAL_API_KEY", "cal_test")
    booking = {
        "uid": "book-9",
        "status": "accepted",
        "attendees": [{"email": "ana@example.com", "name": "Ana"}],
        "metadata": {"utm_campaign": "founder_intro", "user_id": "u1"},
    }
    monkeypatch.setattr("app.auth.founder_intro._fetch_cal_bookings", lambda: [booking])
    with patch("app.auth.founder_intro._audit_booking"):
        out = sync_founder_intro_bookings(db)
    assert out["seen"] == 1 and out["recorded"] == 1
    assert user.founder_intro_booking_uid == "book-9"

    monkeypatch.delenv("CAL_API_KEY")
    assert sync_founder_intro_bookings(db)["reason"] == "CAL_API_KEY no configurada"
