"""Mails al vencer la prueba gratis."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.auth.email_resend import (
    KIND_TRIAL_ENDING,
    KIND_TRIAL_EXPIRED_D14,
    KIND_TRIAL_EXPIRED_D2,
    TRIAL_WINBACK_CODE,
    build_trial_winback_email,
)
from app.auth.trial_winback import (
    pick_top_rival_name,
    skip_reason_for_winback,
    trial_calendar_offset_days,
    winback_kind_for_offset,
)
from app.plans import PLAN_EQUIPO, PLAN_INICIAL, PLAN_PRUEBA

UY = ZoneInfo("America/Montevideo")


def _user(**kwargs):
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    data = {
        "id": "u1",
        "email": "ana@acme.com",
        "name": "Ana Pérez",
        "plan": PLAN_PRUEBA,
        "created_at": now - timedelta(days=13),
        "trial_ends_at": now + timedelta(days=1),
        "trial_ending_nudge_sent_at": None,
        "trial_expired_d2_nudge_sent_at": None,
        "trial_expired_d14_nudge_sent_at": None,
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_offset_maps_to_kind():
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    assert trial_calendar_offset_days(_user(trial_ends_at=now + timedelta(days=1)), now) == 1
    assert winback_kind_for_offset(1) == KIND_TRIAL_ENDING
    ended = now - timedelta(days=2)
    assert trial_calendar_offset_days(_user(trial_ends_at=ended), now) == -2
    assert winback_kind_for_offset(-2) == KIND_TRIAL_EXPIRED_D2
    assert winback_kind_for_offset(-14) == KIND_TRIAL_EXPIRED_D14
    assert winback_kind_for_offset(0) is None


def test_skip_paid_admin_and_already_sent():
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    assert skip_reason_for_winback(_user(plan=PLAN_INICIAL), now=now) == "not_trial"
    assert skip_reason_for_winback(_user(plan=PLAN_EQUIPO), now=now) == "admin_or_equipo"
    sent = _user(trial_ending_nudge_sent_at=now)
    assert skip_reason_for_winback(sent, kind=KIND_TRIAL_ENDING, now=now) == "already_sent"


def test_send_on_matching_days_only():
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)
    ending = _user(trial_ends_at=now + timedelta(days=1))
    assert skip_reason_for_winback(ending, now=now) is None
    too_early = _user(trial_ends_at=now + timedelta(days=3))
    assert skip_reason_for_winback(too_early, now=now) == "wrong_day"
    d2 = _user(trial_ends_at=now - timedelta(days=2))
    assert skip_reason_for_winback(d2, now=now) is None
    d14 = _user(trial_ends_at=now - timedelta(days=14))
    assert skip_reason_for_winback(d14, now=now) is None


def test_pick_top_rival_name():
    assert pick_top_rival_name(None) is None
    assert pick_top_rival_name({"competitors": []}) is None
    name = pick_top_rival_name(
        {
            "competitors": [
                {"name": "Yo", "visibility_pct": 80, "is_own_brand": True},
                {"name": "Rival A", "visibility_pct": 22},
                {"name": "Rival B", "visibility_pct": 41},
            ]
        }
    )
    assert name == "Rival B"
    assert (
        pick_top_rival_name(
            {
                "competitors": [{"display_name": "Semrush", "visibility_pct": 12, "is_own_brand": False}],
            }
        )
        == "Semrush"
    )
    assert (
        pick_top_rival_name(
            {
                "competitors_by_prompt": {
                    "p1": [{"name": "Ahrefs", "visibility_pct": 30}],
                }
            }
        )
        == "Ahrefs"
    )


def test_email_bodies_and_tuteo():
    _s1, html1, text1 = build_trial_winback_email(KIND_TRIAL_ENDING, name="Juan Yuyero")
    _s2, html2, _t2 = build_trial_winback_email(KIND_TRIAL_EXPIRED_D2, name="Paula")
    _s3, html3, _t3 = build_trial_winback_email(
        KIND_TRIAL_EXPIRED_D14, name="Luis", rival_name="Clínica Norte"
    )
    assert "Mañana dejas de recibir" in _s1
    assert "Súmate" in html1 and "recibí" not in html1.lower()
    assert "Análisis automático semanal" in html1
    assert "videollamada con experto GEO" in html1
    assert "email/trial/ending-manana.gif" in html1
    assert "https://app.crecerank.com/email/trial/ending-manana.gif" in html1
    assert "giphy.com" not in html1
    assert "https://app.crecerank.com/perfil?" in html1
    assert "tab=pagos" in html1
    assert "reason=trial_winback" in html1
    assert "Hola, Juan" in html1
    assert TRIAL_WINBACK_CODE in html2 and "17%" in html2
    assert "secreto" in html2.lower()
    assert "email/trial/secret-chatgpt.png" in html2
    assert "Clínica Norte" in html3 and "+12%" in html3
    assert "Visibilidad IA" in html3 and "Tu web" in html3
    assert "hasta mañana" in html3.lower()
    assert "Sumate" not in html1 and "Sumate" not in html2
    assert "tenés" not in html1 and "dejás" not in html1
    assert "localhost" not in html1
    assert "ChatGPT" in text1


def test_d14_fallback_without_rival():
    subj, html, _ = build_trial_winback_email(KIND_TRIAL_EXPIRED_D14, name="Ana")
    assert subj.startswith("Tu competencia")
    assert "Vimos que tu competencia" in html


def test_cron_sends_matching_kinds(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import tests.mcp_sqlite  # noqa: F401
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    import app.dashboard.models  # noqa: F401
    import app.setup.models  # noqa: F401
    from app.auth.models import User
    from app.auth import trial_winback as wb
    from app.database import Base

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine, tables=[User.__table__])
    Session = sessionmaker(bind=engine, future=True)
    db = Session()
    now = datetime(2026, 9, 21, 14, 0, tzinfo=timezone.utc)

    u_end = User(
        id="end-1",
        email="manana@acme.com",
        name="Mañana Vence",
        plan=PLAN_PRUEBA,
        created_at=now - timedelta(days=13),
        trial_ends_at=now + timedelta(days=1),
    )
    u_d2 = User(
        id="d2-1",
        email="d2@acme.com",
        name="Hace Dos",
        plan=PLAN_PRUEBA,
        created_at=now - timedelta(days=16),
        trial_ends_at=now - timedelta(days=2),
    )
    u_paid = User(
        id="paid-1",
        email="pago@acme.com",
        name="Ya Pago",
        plan=PLAN_INICIAL,
        created_at=now - timedelta(days=20),
        trial_ends_at=None,
    )
    db.add_all([u_end, u_d2, u_paid])
    db.commit()

    sent = []
    monkeypatch.setattr(wb, "trial_winback_cron_enabled", lambda: True)
    monkeypatch.setattr(
        wb,
        "send_trial_winback_email",
        lambda to, kind, name=None, rival_name=None: sent.append((to, kind)) or True,
    )
    monkeypatch.setattr(wb, "rival_name_for_user", lambda _db, _uid: None)

    out = wb.run_trial_winback_cron(db, dry_run=False, now=now)
    db.close()
    assert out["sent"] == 2
    kinds = {email: kind for email, kind in sent}
    assert kinds["manana@acme.com"] == KIND_TRIAL_ENDING
    assert kinds["d2@acme.com"] == KIND_TRIAL_EXPIRED_D2
    assert "pago@acme.com" not in kinds
