"""Búsqueda admin de análisis por web, nombre de marca o mail."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401
import app.auth.models  # noqa: F401
import app.billing.models  # noqa: F401
import app.setup.models  # noqa: F401
from app.admin_audit.routes import recent_scans_query
from app.auth.models import User
from app.dashboard.models import Scan
from app.database import Base
from app.setup.models import Brand


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine, tables=[User.__table__, Brand.__table__, Scan.__table__])
    Session = sessionmaker(bind=engine, future=True)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _scan(db, *, user_id, email, brand_id, url, name, at_scan, started):
    db.add(User(id=user_id, email=email, plan="profesional"))
    db.add(Brand(id=brand_id, user_id=user_id, url=url, official_name=name, country_iso="MX"))
    db.add(
        Scan(
            id=f"scan-{brand_id}",
            brand_id=brand_id,
            brand_url_at_scan=at_scan,
            started_at=started,
            execution_status="completed",
            finished_at=started,
        )
    )


def test_recent_scans_query_matches_url_name_and_email(db):
    now = datetime.now(timezone.utc)
    _scan(
        db,
        user_id="u1",
        email="ana@acme.com",
        brand_id="b1",
        url="https://www.acme.com",
        name="Clínica Acme",
        at_scan="https://acme.com/mx",
        started=now,
    )
    _scan(
        db,
        user_id="u2",
        email="beto@otra.mx",
        brand_id="b2",
        url="https://otra.mx",
        name="Otra Marca",
        at_scan="https://otra.mx",
        started=now - timedelta(days=1),
    )
    db.commit()

    def ids(q):
        return [scan.id for scan, _brand, _owner in recent_scans_query(db, q).all()]

    assert ids("") == ["scan-b1", "scan-b2"]
    assert ids("acme.com") == ["scan-b1"]
    assert ids("clínica") == ["scan-b1"]
    assert ids("ANA@ACME") == ["scan-b1"]
    assert ids("otra.mx") == ["scan-b2"]
    assert ids("%") == []
    assert ids("nadie") == []
