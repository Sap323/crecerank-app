"""El invitado puede dejar una marca compartida sin tocar la del dueño."""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401
import app.auth.models  # noqa: F401
import app.setup.models  # noqa: F401
from app.auth.models import User
from app.database import Base
from app.setup.brand_share_routes import leave_shared_brand
from app.setup.models import Brand, BrandMember


def _session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, Brand.__table__, BrandMember.__table__],
    )
    return sessionmaker(bind=engine, future=True)()


def _user(db, user_id, email, active_brand_id=None):
    user = User(id=user_id, email=email, name=email, plan="inicial", active_brand_id=active_brand_id)
    db.add(user)
    return user


def _brand(db, brand_id, user_id, url):
    brand = Brand(id=brand_id, user_id=user_id, url=url, country_iso="ES")
    db.add(brand)
    return brand


def test_member_leaves_shared_brand_and_owner_keeps_it(monkeypatch):
    events = []
    monkeypatch.setattr(
        "app.setup.brand_share_routes.record_audit_event",
        lambda **kwargs: events.append(kwargs),
    )
    db = _session()
    owner = _user(db, "owner-1", "owner@acme.com")
    guest = _user(db, "guest-1", "guest@acme.com", active_brand_id="shared-b")
    other = _user(db, "other-1", "other@acme.com")
    _brand(db, "owned-b", "guest-1", "https://mia.example")
    shared = _brand(db, "shared-b", "owner-1", "https://ellos.example")
    db.add(BrandMember(id="m-guest", brand_id="shared-b", user_id="guest-1", role="viewer", invited_by_user_id="owner-1"))
    db.add(BrandMember(id="m-other", brand_id="shared-b", user_id="other-1", role="co_owner", invited_by_user_id="owner-1"))
    db.commit()

    out = leave_shared_brand("shared-b", db=db, user=guest)

    assert out == {"ok": True, "active_brand_id": "owned-b"}
    assert guest.active_brand_id == "owned-b"
    assert db.query(Brand).filter(Brand.id == "shared-b").one().user_id == owner.id
    assert shared.url == "https://ellos.example"
    assert (
        db.query(BrandMember)
        .filter(BrandMember.brand_id == "shared-b", BrandMember.user_id == "guest-1")
        .first()
        is None
    )
    still = db.query(BrandMember).filter(BrandMember.id == "m-other").one()
    assert still.user_id == other.id
    assert still.role == "co_owner"
    assert events[0]["action"] == "brand_share.member_left"
    assert events[0]["actor_user_id"] == "guest-1"
    assert events[0]["subject_user_id"] == "owner-1"
    assert events[0]["detail"]["role"] == "viewer"
    db.close()


def test_leaving_active_shared_brand_switches_to_another_shared_one(monkeypatch):
    monkeypatch.setattr("app.setup.brand_share_routes.record_audit_event", lambda **kwargs: None)
    db = _session()
    _user(db, "owner-1", "owner@acme.com")
    guest = _user(db, "guest-1", "guest@acme.com", active_brand_id="shared-a")
    _brand(db, "shared-a", "owner-1", "https://a.example")
    _brand(db, "shared-b", "owner-1", "https://b.example")
    db.add(BrandMember(id="m-a", brand_id="shared-a", user_id="guest-1", role="viewer"))
    db.add(BrandMember(id="m-b", brand_id="shared-b", user_id="guest-1", role="co_owner"))
    db.commit()

    out = leave_shared_brand("shared-a", db=db, user=guest)

    assert out["active_brand_id"] == "shared-b"
    assert db.query(Brand).filter(Brand.id == "shared-a").one().user_id == "owner-1"
    assert db.query(BrandMember).filter(BrandMember.brand_id == "shared-b", BrandMember.user_id == "guest-1").one()
    db.close()


def test_leaving_inactive_share_keeps_current_active_brand(monkeypatch):
    monkeypatch.setattr("app.setup.brand_share_routes.record_audit_event", lambda **kwargs: None)
    db = _session()
    _user(db, "owner-1", "owner@acme.com")
    guest = _user(db, "guest-1", "guest@acme.com", active_brand_id="owned-b")
    _brand(db, "owned-b", "guest-1", "https://mia.example")
    _brand(db, "shared-b", "owner-1", "https://ellos.example")
    db.add(BrandMember(id="m-guest", brand_id="shared-b", user_id="guest-1", role="viewer"))
    db.commit()

    out = leave_shared_brand("shared-b", db=db, user=guest)

    assert out["active_brand_id"] == "owned-b"
    assert guest.active_brand_id == "owned-b"
    db.close()


def test_owner_cannot_leave_their_own_brand():
    db = _session()
    owner = _user(db, "owner-1", "owner@acme.com", active_brand_id="owned-b")
    _brand(db, "owned-b", "owner-1", "https://mia.example")
    db.commit()

    with pytest.raises(HTTPException) as exc:
        leave_shared_brand("owned-b", db=db, user=owner)

    assert exc.value.status_code == 400
    assert db.query(Brand).filter(Brand.id == "owned-b").one().user_id == "owner-1"
    db.close()


def test_stranger_cannot_leave_a_brand_they_do_not_share():
    db = _session()
    _user(db, "owner-1", "owner@acme.com")
    stranger = _user(db, "stranger-1", "stranger@acme.com")
    _brand(db, "shared-b", "owner-1", "https://ellos.example")
    db.commit()

    with pytest.raises(HTTPException) as exc:
        leave_shared_brand("shared-b", db=db, user=stranger)

    assert exc.value.status_code == 404
    assert db.query(Brand).filter(Brand.id == "shared-b").count() == 1
    db.close()
