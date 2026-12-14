"""Mails a cuentas que se registraron y no crearon marca."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.auth.email_resend import (
    KIND_NEVER_STARTED,
    KIND_SETUP_ABANDONED,
    build_no_brand_nudge_email,
)
from app.auth.no_brand_nudge import (
    MAX_HOURS_AFTER_SIGNUP,
    nudge_kind_for_user,
    skip_reason_for_nudge,
)
from app.plans import PLAN_EQUIPO, PLAN_PRUEBA

UY = ZoneInfo("America/Montevideo")


def _user(**kwargs):
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    created = now - timedelta(hours=26)
    data = {
        "id": "u1",
        "email": "ana@acme.com",
        "name": "Ana Pérez",
        "plan": PLAN_PRUEBA,
        "created_at": created,
        "trial_ends_at": datetime(2099, 1, 1, tzinfo=timezone.utc),
        "post_registration_onboarding_completed_at": None,
        "no_brand_nudge_sent_at": None,
        "no_brand_nudge_kind": None,
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_kind_never_started_vs_setup_abandoned():
    assert nudge_kind_for_user(_user()) == KIND_NEVER_STARTED
    seen = datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc)
    assert nudge_kind_for_user(_user(post_registration_onboarding_completed_at=seen)) == KIND_SETUP_ABANDONED


def test_sends_same_day_and_up_to_24_hours():
    now = datetime(2026, 10, 21, 20, 0, tzinfo=UY)
    same_day = _user(created_at=datetime(2026, 10, 21, 18, 49, tzinfo=UY))
    assert skip_reason_for_nudge(same_day, owns_brand=False, is_member=False, now=now) is None
    at_cap = _user(created_at=now - timedelta(hours=MAX_HOURS_AFTER_SIGNUP))
    assert skip_reason_for_nudge(at_cap, owns_brand=False, is_member=False, now=now) is None


def test_too_old_after_24_hours():
    now = datetime(2026, 10, 24, 11, 0, tzinfo=UY)
    # Alta mar 21 18:49 UY. El vie 24 ya pasaron más de 24 h: no se manda.
    late = _user(created_at=datetime(2026, 10, 21, 18, 49, tzinfo=UY))
    assert skip_reason_for_nudge(late, owns_brand=False, is_member=False, now=now) == "too_old"
    just_over = _user(created_at=now - timedelta(hours=MAX_HOURS_AFTER_SIGNUP, minutes=1))
    assert skip_reason_for_nudge(just_over, owns_brand=False, is_member=False, now=now) == "too_old"


def test_skip_has_brand_member_admin_and_already_sent():
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    user = _user()
    assert skip_reason_for_nudge(user, owns_brand=True, is_member=False, now=now) == "has_brand"
    assert skip_reason_for_nudge(user, owns_brand=False, is_member=True, now=now) == "brand_member"
    sent = _user(no_brand_nudge_sent_at=now - timedelta(hours=1))
    assert skip_reason_for_nudge(sent, owns_brand=False, is_member=False, now=now) == "already_sent"
    equipo = _user(plan=PLAN_EQUIPO)
    assert skip_reason_for_nudge(equipo, owns_brand=False, is_member=False, now=now) == "admin_or_equipo"


def test_mailerlite_day_does_not_block_inside_24_hours():
    # Alta lunes 10:00 UY; el mismo día a las 12:00 entra, aunque sea día 0.
    created = datetime(2026, 9, 14, 10, 0, tzinfo=UY)
    now = datetime(2026, 9, 14, 12, 0, tzinfo=UY)
    user = _user(created_at=created)
    assert skip_reason_for_nudge(user, owns_brand=False, is_member=False, now=now) is None


def test_email_bodies_differ_by_kind():
    setup = "https://app.crecerank.com/setup"
    subj1, html1, text1 = build_no_brand_nudge_email(
        KIND_NEVER_STARTED, name="Juan Yuyero", setup_url=setup
    )
    subj2, html2, text2 = build_no_brand_nudge_email(
        KIND_SETUP_ABANDONED, name="Paula Barragán", setup_url=setup
    )
    assert subj1 == "Falta pegar la URL de tu sitio web"
    assert subj1 != subj2
    assert "Falta agregar tu marca" in html1
    assert "Dejaste la marca a medias" in html2
    assert "Hola, Juan" in html1
    assert "Hola, Paula" in html2
    assert "web funcional" in html1 and "web funcional" in html2
    assert "Terminar de agregar marca" in html1 and "Terminar de agregar marca" in html2
    assert "Si necesitas ayuda, escríbeme por WhatsApp" in html1
    assert "email/whatsapp.png" in html1
    assert "Si el botón no funciona" not in html1
    assert "escribime" not in html1 and "Pegá" not in html1 and "tenés" not in html1
    assert "escribime" not in html2 and "Pegá" not in html2 and "tenés" not in html2
    assert "wa.me/59898579157" in html1 and "wa.me/59898579157" in html2
    assert "utm_campaign=no_brand_nudge_never_started" in html1
    assert "utm_campaign=no_brand_nudge_setup_abandoned" in html2
    assert "https://app.crecerank.com/setup" in html1 and "https://app.crecerank.com/setup" in html2
    assert "localhost" not in html1 and "localhost" not in html2
    assert "ChatGPT" in text1
    assert "web funcional" in text2.lower()


def test_email_cta_falls_back_from_localhost(monkeypatch):
    monkeypatch.setenv("APP_URL", "http://localhost:5173")
    _subj, html, _text = build_no_brand_nudge_email(
        KIND_NEVER_STARTED, name="Juan", setup_url="http://localhost:5173/setup"
    )
    assert "https://app.crecerank.com/setup" in html
    assert "localhost" not in html


def test_backlog_sends_old_accounts_outside_24_hours():
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    old = _user(created_at=now - timedelta(days=40))
    assert skip_reason_for_nudge(old, owns_brand=False, is_member=False, now=now) == "too_old"
    assert skip_reason_for_nudge(
        old, owns_brand=False, is_member=False, now=now, include_backlog=True
    ) is None
    fresh = _user(created_at=now - timedelta(hours=2))
    assert skip_reason_for_nudge(fresh, owns_brand=False, is_member=False, now=now) is None


def test_cron_dry_run_sends_matching_kind(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import tests.mcp_sqlite  # noqa: F401
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    import app.setup.models  # noqa: F401
    from app.auth.models import User
    from app.auth import no_brand_nudge as nudge
    from app.database import Base
    from app.setup.models import Brand, BrandMember

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine, tables=[User.__table__, Brand.__table__, BrandMember.__table__])
    Session = sessionmaker(bind=engine, future=True)
    db = Session()
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    created = now - timedelta(hours=2)
    u1 = User(
        id="never-1",
        email="nunca@acme.com",
        name="Nunca Arranco",
        plan=PLAN_PRUEBA,
        created_at=created,
        trial_ends_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
    )
    u2 = User(
        id="setup-1",
        email="setup@acme.com",
        name="Setup A medias",
        plan=PLAN_PRUEBA,
        created_at=created,
        trial_ends_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
        post_registration_onboarding_completed_at=created + timedelta(minutes=2),
    )
    u3 = User(
        id="brand-1",
        email="marca@acme.com",
        name="Ya Tengo",
        plan=PLAN_PRUEBA,
        created_at=created,
        trial_ends_at=datetime(2099, 1, 1, tzinfo=timezone.utc),
    )
    db.add_all([u1, u2, u3])
    db.commit()
    db.add(Brand(id="b1", user_id="brand-1", url="https://acme.com", country_iso="AR"))
    db.commit()

    sent = []
    monkeypatch.setattr(nudge, "no_brand_nudge_cron_enabled", lambda: True)
    monkeypatch.setattr(
        nudge,
        "send_no_brand_nudge_email",
        lambda to, kind, name=None, setup_url=None: sent.append((to, kind, name)) or True,
    )

    out = nudge.run_no_brand_nudge_cron(db, dry_run=False, now=now)
    db.close()
    assert out["sent"] == 2
    kinds = {email: kind for email, kind, _name in sent}
    assert kinds["nunca@acme.com"] == KIND_NEVER_STARTED
    assert kinds["setup@acme.com"] == KIND_SETUP_ABANDONED
    assert "marca@acme.com" not in kinds
