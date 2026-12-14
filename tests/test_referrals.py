"""Referidos: visita única, alta, descuento de checkout y comisión."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401
import app.auth.models  # noqa: F401
import app.billing.models  # noqa: F401
import app.dashboard.models  # noqa: F401
import app.setup.models  # noqa: F401
import app.referrals.models  # noqa: F401
from app.auth.models import User
from app.database import Base
from app.referrals.models import ReferralCommission, ReferralEvent, ReferralPartner
from app.setup.models import Brand
from app.referrals.service import (
    attribute_new_user,
    checkout_discount_code,
    checkout_discount_id,
    record_apple_sale,
    record_click,
    record_polar_commission,
    save_partner,
)


def _session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            Brand.__table__,
            ReferralPartner.__table__,
            ReferralEvent.__table__,
            ReferralCommission.__table__,
        ],
    )
    return sessionmaker(bind=engine, future=True)()


def _user(db, user_id, email):
    user = User(id=user_id, email=email, name=email, plan="prueba")
    db.add(user)
    db.commit()
    return user


def _partner(db, user, slug="agencia-x", **kwargs):
    fields = {
        "slug": slug,
        "active": True,
        "discount_type": "none",
        "commission_percent": 20,
        "commission_scope": "first_payment",
    }
    fields.update(kwargs)
    return save_partner(db, user_id=user.id, fields=fields)


def test_click_counts_once_per_visitor():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    _partner(db, owner)
    assert record_click(db, "agencia-x", "visitor-1234") is True
    assert record_click(db, "agencia-x", "visitor-1234") is False
    assert db.query(ReferralEvent).filter(ReferralEvent.kind == "click").count() == 1
    db.close()


def test_cortesia_partner_grants_inicial_without_trial():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    _partner(db, owner, slug="pacs", signup_plan="cortesia")
    buyer = _user(db, "buyer", "buyer@acme.com")
    assert attribute_new_user(db, buyer, "pacs") is True
    db.refresh(buyer)
    assert buyer.plan == "cortesia"
    assert buyer.trial_ends_at is None
    assert buyer.referred_by_partner_id
    db.close()


def test_paused_partner_does_not_count_clicks_or_signups():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    _partner(db, owner, active=False)
    buyer = _user(db, "buyer", "buyer@acme.com")
    assert record_click(db, "agencia-x", "visitor-1234") is False
    assert attribute_new_user(db, buyer, "agencia-x") is False
    assert buyer.referred_by_partner_id is None
    db.close()


def test_new_signup_is_attributed_once_and_not_to_self():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = _partner(db, owner)
    assert attribute_new_user(db, owner, "agencia-x") is False
    buyer = _user(db, "buyer", "buyer@acme.com")
    assert attribute_new_user(db, buyer, "agencia-x") is True
    db.commit()
    assert buyer.referred_by_partner_id == partner.id
    assert attribute_new_user(db, buyer, "agencia-x") is False
    assert db.query(ReferralEvent).filter(ReferralEvent.kind == "signup").count() == 1
    db.close()


def test_checkout_discount_only_when_partner_is_active():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = _partner(db, owner)
    partner.polar_discount_id = "8c2d1c4a-1b2e-4f0a-9c3d-6e7f8a9b0c1d"
    db.commit()
    buyer = _user(db, "buyer", "buyer@acme.com")
    buyer.referred_by_partner_id = partner.id
    db.commit()
    assert checkout_discount_id(db, buyer) == "8c2d1c4a-1b2e-4f0a-9c3d-6e7f8a9b0c1d"
    partner.active = False
    db.commit()
    assert checkout_discount_id(db, buyer) is None
    db.close()


def test_checkout_session_receives_discount_id(monkeypatch):
    captured = {}

    class _Checkouts:
        @staticmethod
        def create(request):
            captured["discount_id"] = getattr(request, "discount_id", None)
            return SimpleNamespace(url="https://buy.polar.sh/x", id="chk_1")

    monkeypatch.setattr(
        "app.billing.polar_checkout._polar_client",
        lambda: SimpleNamespace(checkouts=_Checkouts()),
    )
    monkeypatch.setattr("app.billing.polar_checkout.product_id_for_plan", lambda *_a, **_k: "prod_1")
    from app.billing.polar_checkout import create_embed_checkout_url

    user = User(id="buyer", email="buyer@acme.com", name="Buyer")
    url, checkout_id = create_embed_checkout_url(
        plan="inicial",
        embed_origin="https://app.crecerank.com",
        user=user,
        discount_id="disc_1",
    )
    assert url == "https://buy.polar.sh/x"
    assert checkout_id == "chk_1"
    assert captured["discount_id"] == "disc_1"


def test_checkout_session_applies_coupon_code(monkeypatch):
    captured = {}

    class _Checkouts:
        @staticmethod
        def create(request):
            captured["discount_id"] = getattr(request, "discount_id", None)
            return SimpleNamespace(url="https://buy.polar.sh/x", id="chk_1", client_secret="sec_1")

        @staticmethod
        def client_update(*, client_secret, checkout_update_public):
            captured["client_secret"] = client_secret
            captured["discount_code"] = checkout_update_public.discount_code
            return SimpleNamespace(url="https://buy.polar.sh/x", id="chk_1")

    monkeypatch.setattr(
        "app.billing.polar_checkout._polar_client",
        lambda: SimpleNamespace(checkouts=_Checkouts()),
    )
    monkeypatch.setattr("app.billing.polar_checkout.product_id_for_plan", lambda *_a, **_k: "prod_1")
    from app.billing.polar_checkout import create_embed_checkout_url

    user = User(id="buyer", email="buyer@acme.com", name="Buyer")
    url, checkout_id = create_embed_checkout_url(
        plan="inicial",
        embed_origin="https://app.crecerank.com",
        user=user,
        discount_code="pacs20",
    )
    assert url == "https://buy.polar.sh/x"
    assert checkout_id == "chk_1"
    assert not isinstance(captured["discount_id"], str)
    assert captured["discount_code"] == "pacs20"
    assert captured["client_secret"] == "sec_1"


def test_first_payment_commission_uses_charged_amount_and_ignores_renewal():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = _partner(db, owner, commission_percent=20, commission_scope="first_payment")
    buyer = _user(db, "buyer", "buyer@acme.com")
    buyer.referred_by_partner_id = partner.id
    db.commit()
    first = SimpleNamespace(id="ord_1", total_amount=7900, currency="usd")
    second = SimpleNamespace(id="ord_2", total_amount=7900, currency="usd")
    assert record_polar_commission(db, buyer, first, plan_code="inicial") is True
    assert record_polar_commission(db, buyer, second, plan_code="inicial") is False
    row = db.query(ReferralCommission).one()
    assert row.amount_cents == 7900
    assert row.commission_cents == 1580
    assert row.status == "pending"
    db.close()


def test_every_renewal_records_each_order():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = _partner(db, owner, commission_percent=10, commission_scope="every_renewal")
    buyer = _user(db, "buyer", "buyer@acme.com")
    buyer.referred_by_partner_id = partner.id
    db.commit()
    assert record_polar_commission(db, buyer, SimpleNamespace(id="ord_1", total_amount=5000, currency="eur"), plan_code="inicial")
    assert record_polar_commission(db, buyer, SimpleNamespace(id="ord_2", total_amount=4000, currency="eur"), plan_code="inicial")
    rows = db.query(ReferralCommission).order_by(ReferralCommission.polar_order_id).all()
    assert [row.commission_cents for row in rows] == [500, 400]
    assert rows[0].currency == "EUR"
    db.close()


def test_paused_partner_still_earns_commission_on_existing_attribution():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = _partner(db, owner, active=False, commission_percent=25)
    buyer = _user(db, "buyer", "buyer@acme.com")
    buyer.referred_by_partner_id = partner.id
    db.commit()
    assert record_polar_commission(db, buyer, SimpleNamespace(id="ord_9", total_amount=1000, currency="usd"), plan_code="inicial")
    assert db.query(ReferralCommission).one().commission_cents == 250
    db.close()


def test_apple_sale_counts_once_without_commission():
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = _partner(db, owner)
    buyer = _user(db, "buyer", "buyer@acme.com")
    buyer.referred_by_partner_id = partner.id
    db.commit()
    assert record_apple_sale(db, buyer) is True
    assert record_apple_sale(db, buyer) is False
    assert db.query(ReferralEvent).filter(ReferralEvent.source == "apple").count() == 1
    assert db.query(ReferralCommission).count() == 0
    db.close()


def test_save_partner_creates_polar_coupon_and_replaces_it_when_discount_changes(monkeypatch):
    created = []
    deleted = []

    def _create(**kwargs):
        created.append(kwargs)
        return {"id": f"disc_{len(created)}", "code": kwargs["code"]}

    monkeypatch.setattr("app.billing.polar_discounts.create_discount", _create)
    monkeypatch.setattr("app.billing.polar_discounts.delete_discount", lambda discount_id: deleted.append(discount_id))
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = save_partner(
        db,
        user_id=owner.id,
        fields={
            "slug": "agencia-x",
            "active": True,
            "discount_type": "percentage",
            "discount_percent": 10,
            "discount_duration": "once",
            "commission_percent": 15,
            "commission_scope": "first_payment",
        },
    )
    assert partner.polar_discount_id == "disc_1"
    assert created[0]["percent"] == 10
    assert created[0]["duration"] == "once"
    updated = save_partner(
        db,
        user_id=owner.id,
        fields={
            "slug": "agencia-x",
            "active": True,
            "discount_type": "percentage",
            "discount_percent": 25,
            "discount_duration": "forever",
            "commission_percent": 15,
            "commission_scope": "first_payment",
        },
        partner=partner,
    )
    assert updated.polar_discount_id == "disc_2"
    assert deleted == ["disc_1"]
    db.close()


def test_polar_failure_still_saves_the_referrer(monkeypatch):
    def _boom(**_kwargs):
        raise RuntimeError("Polar: invalid_token")

    monkeypatch.setattr("app.billing.polar_discounts.create_discount", _boom)
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = save_partner(
        db,
        user_id=owner.id,
        fields={
            "slug": "agencia-x",
            "discount_type": "percentage",
            "discount_percent": 10,
            "discount_duration": "once",
            "commission_percent": 0,
            "commission_scope": "first_payment",
        },
    )
    assert partner.polar_discount_id is None
    assert "pacs20" in (partner.polar_warning or "")
    assert db.query(ReferralPartner).count() == 1
    db.close()


def test_coupon_code_is_applied_on_checkout(monkeypatch):
    def _boom(**_kwargs):
        raise AssertionError("no hay que llamar a Polar para crear el cupón")

    monkeypatch.setattr("app.billing.polar_discounts.create_discount", _boom)
    db = _session()
    owner = _user(db, "owner", "owner@acme.com")
    partner = save_partner(
        db,
        user_id=owner.id,
        fields={
            "slug": "agencia-x",
            "discount_type": "percentage",
            "discount_percent": 20,
            "discount_duration": "once",
            "commission_percent": 20,
            "commission_scope": "first_payment",
            "polar_discount_id": "pacs20",
        },
    )
    assert partner.polar_discount_id is None
    assert partner.polar_discount_code == "pacs20"
    assert partner.polar_warning is None
    buyer = _user(db, "buyer", "buyer@acme.com")
    buyer.referred_by_partner_id = partner.id
    db.commit()
    assert checkout_discount_id(db, buyer) is None
    assert checkout_discount_code(db, buyer) == "pacs20"
    db.close()
