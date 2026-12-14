"""Batches de aprobación: piloto vs yo."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401
import app.auth.models  # noqa: F401
import app.billing.models  # noqa: F401
import app.dashboard.models  # noqa: F401
import app.setup.models  # noqa: F401
from app.auth.models import User
from app.database import Base
from app.dashboard.piloto_mails import action_batches as batches
from app.dashboard.piloto_mails.models import PilotoActionBatch
from app.setup.models import Brand


def _session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, Brand.__table__, PilotoActionBatch.__table__],
    )
    return sessionmaker(bind=engine, future=True)()


def _brand(db):
    user = User(id="user-1", email="owner@ejemplo.com", name="Owner", plan="profesional")
    db.add(user)
    brand = Brand(id="brand-1", user_id=user.id, url="https://ejemplo.com", country_iso="UY")
    db.add(brand)
    db.commit()
    return brand


def test_normalize_and_parse_choices():
    items = batches.normalize_batch_items(
        [
            {"id": "a", "title": "Uno", "result": "detalle"},
            {"title": "Sin id", "severity": "high"},
            {"title": ""},
        ]
    )
    assert len(items) == 2
    assert items[0]["id"] == "a"
    assert items[1]["id"] == "item_2"
    choices = batches.parse_choices({"a": "self", "item_2": "nope"}, items)
    assert choices["a"] == "self"
    assert choices["item_2"] == "piloto"


def test_owner_only_forced_to_self():
    items = batches.normalize_batch_items(
        [
            {
                "id": "site_speed",
                "title": "Hacer que el sitio cargue mucho más rápido",
                "result": "Activar caché",
                "priority": "critical",
                "owner_only": True,
            },
            {
                "id": "audit_draft_about",
                "title": "Quitar el texto borrador del About",
                "result": "Borrar visión propuesta",
                "priority": "critical",
            },
            {"id": "llms", "title": "Guía para IA", "result": "Publicar guía", "priority": "high"},
        ]
    )
    assert [row["id"] for row in items] == ["audit_draft_about", "llms", "site_speed"]
    assert items[-1]["owner_only"] is True
    assert items[0]["owner_only"] is False
    assert "piloto automático no puede" in items[-1]["result"].lower()
    assert "piloto automático no puede" not in items[0]["result"].lower()
    # Solo el flag explícito fuerza self; About sin check sigue siendo piloto.
    choices = batches.parse_choices(
        {"site_speed": "piloto", "audit_draft_about": "piloto", "llms": "piloto"},
        items,
    )
    assert choices["site_speed"] == "self"
    assert choices["audit_draft_about"] == "piloto"
    assert choices["llms"] == "piloto"


def test_create_confirm_and_summarize():
    db = _session()
    brand = _brand(db)
    batch, token = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[
            {"id": "llms", "title": "Guía para IA", "result": "Publicar guía", "severity": "high"},
            {"id": "about", "title": "Ampliar About", "result": "Sumar equipo", "severity": "medium"},
        ],
        mail_kind="auditoria",
        to_email="cliente@example.com",
        audit={"overall": 58},
    )
    assert batch.status == "pending"
    assert batches.find_batch_by_token(db, batch_id=batch.id, token="wrong") is None
    found = batches.find_batch_by_token(db, batch_id=batch.id, token=token)
    assert found is not None
    url = batches.approval_url(batch, token)
    assert "/public/piloto/aprobar?" in url
    assert batch.id in url

    batches.confirm_batch_choices(db, batch, {"llms": "piloto", "about": "self"})
    db.refresh(batch)
    assert batch.status == "confirmed"
    summary = batches.summarize_choices(batch)
    assert summary["piloto"] == ["Guía para IA"]
    assert summary["self"] == ["Ampliar About"]
    db.close()


def test_expired_token_marks_batch():
    db = _session()
    brand = _brand(db)
    batch, token = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "x", "title": "X", "result": "y"}],
        days=1,
    )
    batch.token_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    assert batches.find_batch_by_token(db, batch_id=batch.id, token=token) is None
    db.refresh(batch)
    assert batch.status == "expired"
    db.close()


def test_build_applied_mail_lists_review_links():
    from app.dashboard.admin_camino_geo import build_piloto_applied_mail

    subject, inner = build_piloto_applied_mail(
        brand_name="CRMDemo",
        items=[
            {
                "title": "Dejar una guía corta para las IA",
                "result": "Ya está en el sitio: explica qué es CRMDemo.",
                "links": ["https://crm-demo.com/llms.txt"],
            },
            {
                "title": "Ampliar Sobre nosotros",
                "result": "Sumamos qué es CRMDemo y la bio del equipo.",
                "links": ["https://crm-demo.com/nosotros/"],
            },
        ],
    )
    assert "CRMDemo" in subject
    assert "ya quedaron publicadas" in inner.lower()
    assert "página de inicio" in inner
    assert "https://crm-demo.com/nosotros/" in inner
    assert "elige" not in inner.lower()
    assert "archivo llms" not in inner.lower()


def test_build_audit_mail_points_to_crecerank_choice():
    from app.dashboard.admin_camino_geo import build_piloto_audit_mail

    subject, inner = build_piloto_audit_mail(
        brand_name="CRMDemo",
        items=[
            {"title": "Guía", "result": "Publicar guía", "severity": "high"},
            {
                "id": "site_speed",
                "title": "Hacer que el sitio cargue mucho más rápido",
                "result": "Activar caché",
                "severity": "critical",
                "owner_only": True,
            },
        ],
        audit={"overall": 58, "summary": "Resumen corto"},
    )
    assert "prioridad" in subject.lower() or "piloto" in subject.lower()
    assert "CreceRank" in inner
    assert "elige" in inner.lower() or "elegir" in inner.lower()
    assert "aprueba estas acciones y el piloto automático las aplica" not in inner.lower()
    assert "lo haces tú" in inner.lower()
    assert "las hace el piloto automático" in inner.lower()
    assert inner.lower().find("guía") < inner.lower().find("lo haces tú")
    assert "piloto no puede" in inner.lower() or "no puede aplicarlas" in inner.lower()

    _, plain = build_piloto_audit_mail(
        brand_name="CRMDemo",
        items=[{"title": "Guía", "result": "Publicar guía", "severity": "high"}],
        audit={"overall": 58},
    )
    assert "lo haces tú" not in plain.lower()
    assert "no puede aplicarlas" not in plain.lower()

    _, inferred = build_piloto_audit_mail(
        brand_name="Mediterranean Routes",
        items=[
            {
                "title": "Hacer que el sitio cargue mucho más rápido",
                "result": (
                    "Activar caché.\n\nImportante: esto lo tienes que hacer tú (o tu equipo) en el sitio. "
                    "El piloto automático no puede aplicarlo."
                ),
                "priority": "critical",
            }
        ],
        audit={"overall": 60},
    )
    assert "lo haces tú" in inferred.lower()
    assert "piloto automático no puede aplicarlo" in inferred.lower()
    assert inferred.lower().count("piloto automático no puede aplicarlo") == 1


def test_published_mention_shows_once_for_every_user_of_the_brand():
    db = _session()
    db.add(User(id="gonzalo", email="gonzalo@ejemplo.com", name="Gonzalo", plan="profesional"))
    brand = Brand(id="dia", user_id="gonzalo", url="https://www.crm-demo.com", country_iso="UY")
    db.add(brand)
    db.commit()

    first = batches.ensure_published_mention(db, brand)
    again = batches.ensure_published_mention(db, brand)
    assert first is not None
    assert again.id == first.id
    shown = batches.list_achieved_for_brand(db, brand.id)
    assert len(shown) == 1
    item = shown[0].items[0]
    assert "plandemarketing.co" in item["links"][0]
    assert "off-site" not in item["result"].lower()
    assert shown[0].status == "achieved"
    other = Brand(id="otra", user_id="gonzalo", url="https://ejemplo.com", country_iso="UY")
    db.add(other)
    db.commit()
    assert batches.ensure_published_mention(db, other) is None
    db.close()


def test_mention_mail_and_achieved_batch_do_not_ask_for_approval():
    from app.dashboard.admin_camino_geo import build_piloto_mention_mail, send_piloto_credibility_test_mail
    from app.dashboard.piloto_mails.offsite_mentions import mention_for_url

    med = mention_for_url("https://www.mediterraneanroutes.com/es/")
    up = mention_for_url("https://upcarsrenting.es/")
    dia = mention_for_url("https://crm-demo.com")
    assert med and "comprarlo.es/donde-reservar-tour-en-moto" in med["article_url"]
    assert up and "renting-de-coche" in up["article_url"]
    assert dia and "plandemarketing.co" in dia["article_url"]
    assert mention_for_url("https://ejemplo.com") is None

    subject, inner = build_piloto_mention_mail(brand_name="Upcars", mention=up)
    assert "Upcars" in subject
    assert "enlaza a tu sitio" in subject
    assert "soy el piloto automático" in inner.lower()
    assert up["article_url"] in inner
    assert "no tienes que hacer nada" in inner.lower()
    assert 'background:#e8fff6' in inner
    assert "font-weight:700" in inner.split("e8fff6", 1)[1].split("</div>", 1)[0]
    assert "backlink" not in inner.lower()
    assert "off-site" not in inner.lower()
    assert "elegir" not in inner.lower()

    db = _session()
    brand = _brand(db)
    brand.url = "https://upcarsrenting.es"
    db.commit()
    pending, _token = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "about", "title": "Sobre nosotros", "result": "Publicar la página"}],
        mail_kind="auditoria",
        to_email="owner@ejemplo.com",
    )
    preview = send_piloto_credibility_test_mail(
        to_email="owner@ejemplo.com",
        brand_name="Upcars",
        items=[],
        dry_run=True,
        mail_kind="mencion",
        audience="client",
        brand_id=brand.id,
        db=db,
    )
    assert preview["dry_run"] is True
    assert "renting-de-coche" in preview["html"]
    assert "tab=piloto" in preview["approve_url"]
    assert batches.list_achieved_for_brand(db, brand.id) == []

    shown = batches.upsert_achieved_mention(
        db,
        brand_id=brand.id,
        items=[{"id": "mencion", "title": up["article_title"], "result": up["client_result"], "links": [up["article_url"]]}],
        to_email="owner@ejemplo.com",
    )
    again = batches.upsert_achieved_mention(
        db,
        brand_id=brand.id,
        items=[{"id": "mencion", "title": up["article_title"], "result": up["client_result"], "links": [up["article_url"]]}],
        to_email="owner@ejemplo.com",
    )
    assert again.id == shown.id
    assert len(batches.list_achieved_for_brand(db, brand.id)) == 1
    db.refresh(pending)
    assert pending.status == "pending"
    db.close()


def test_in_app_approval_url_points_to_accionables_tab():
    url = batches.in_app_approval_url(batch_id="abc-123")
    assert "/accionables-geo?" in url
    assert "tab=piloto" in url
    assert "batch=abc-123" in url


def test_list_batches_for_brand_pending_and_confirmed():
    db = _session()
    brand = _brand(db)
    pending, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "a", "title": "A", "result": "x"}],
        replace_pending=False,
    )
    done, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "b", "title": "B", "result": "y"}],
        replace_pending=False,
    )
    batches.confirm_batch_choices(db, done, {"b": "self"})
    rows = batches.list_batches_for_brand(db, brand.id, include_confirmed=True)
    ids = {r.id for r in rows}
    assert pending.id in ids
    assert done.id in ids
    only_pending = batches.list_batches_for_brand(db, brand.id, include_confirmed=False)
    assert [r.id for r in only_pending] == [pending.id]
    payload = batches.batch_to_dict(done)
    assert payload["status"] == "confirmed"
    assert payload["summary"]["self"] == ["B"]
    db.close()


def test_approvals_snapshot_in_metrics():
    from app.dashboard.piloto_mails.service import _approvals_snapshot

    db = _session()
    brand = _brand(db)
    batch, _token = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[
            {"id": "llms", "title": "Guía para IA", "result": "Publicar guía", "priority": "high"},
            {"id": "about", "title": "Ampliar About", "result": "Sumar equipo", "priority": "medium"},
        ],
        mail_kind="auditoria",
        to_email="owner@ejemplo.com",
    )
    snap_pending = _approvals_snapshot(db, days=90)
    assert snap_pending["totals"]["pending"] == 1
    assert snap_pending["totals"]["confirmed"] == 0
    assert snap_pending["by_brand"][0]["status"] == "pending"
    assert snap_pending["by_client"][0]["proposed_count"] == 2
    assert "Guía para IA" in snap_pending["by_client"][0]["proposed_actions"]

    batches.confirm_batch_choices(db, batch, {"llms": "piloto", "about": "self"})
    snap = _approvals_snapshot(db, days=90)
    assert snap["totals"]["confirmed"] == 1
    assert snap["totals"]["with_piloto"] == 1
    assert snap["totals"]["brands_with_piloto"] == 1
    assert snap["totals"]["piloto_actions"] == 1
    assert snap["totals"]["self_actions"] == 1
    row = snap["by_client"][0]
    assert row["piloto_actions"] == ["Guía para IA"]
    assert row["self_actions"] == ["Ampliar About"]
    db.close()


def test_create_batch_only_keeps_latest_pending_and_admin_queue():
    db = _session()
    brand = _brand(db)
    first, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "a", "title": "Uno", "result": "x"}],
        mail_kind="auditoria",
        to_email="owner@ejemplo.com",
        audience=batches.AUDIENCE_CLIENT,
    )
    second, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[
            {"id": "b", "title": "Dos", "result": "y"},
            {"id": "c", "title": "Tres", "result": "z", "owner_only": True},
        ],
        mail_kind="auditoria",
        to_email="owner@ejemplo.com",
        audience=batches.AUDIENCE_CLIENT,
    )
    db.refresh(first)
    assert first.status == "expired"
    assert second.status == "pending"

    batches.confirm_batch_choices(db, second, {"b": "piloto", "c": "piloto"})
    db.refresh(second)
    assert second.admin_actions["b"] == "todo"
    assert "c" not in (second.admin_actions or {})  # owner_only → self

    batches.set_admin_item_action(db, second, item_id="b", action="done")
    db.refresh(second)
    assert second.admin_actions["b"] == "done"
    summary = batches.summarize_choices(second)
    assert summary["admin_done"] == ["Dos"]
    assert summary["self"] == ["Tres"]

    listed = batches.list_batches_for_brand(db, brand.id)
    assert all((b.audience in (None, "", "client")) for b in listed)
    db.close()


def test_dismiss_pending_batch():
    db = _session()
    brand = _brand(db)
    batch, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "x", "title": "X", "result": "y"}],
        audience=batches.AUDIENCE_CLIENT,
    )
    batches.dismiss_pending_batch(db, batch)
    db.refresh(batch)
    assert batch.status == "expired"
    db.close()


def test_collapse_duplicate_pending_keeps_most_complete():
    db = _session()
    brand = _brand(db)
    thin, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "a", "title": "Uno", "result": "x"}],
        mail_kind="auditoria",
        to_email="cliente@ejemplo.com",
        replace_pending=False,
    )
    full, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[
            {"id": "a", "title": "Uno", "result": "x"},
            {"id": "b", "title": "Dos", "result": "y"},
            {"id": "c", "title": "Tres", "result": "z"},
            {"id": "d", "title": "Cuatro", "result": "w"},
        ],
        mail_kind="auditoria",
        to_email="cliente@ejemplo.com",
        replace_pending=False,
    )
    newer_thin, _ = batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "z", "title": "Solo uno", "result": "x"}],
        mail_kind="auditoria",
        to_email="cliente@ejemplo.com",
        replace_pending=False,
    )
    listed = batches.list_batches_for_brand(db, brand.id, include_confirmed=False)
    pending = [b for b in listed if b.status == "pending"]
    assert len(pending) == 1
    assert pending[0].id == full.id
    db.refresh(thin)
    db.refresh(newer_thin)
    assert thin.status == "expired"
    assert newer_thin.status == "expired"
    db.close()


def test_approvals_dedupe_and_skip_internal():
    from app.dashboard.piloto_mails.service import _approvals_snapshot, _is_internal_piloto_email

    assert _is_internal_piloto_email("admin@example.com")
    assert _is_internal_piloto_email("ops@crecerank.com")
    assert not _is_internal_piloto_email("tester@example.com")

    db = _session()
    brand = _brand(db)
    # Tres envíos al mismo cliente: quedarse con el más completo.
    batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "a", "title": "Uno", "result": "x"}],
        mail_kind="auditoria",
        to_email="tester@example.com",
        replace_pending=False,
    )
    batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[
            {"id": "a", "title": "Uno", "result": "x"},
            {"id": "b", "title": "Dos", "result": "y"},
            {"id": "c", "title": "Tres", "result": "z"},
            {"id": "d", "title": "Cuatro", "result": "w"},
        ],
        mail_kind="auditoria",
        to_email="tester@example.com",
        replace_pending=False,
    )
    batches.create_action_batch(
        db,
        brand_id=brand.id,
        items=[{"id": "z", "title": "Solo prueba", "result": "x"}],
        mail_kind="auditoria",
        to_email="admin@example.com",
        replace_pending=False,
    )
    snap = _approvals_snapshot(db, days=90)
    assert len(snap["by_client"]) == 1
    assert len(snap["rows"]) == 1
    row = snap["by_client"][0]
    assert row["to_email"] == "tester@example.com"
    assert row["proposed_count"] == 4
    db.close()
