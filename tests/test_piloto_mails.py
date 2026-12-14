"""Mails del piloto: score blend, elegibilidad Profesional, Mail 1 HTML."""
from __future__ import annotations

from types import SimpleNamespace

from app.dashboard.piloto_mails.audit_score import (
    audit_rating,
    blend_overall,
    build_piloto_audit,
    gsc_impressions_score,
    visibility_score,
)
from app.dashboard.piloto_mails.eligibility import brand_connections, owner_is_profesional
from app.dashboard.piloto_mails.mail1 import build_mail1_inner_html, build_mail1_subject, human_brand_name
from app.plans import PLAN_AGENCIA, PLAN_INICIAL, PLAN_PROFESIONAL


def test_gsc_impressions_score_log_scale():
    assert gsc_impressions_score(0) == 0
    assert gsc_impressions_score(None) == 0
    assert 35 <= gsc_impressions_score(100) <= 45
    assert 55 <= gsc_impressions_score(1000) <= 65
    assert 75 <= gsc_impressions_score(10_000) <= 85
    assert gsc_impressions_score(100_000) >= 95


def test_blend_overall_weights():
    # onpage 100, vis 0, gsc 0 → 70
    assert blend_overall(onpage=100, visibility=0, gsc=0) == 70
    assert blend_overall(onpage=100, visibility=100, gsc=100) == 100
    mid = blend_overall(onpage=80, visibility=50, gsc=40)
    assert 65 <= mid <= 72


def test_build_piloto_audit_includes_visibility_and_findings():
    checks = [
        {
            "id": "llms_txt",
            "title": "Publicar llms.txt",
            "status": "fail",
            "detail": "Falta el archivo.",
        },
        {
            "id": "ga4",
            "title": "GA4",
            "status": "pass",
        },
    ]
    audit = build_piloto_audit(
        checks=checks,
        visibility_pct=42.5,
        gsc_impressions=2500,
    )
    assert audit["visibility_pct"] == 42.5
    assert audit["gsc_impressions"] == 2500
    assert audit["visibility_score"] == 42 or audit["visibility_score"] == 43
    assert audit["overall"] == blend_overall(
        onpage=audit["onpage_overall"],
        visibility=audit["visibility_score"],
        gsc=audit["gsc_score"],
    )
    assert any(f["id"] == "llms_txt" for f in audit["findings"])
    llms = next(f for f in audit["findings"] if f["id"] == "llms_txt")
    assert "crecerank.com/pagina-de-instrucciones-para-ia" in llms["result"]
    assert audit["rating"]
    assert audit["rating"] in ("Excelente", "Bien", "Regular", "Mejorable", "Malo")
    assert "on-page" not in (audit.get("summary") or "").lower()
    assert "GEO on-page" not in (audit.get("summary") or "")


def test_audit_rating_malo_only_under_20():
    assert audit_rating(19) == "Malo"
    assert audit_rating(20) == "Mejorable"
    assert audit_rating(45) == "Regular"
    assert audit_rating(65) == "Bien"
    assert audit_rating(85) == "Excelente"
    assert "Poor" not in audit_rating(45)
    assert "Critical" not in audit_rating(10)


def test_human_brand_name_never_raw_url():
    assert human_brand_name("https://www.crm-demo.com/blog") == "CRMDemo"
    assert human_brand_name("crm-demo.com") == "CRMDemo"
    assert human_brand_name("CRMDemo") == "CRMDemo"
    assert human_brand_name("") == "tu marca"


def test_owner_is_profesional_exact():
    assert owner_is_profesional(SimpleNamespace(plan=PLAN_PROFESIONAL))
    assert not owner_is_profesional(SimpleNamespace(plan=PLAN_AGENCIA))
    assert not owner_is_profesional(SimpleNamespace(plan=PLAN_INICIAL))
    assert not owner_is_profesional(None)


def test_brand_connections_all_ready():
    brand = SimpleNamespace(
        url="https://ejemplo.com",
        ga4_property_id="123",
        ga4_refresh_token_enc=None,
        gsc_site_url="https://ejemplo.com/",
    )
    c = brand_connections(brand)
    assert c["all_ready"] is True
    brand2 = SimpleNamespace(
        url="https://ejemplo.com",
        ga4_property_id=None,
        ga4_refresh_token_enc=None,
        gsc_site_url=None,
    )
    assert brand_connections(brand2)["all_ready"] is False
    assert "ga4" in [k for k, v in [("ga4", brand_connections(brand2)["ga4"])] if not v]


def test_mail1_html_mentions_connections_audit_and_upcoming():
    audit = build_piloto_audit(
        checks=[
            {"id": "x", "title": "Hallazgo X", "status": "fail", "detail": "Arreglar X"},
            {
                "id": "llms_txt",
                "title": "Publicar llms.txt",
                "status": "fail",
                "detail": "Falta la guía corta.",
            },
        ],
        visibility_pct=30,
        gsc_impressions=500,
    )
    html = build_mail1_inner_html(
        brand_name="Acme",
        connections={
            "web": True,
            "web_url": "https://acme.test",
            "ga4": True,
            "gsc": True,
            "gsc_site_url": "https://acme.test/",
        },
        audit=audit,
    )
    assert "Acme" in html
    assert "https://acme.test" not in html
    assert "Google Analytics" in html
    assert "Search Console" in html
    assert "visibilidad en ia" in html.lower()
    assert "<strong>Sitio:</strong>" in html
    assert "<strong>Visibilidad en IA:</strong>" in html
    assert "<strong>Impresiones de Google IA:</strong>" in html
    assert "El puntaje final combina esas tres lecturas." in html
    assert "De dónde sale:" in html
    assert "da más peso al sitio" not in html
    assert "Todavía no hay hallazgos abiertos fuertes" not in html
    assert "incluye respuestas con IA):" not in html  # quitamos el bloque de % / impresiones crudas
    assert "Poor" not in html
    assert "GEO on-page" not in html
    assert "Content gaps" not in html
    assert "Próximos mails del piloto" in html
    assert "Credibilidad" in html
    assert "Hallazgo X" in html
    assert "guía corta para las ia" in html.lower()
    assert "crecerank.com/pagina-de-instrucciones-para-ia" in html
    assert "cómo armar la página de instrucciones para IA" in html
    assert "Geist" in html
    assert "Times" not in html
    # Stack mail-safe: comillas simples dentro de style="..."
    assert "font-family:Geist, Inter, -apple-system" in html
    assert 'BlinkMacSystemFont, \'Segoe UI\'' in html or "BlinkMacSystemFont, 'Segoe UI'" in html
    assert "aceptar o rechazar" in html.lower() or "acepta o rechaza" in html.lower()
    subj = build_mail1_subject("https://acme.test")
    assert "Acme" in subj
    assert "https://" not in subj
    assert "piloto" in subj.lower()


def test_visibility_score_clamps():
    assert visibility_score(None) == 0
    assert visibility_score(-5) == 0
    assert visibility_score(150) == 100
    assert visibility_score(55.4) == 55


def test_piloto_mail_engagement_helpers():
    from app.dashboard.piloto_mails.service import (
        _delivery_engagement,
        _mail_label,
        _pct,
        _subject_matches_brand,
    )

    assert _mail_label("mail1_ready") == "Mail 1 · Piloto listo"
    assert _mail_label("auditoria") == "Auditoría · prioridad"
    assert _mail_label("credibilidad") == "Credibilidad"
    assert _mail_label("mencion") == "Mención publicada"
    assert _pct(2, 4) == 50.0
    assert _pct(1, 0) is None
    empty = _delivery_engagement(None)
    assert empty["open_count"] == 0
    assert empty["click_count"] == 0
    assert empty["events"] == []
    assert _subject_matches_brand("Tu piloto automático: primera prioridad para CRMDemo", "CRMDemo")
    assert _subject_matches_brand(
        "Tu piloto automático: primera prioridad para Mediterranean Routes",
        "Mediterranean Routes",
    )
    assert not _subject_matches_brand("primera prioridad para CRMDemo", "Mediterranean Routes")


def test_pick_brand_for_email_unifies_owner():
    from datetime import datetime, timezone

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import tests.mcp_sqlite  # noqa: F401
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    import app.dashboard.models  # noqa: F401
    import app.setup.models  # noqa: F401
    from app.auth.models import User
    from app.dashboard.models import EmailDelivery
    from app.dashboard.piloto_mails.models import PilotoActionBatch, PilotoMailSend
    from app.dashboard.piloto_mails.service import _pick_brand_for_email, metrics_for_piloto_mails
    from app.database import Base
    from app.setup.models import Brand

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            Brand.__table__,
            EmailDelivery.__table__,
            PilotoMailSend.__table__,
            PilotoActionBatch.__table__,
        ],
    )
    db = sessionmaker(bind=engine, future=True)()
    user = User(id="u1", email="gonzalo@ejemplo.com", name="G", plan="profesional")
    db.add(user)
    brand = Brand(
        id="b-crm-demo",
        user_id=user.id,
        url="https://crm-demo.com",
        official_name="CRMDemo",
        country_iso="UY",
    )
    db.add(brand)
    db.commit()

    bid, name = _pick_brand_for_email(
        db,
        to_email="gonzalo@ejemplo.com",
        brand_id="",
        subject="Tu piloto automático: primera prioridad para CRMDemo",
    )
    assert bid == "b-crm-demo"
    assert name == "CRMDemo"

    now = datetime.now(timezone.utc)
    db.add(
        EmailDelivery(
            id="d1",
            provider_id="re_mail1",
            template="piloto_onboarding_ready",
            brand_id="b-crm-demo",
            to_email="gonzalo@ejemplo.com",
            subject="Tu piloto automático ya puede arrancar - CRMDemo",
            last_event="opened",
            sent_at=now,
            open_count=1,
        )
    )
    db.add(
        EmailDelivery(
            id="d2",
            provider_id="re_audit",
            template="piloto_audit_mail",
            brand_id=None,
            to_email="gonzalo@ejemplo.com",
            subject="Tu piloto automático: primera prioridad para CRMDemo",
            last_event="opened",
            sent_at=now,
            open_count=1,
        )
    )
    db.commit()
    metrics = metrics_for_piloto_mails(db, days=30)
    # 1 cliente = 1 email (Mail 1 + auditoría juntos).
    assert len(metrics["by_client"]) == 1
    client = metrics["by_client"][0]
    assert client["to_email"] == "gonzalo@ejemplo.com"
    assert client["brand_name"] == "CRMDemo"
    assert set(client["mail_keys"]) == {"mail1_ready", "auditoria"}
    assert client["sent"] == 2
    assert "Mail 1" in client["mail_label"]
    assert "Auditoría" in client["mail_label"]
    # No fila duplicada solo con el email como nombre.
    assert not any(row["brand_name"] == "gonzalo@ejemplo.com" for row in metrics["by_client"])
    assert "approvals" in metrics
    assert metrics["approvals"]["totals"]["batches"] == 0
    assert client["approval_status"] == "none"
    db.close()
