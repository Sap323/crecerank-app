"""Métricas de mails Resend: firma Svix, eventos del webhook, registro al enviar y agregados."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401  (JSONB → JSON en sqlite)
import app.auth.models  # noqa: F401  (configura los mappers relacionados)
import app.billing.models  # noqa: F401
import app.setup.models  # noqa: F401
from app.dashboard.models import EmailDelivery
from app.email_stats import service as es


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:", future=True)
    EmailDelivery.__table__.create(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    try:
        yield s
    finally:
        s.close()


def _sign(secret: str, msg_id: str, ts: str, body: bytes) -> str:
    key = base64.b64decode(secret[len("whsec_"):])
    return "v1," + base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()


def test_verify_svix_signature_ok_and_bad():
    secret = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()
    body = b'{"type":"email.opened"}'
    ts = str(int(time.time()))
    headers = {"svix-id": "msg_1", "svix-timestamp": ts, "svix-signature": "v1,AAAA " + _sign(secret, "msg_1", ts, body)}
    assert es.verify_svix_signature(secret, headers, body)
    assert es.verify_svix_signature(
        secret,
        {"webhook-id": "msg_1", "webhook-timestamp": ts, "webhook-signature": _sign(secret, "msg_1", ts, body)},
        body,
    )
    assert not es.verify_svix_signature(secret, headers, body + b" ")  # body distinto
    assert not es.verify_svix_signature(secret, {**headers, "svix-timestamp": str(int(time.time()) - 3600)}, body)  # viejo
    assert not es.verify_svix_signature("", headers, body)


def test_tags_to_dict_accepts_list_and_object():
    assert es.tags_to_dict([{"name": "template", "value": "geo_digest"}, {"name": "topic", "value": "ugc"}]) == {"template": "geo_digest", "topic": "ugc"}
    assert es.tags_to_dict({"template": "scan_ready_success"}) == {"template": "scan_ready_success"}
    assert es.tags_to_dict(None) == {}


def test_record_sent_and_webhook_lifecycle(db):
    row = es.record_sent("re_123", to="ana@acme.com", subject="Base técnica de Acme", tags=[{"name": "template", "value": "geo_digest_test"}, {"name": "topic", "value": "technical"}, {"name": "brand_id", "value": "b1"}], db=db)
    assert row is not None and row.template == "geo_digest" and row.is_test is True and row.topic == "technical" and row.last_event == "sent"

    es.apply_webhook_event(db, {"type": "email.delivered", "created_at": "2026-09-14T10:00:00.000Z", "data": {"email_id": "re_123"}})
    es.apply_webhook_event(db, {"type": "email.opened", "created_at": "2026-09-14T10:05:00.000Z", "data": {"email_id": "re_123"}})
    es.apply_webhook_event(db, {"type": "email.opened", "created_at": "2026-09-14T10:06:00.000Z", "data": {"email_id": "re_123"}})
    es.apply_webhook_event(
        db,
        {"type": "email.clicked", "created_at": "2026-09-14T10:07:00.000Z", "data": {"email_id": "re_123", "click": {"link": "https://app.crecerank.com/accionables-geo?utm_content=cta_technical"}}},
    )
    r = db.query(EmailDelivery).filter_by(provider_id="re_123").one()
    assert r.last_event == "clicked" and r.open_count == 2 and r.click_count == 1
    assert r.delivered_at and r.opened_at and r.clicked_at
    assert r.opened_at.isoformat().startswith("2026-09-14T10:05")  # primera apertura
    assert [e["type"] for e in r.events] == ["delivered", "opened", "opened", "clicked"]
    assert r.events[-1]["link"].startswith("https://app.crecerank.com")

    # Un evento posterior "delivered" (fuera de orden) no baja el estado.
    es.apply_webhook_event(db, {"type": "email.delivered", "created_at": "2026-09-14T10:08:00.000Z", "data": {"email_id": "re_123"}})
    assert db.query(EmailDelivery).filter_by(provider_id="re_123").one().last_event == "clicked"


def test_webhook_creates_row_for_unknown_email_with_tags_object(db):
    es.apply_webhook_event(
        db,
        {
            "type": "email.bounced",
            "created_at": "2026-09-14T11:00:00Z",
            "data": {"email_id": "re_999", "to": ["x@y.com"], "subject": "Hola", "tags": {"template": "scan_ready_success"}},
        },
    )
    r = db.query(EmailDelivery).filter_by(provider_id="re_999").one()
    assert r.template == "scan_ready_success" and r.to_email == "x@y.com" and r.last_event == "bounced" and r.bounced_at
    assert es.apply_webhook_event(db, {"type": "contact.created", "data": {}}) is None


def test_stats_aggregates_rates_by_template_and_topic(db):
    for i, (topic, ev) in enumerate([("technical", "clicked"), ("technical", "opened"), ("ugc", "delivered"), ("ugc", "bounced")]):
        es.record_sent(f"re_{i}", to=f"u{i}@x.com", subject="s", tags=[{"name": "template", "value": "geo_digest"}, {"name": "topic", "value": topic}], db=db)
        es.apply_webhook_event(db, {"type": f"email.{ev}", "created_at": "2026-09-14T12:00:00Z", "data": {"email_id": f"re_{i}", "click": {"link": "https://a/b"} if ev == "clicked" else None}})
    es.record_sent("re_t", to="t@x.com", subject="test", tags=[{"name": "template", "value": "geo_digest_test"}], db=db)  # excluido por default
    es.record_sent("re_s", to="s@x.com", subject="scan", tags=[{"name": "template", "value": "scan_ready_success"}], db=db)

    out = es.stats(db, days=30)
    assert out["totals"]["sent"] == 5  # 4 digest + 1 scan (sin el test)
    assert out["include_operator"] is False
    tech = next(t for t in out["by_topic"] if t["topic"] == "technical")
    assert tech["sent"] == 2 and tech["opened"] == 2 and tech["clicked"] == 1
    assert tech["open_rate"] == 100.0 and tech["click_rate"] == 50.0 and tech["ctor"] == 50.0
    ugc = next(t for t in out["by_topic"] if t["topic"] == "ugc")
    assert ugc["delivered"] == 1 and ugc["bounced"] == 1 and ugc["bounce_rate"] == 50.0
    digest = next(t for t in out["by_template"] if t["template"] == "geo_digest")
    assert digest["sent"] == 4
    assert out["top_links"] == [{"link": "https://a/b", "label": "a/b", "clicks": 1}]
    assert "scan_ready_success" in out["templates_available"]
    assert es.stats(db, days=30, include_tests=True)["totals"]["sent"] == 6
    assert es.stats(db, days=30, template="scan_ready_success")["totals"]["sent"] == 1


def test_clicked_links_group_the_same_destination(db):
    password_a = "https://app.crecerank.com/set-password?token=aaa&utm_campaign=signup_magic_link&utm_content=cta_set_password"
    password_b = "https://app.crecerank.com/set-password?token=bbb&utm_content=link_set_password"
    es.record_sent("re_a", to="a@x.com", subject="s", tags=[{"name": "template", "value": "signup_magic_link"}], db=db)
    es.record_sent("re_b", to="b@x.com", subject="s", tags=[{"name": "template", "value": "signup_magic_link"}], db=db)
    es.record_sent("re_w", to="c@x.com", subject="s", tags=[{"name": "template", "value": "geo_digest"}], db=db)
    for pid, link in (("re_a", password_a), ("re_b", password_b), ("re_w", "https://wa.me/598111"), ("re_w", "https://wa.me/598222")):
        es.apply_webhook_event(
            db,
            {"type": "email.clicked", "created_at": "2026-09-14T12:00:00Z", "data": {"email_id": pid, "click": {"link": link}}},
        )
    links = {row["label"]: row for row in es.stats(db, days=30)["top_links"]}
    assert links["Crear contraseña"]["clicks"] == 2
    assert links["Crear contraseña"]["link"] == "https://app.crecerank.com/set-password"
    assert "token" not in links["Crear contraseña"]["link"]
    assert links["WhatsApp"]["clicks"] == 2
    assert links["WhatsApp"]["link"] == "https://wa.me"


def test_founder_intro_recent_says_if_cal_was_booked(db, monkeypatch):
    es.record_sent("re_f", to="ana@acme.com", subject="agenda", tags=[{"name": "template", "value": "founder_intro"}], db=db)
    monkeypatch.setattr(es, "_founder_booked_by_email", lambda _db, emails: {"ana@acme.com": True})
    row = next(r for r in es.stats(db, days=30)["recent"] if r["template"] == "founder_intro")
    assert row["cal_booked"] is True


def test_stats_excludes_operator_only_emails(db, monkeypatch):
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)
    monkeypatch.delenv("GEO_DIGEST_UNREACHABLE_ALERT_EMAIL", raising=False)
    monkeypatch.delenv("PURCHASE_NOTIFY_EMAIL", raising=False)
    op = "admin@example.com"
    es.record_sent(
        "re_d",
        to="ana@acme.com",
        subject="digest",
        tags=[{"name": "template", "value": "geo_digest"}, {"name": "topic", "value": "competitors"}],
        db=db,
    )
    es.record_sent("re_u", to=op, subject="sitio", tags=[{"name": "template", "value": "geo_digest_unreachable"}], db=db)
    es.record_sent("re_a", to=op, subject="compra", tags=[{"name": "template", "value": "admin_purchase"}], db=db)
    es.record_sent("re_x", to=op, subject="histórico", tags=None, db=db)
    es.record_sent("re_c", to="ana@acme.com", subject="Completa tu registro en CreceRank", tags=None, db=db)
    es.record_sent("re_unknown", to="ana@acme.com", subject="link", tags=None, db=db)
    es.record_sent("re_s", to=op, subject="listo", tags=[{"name": "template", "value": "scan_ready_success"}], db=db)

    out = es.stats(db, days=30)
    assert out["totals"]["sent"] == 3  # digest + registro inferido + scan al admin-como-usuario
    templates = {t["template"] for t in out["by_template"]}
    assert templates == {"geo_digest", "signup_magic_link", "scan_ready_success"}
    assert "(sin plantilla)" not in templates
    assert "geo_digest_unreachable" not in out["templates_available"]
    assert "admin_purchase" not in out["templates_available"]
    topics = {t["topic"] for t in out["by_topic"]}
    assert topics == {"competitors"}
    recent_to = {m["to_email"] for m in out["recent"]}
    assert op not in recent_to
    assert "ana@acme.com" in recent_to
    with_op = es.stats(db, days=30, include_operator=True)
    assert with_op["totals"]["sent"] == 7
    assert "geo_digest_unreachable" in {t["template"] for t in with_op["by_template"]}


def test_stats_hides_mails_outside_the_analysis(db):
    es.record_sent("re_d", to="ana@acme.com", subject="digest", tags=[{"name": "template", "value": "geo_digest"}], db=db)
    for i, tpl in enumerate(
        ("scan_ready_error", "brand_share_invite", "brand_share_accepted", "no_brand_nudge_never_started")
    ):
        es.record_sent(f"re_h{i}", to="ana@acme.com", subject="s", tags=[{"name": "template", "value": tpl}], db=db)

    out = es.stats(db, days=30, include_upcoming=False)
    assert out["totals"]["sent"] == 1
    assert {t["template"] for t in out["by_template"]} == {"geo_digest"}
    hidden = {"scan_ready_error", "brand_share_invite", "brand_share_accepted", "no_brand_nudge_never_started"}
    assert hidden.isdisjoint(out["templates_available"])
    assert all(m["template"] != "scan_ready_error" for m in out["recent"])


def test_stats_paginates_recent(db):
    for i in range(25):
        es.record_sent(
            f"re_p{i}",
            to=f"u{i}@x.com",
            subject="s",
            tags=[{"name": "template", "value": "geo_digest"}],
            db=db,
        )
    page1 = es.stats(db, days=30, recent_limit=20, recent_offset=0, include_upcoming=False)
    assert page1["recent_total"] == 25
    assert len(page1["recent"]) == 20
    assert page1["upcoming"] == []
    page2 = es.stats(db, days=30, recent_limit=20, recent_offset=20, include_upcoming=False)
    assert len(page2["recent"]) == 5
    assert page2["recent_offset"] == 20


def test_list_upcoming_campaign_emails(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from app.email_stats import upcoming as up
    from app.plans import PLAN_PRUEBA

    uy = ZoneInfo("America/Montevideo")
    now = datetime(2026, 9, 21, 12, 0, tzinfo=uy)
    created = datetime(2026, 9, 21, 10, 0, tzinfo=uy)
    nudge = SimpleNamespace(
        id="n1",
        email="sinmarca@acme.com",
        name="Sin Marca",
        plan=PLAN_PRUEBA,
        created_at=created,
        trial_ends_at=datetime(2099, 1, 1, tzinfo=uy),
        post_registration_onboarding_completed_at=None,
        no_brand_nudge_sent_at=None,
        no_brand_nudge_kind=None,
    )
    trial = SimpleNamespace(
        id="t1",
        email="trial@acme.com",
        name="Trial",
        plan=PLAN_PRUEBA,
        created_at=created,
        trial_ends_at=datetime(2026, 9, 22, 18, 0, tzinfo=timezone.utc),
        trial_ending_nudge_sent_at=None,
        trial_expired_d2_nudge_sent_at=None,
        trial_expired_d14_nudge_sent_at=None,
    )
    monkeypatch.setattr(up, "list_nudge_candidates", lambda db, now_arg: [nudge])
    monkeypatch.setattr(up, "user_owns_any_brand", lambda db, uid: False)
    monkeypatch.setattr(up, "user_has_shared_brand_access", lambda db, uid: False)
    monkeypatch.setattr(up, "list_winback_candidates", lambda db, now_arg: [trial])
    monkeypatch.setattr(up, "rival_name_for_user", lambda db, uid: None)
    monkeypatch.delenv("GEO_DIGEST_CRON_ENABLED", raising=False)

    rows = up.list_upcoming_campaign_emails(object(), days_ahead=1, now=now)
    by_email = {r["to_email"]: r for r in rows}
    assert by_email["sinmarca@acme.com"]["template"] == "no_brand_nudge_never_started"
    assert by_email["sinmarca@acme.com"]["send_on"] == "2026-09-21"
    assert by_email["sinmarca@acme.com"]["send_at"] == "13:00"
    assert by_email["trial@acme.com"]["template"] == "trial_winback_ending_tomorrow"
    assert by_email["trial@acme.com"]["send_on"] == "2026-09-21"
    assert by_email["trial@acme.com"]["send_at"] == "11:00"
    assert by_email["sinmarca@acme.com"]["user_id"] == "n1"


def test_upcoming_no_brand_nudge_listed_once(monkeypatch):
    """Una sola fila: el próximo cron horario, dentro de las 24 h."""
    from datetime import datetime, timedelta
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from app.email_stats import upcoming as up
    from app.plans import PLAN_PRUEBA

    uy = ZoneInfo("America/Montevideo")
    now = datetime(2026, 9, 21, 18, 0, tzinfo=uy)
    # Alta 20:28 UY del 20. A las 19:00 del 21 todavía no cumplió 24 h.
    created = datetime(2026, 9, 20, 20, 28, tzinfo=uy)
    nudge = SimpleNamespace(
        id="juan1",
        email="lead@example.com",
        name="Juan Yuyero Alen",
        plan=PLAN_PRUEBA,
        created_at=created,
        trial_ends_at=datetime(2099, 1, 1, tzinfo=uy),
        post_registration_onboarding_completed_at=created + timedelta(minutes=1),
        no_brand_nudge_sent_at=None,
        no_brand_nudge_kind=None,
    )
    monkeypatch.setattr(up, "list_nudge_candidates", lambda db, now_arg: [nudge])
    monkeypatch.setattr(up, "user_owns_any_brand", lambda db, uid: False)
    monkeypatch.setattr(up, "user_has_shared_brand_access", lambda db, uid: False)
    monkeypatch.setattr(up, "list_winback_candidates", lambda db, now_arg: [])
    monkeypatch.delenv("GEO_DIGEST_CRON_ENABLED", raising=False)

    rows = [r for r in up.list_upcoming_campaign_emails(object(), days_ahead=7, now=now) if r["to_email"] == "lead@example.com"]
    assert len(rows) == 1
    assert rows[0]["send_on"] == "2026-09-21"
    assert rows[0]["send_at"] == "19:00"
    assert rows[0]["template"] == "no_brand_nudge_setup_abandoned"


def test_upcoming_lists_geo_digest_on_friday_and_rotates_topic(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from app.email_stats import upcoming as up

    uy = ZoneInfo("America/Montevideo")
    # Jueves 8 oct 2026 → viernes 9 y miércoles 14 entran en los 6 días siguientes.
    now = datetime(2026, 10, 8, 9, 0, tzinfo=uy)
    user = SimpleNamespace(id="u1", email="ana@acme.com", name="Ana")
    brand = SimpleNamespace(id="b1", official_name="Acme", url="https://acme.com", user_id="u1")
    monkeypatch.setenv("GEO_DIGEST_CRON_ENABLED", "1")
    monkeypatch.setattr(up, "list_nudge_candidates", lambda db, now_arg: [])
    monkeypatch.setattr(up, "list_winback_candidates", lambda db, now_arg: [])
    monkeypatch.setattr(
        "app.dashboard.geo_digest_cron.digest_cron_candidates",
        lambda db, now=None: ([(user, brand)], {}),
    )
    monkeypatch.setattr(
        up,
        "_digest_snapshot",
        lambda db, user, brand: {
            "subjects": {
                "competitors": {"subject": "Rivales de Acme", "pending": 2},
                "technical": {"subject": "Base técnica de Acme", "pending": 3},
                "measurement": {"subject": "Medición de Acme", "pending": 1},
                "credibility": {"subject": "Credibilidad de Acme", "pending": 1},
            },
            "brand_name": "Acme",
            "paid": False,
            "last_topics": ["competitors"],
        },
    )

    rows = [r for r in up.list_upcoming_campaign_emails(object(), days_ahead=6, now=now) if r["campaign"] == "geo_digest"]
    assert [(r["send_on"], r["send_at"], r["topic"], r["subject"]) for r in rows] == [
        ("2026-10-09", "10:00", "technical", "Base técnica de Acme"),
    ]
    assert rows[0]["to_email"] == "ana@acme.com"
    assert rows[0]["brand_name"] == "Acme"
    assert rows[0]["brand_id"] == "b1"


def test_upcoming_omits_digest_without_a_saved_subject(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from app.email_stats import upcoming as up

    uy = ZoneInfo("America/Montevideo")
    now = datetime(2026, 10, 8, 9, 0, tzinfo=uy)
    user = SimpleNamespace(id="u1", email="diego@cumpleo.com", name="Diego")
    brand = SimpleNamespace(id="b1", official_name=None, url="https://cumpleo.com", user_id="u1")
    monkeypatch.setenv("GEO_DIGEST_CRON_ENABLED", "1")
    monkeypatch.setattr(up, "list_nudge_candidates", lambda db, now_arg: [])
    monkeypatch.setattr(up, "list_winback_candidates", lambda db, now_arg: [])
    monkeypatch.setattr(
        "app.dashboard.geo_digest_cron.digest_cron_candidates",
        lambda db, now=None: ([(user, brand)], {}),
    )
    monkeypatch.setattr(
        up,
        "_digest_snapshot",
        lambda db, user, brand: {"subjects": {}, "brand_name": "cumpleo.com", "paid": False, "last_topics": []},
    )

    rows = [r for r in up.list_upcoming_campaign_emails(object(), days_ahead=6, now=now) if r["campaign"] == "geo_digest"]
    assert rows == []


def test_preview_geo_digest_email_from_latest_run(monkeypatch):
    from types import SimpleNamespace

    from app.email_stats import upcoming as up

    brand = SimpleNamespace(id="b1", user_id="u1", official_name="Acme")

    class _Q:
        def filter(self, *a, **k):
            return self

        def first(self):
            return brand

    class _Db:
        def query(self, model):
            return _Q()

    monkeypatch.setattr(
        "app.dashboard.geo_digest_service.latest_run",
        lambda db, b: {"status": "done"},
    )
    monkeypatch.setattr(
        "app.dashboard.geo_digest_email.build_topic_email",
        lambda payload, topic: {"subject": "Base técnica de Acme", "html": "<p>tech</p>", "text": "tech"},
    )
    out = up.preview_upcoming_campaign_email(
        _Db(),
        template="geo_digest",
        brand_id="b1",
        topic="technical",
        user_id="u1",
        to_email="ana@acme.com",
        send_on="2026-10-09",
    )
    assert out["subject"] == "Base técnica de Acme"
    assert out["topic"] == "technical"
    assert out["html"] == "<p>tech</p>"
    assert out["brand_id"] == "b1"
    assert up.preview_upcoming_campaign_email(_Db(), template="geo_digest", user_id="u1") is None


def test_preview_upcoming_campaign_email(monkeypatch):
    from types import SimpleNamespace

    from app.email_stats import upcoming as up

    user = SimpleNamespace(id="u1", email="ana@acme.com", name="Ana Pérez")

    class _Q:
        def filter(self, *a, **k):
            return self

        def first(self):
            return user

    class _Db:
        def query(self, model):
            return _Q()

    monkeypatch.setattr(up, "rival_name_for_user", lambda db, uid: "Clínica Norte")
    d14 = up.preview_upcoming_campaign_email(
        _Db(),
        to_email="ana@acme.com",
        template="trial_winback_expired_d14",
        user_id="u1",
    )
    assert d14["subject"].startswith("Clínica Norte")
    assert "Clínica Norte" in d14["html"]
    assert d14["to_email"] == "ana@acme.com"

    monkeypatch.setattr(up, "rival_name_for_user", lambda db, uid: None)
    fallback = up.preview_upcoming_campaign_email(_Db(), template="trial_winback_expired_d14", user_id="u1")
    assert fallback["subject"].startswith("Tu competencia")

    nudge = up.preview_upcoming_campaign_email(_Db(), template="no_brand_nudge_never_started", user_id="u1")
    assert "URL" in nudge["subject"]
    assert "Hola, Ana" in nudge["html"]
    assert up.preview_upcoming_campaign_email(_Db(), template="geo_digest", user_id="u1") is None


def test_sync_from_resend_updates_last_event(db, monkeypatch):
    es.record_sent("re_sync", to="a@b.com", subject="s", tags=[{"name": "template", "value": "geo_digest"}], db=db)
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")

    class _Resp:
        status_code = 200

        def json(self):
            return {"id": "re_sync", "last_event": "opened"}

    class _Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            assert url.endswith("/emails/re_sync")
            return _Resp()

    monkeypatch.setattr(es.httpx, "Client", _Client)
    out = es.sync_from_resend(db, days=7)
    assert out["checked"] == 1 and out["updated"] == 1
    r = db.query(EmailDelivery).filter_by(provider_id="re_sync").one()
    assert r.last_event == "opened" and r.opened_at and r.delivered_at and r.open_count == 1


def test_webhook_route_requires_secret_and_valid_signature(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.email_stats.routes import webhook_router

    app = FastAPI()
    app.include_router(webhook_router)
    applied = []

    def _apply(db, payload):
        applied.append(payload)
        return object()

    monkeypatch.setattr(es, "apply_webhook_event", _apply)
    from app.database import get_db

    app.dependency_overrides[get_db] = lambda: iter([object()])
    client = TestClient(app)
    monkeypatch.delenv("RESEND_WEBHOOK_SECRET", raising=False)
    assert client.post("/webhooks/resend", content=b"{}").status_code == 503

    secret = "whsec_" + base64.b64encode(b"k" * 32).decode()
    monkeypatch.setenv("RESEND_WEBHOOK_SECRET", secret)
    body = json.dumps({"type": "email.opened", "data": {"email_id": "re_1"}}).encode()
    ts = str(int(time.time()))
    bad = client.post("/webhooks/resend", content=body, headers={"svix-id": "m1", "svix-timestamp": ts, "svix-signature": "v1,nope"})
    assert bad.status_code == 401
    ok = client.post("/webhooks/resend", content=body, headers={"svix-id": "m1", "svix-timestamp": ts, "svix-signature": _sign(secret, "m1", ts, body), "content-type": "application/json"})
    assert ok.status_code == 200 and ok.json()["recorded"] is True and applied[0]["type"] == "email.opened"


def test_email_logo_url_never_localhost(monkeypatch):
    """Gmail no carga imágenes de localhost: el logo tiene que salir de app.crecerank.com (o de EMAIL_LOGO_URL público)."""
    from app.auth import email_resend as er

    monkeypatch.setenv("APP_URL", "http://localhost:5173")
    monkeypatch.delenv("EMAIL_ASSET_BASE_URL", raising=False)
    monkeypatch.delenv("EMAIL_LOGO_URL", raising=False)
    assert er._resolve_email_logo_url() == "https://app.crecerank.com/email/logo.png"
    html = er._crece_email_shell(preheader="x", inner_html="<p>hola</p>", utm_campaign="geo_digest")
    assert "https://app.crecerank.com/email/logo.png" in html
    assert "localhost:5173/email/logo.png" not in html
    assert "https://app.crecerank.com/" in html
    assert "localhost:5173" not in html

    monkeypatch.setenv("EMAIL_LOGO_URL", "http://127.0.0.1:5173/email/logo.png")
    assert er._resolve_email_logo_url() == "https://app.crecerank.com/email/logo.png"

    monkeypatch.setenv("EMAIL_LOGO_URL", "https://cdn.example.com/logo.png")
    assert er._resolve_email_logo_url() == "https://cdn.example.com/logo.png"

    monkeypatch.delenv("EMAIL_LOGO_URL", raising=False)
    monkeypatch.setenv("APP_URL", "https://app.crecerank.com")
    assert er._resolve_email_logo_url() == "https://app.crecerank.com/email/logo.png"
