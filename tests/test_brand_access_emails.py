"""Quienes tienen acceso a una marca reciben los mails del piloto."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401
import app.auth.models  # noqa: F401
import app.setup.models  # noqa: F401
from app.auth.models import User
from app.database import Base
from app.setup.brand_access import list_brand_access_emails
from app.setup.models import Brand, BrandMember


def _session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, Brand.__table__, BrandMember.__table__],
    )
    return sessionmaker(bind=engine, future=True)()


def test_access_emails_include_owner_and_members_once():
    db = _session()
    db.add(User(id="owner", email="Gonzalo@CRMDemo.com", name="Gonzalo", plan="profesional"))
    db.add(User(id="franco", email="franco@crm-demo.com", name="Franco", plan="inicial"))
    db.add(User(id="dup", email="gonzalo@crm-demo.com", name="Dup", plan="inicial"))
    brand = Brand(id="b1", user_id="owner", url="https://crm-demo.com", country_iso="ES")
    db.add(brand)
    db.add(BrandMember(id="m1", brand_id="b1", user_id="franco", role="co_owner"))
    db.add(BrandMember(id="m2", brand_id="b1", user_id="dup", role="viewer"))
    db.commit()

    assert list_brand_access_emails(db, brand) == [
        "gonzalo@crm-demo.com",
        "franco@crm-demo.com",
    ]
