"""Mover un prompt de set reutiliza respuestas ya medidas en el último análisis del destino."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401  (JSONB → JSON en sqlite)
import app.auth.models  # noqa: F401
import app.billing.models  # noqa: F401
import app.setup.models  # noqa: F401
from app.auth.models import User
from app.dashboard.models import RawResponse, Scan, ScanResult
from app.dashboard.run_scan import prompt_delete_recalc_background_task
from app.setup.models import AnalysisPrompt, Brand, BrandVariation


class _SessionProxy:
    def __init__(self, session):
        self._session = session

    def close(self):
        return None

    def __getattr__(self, name):
        return getattr(self._session, name)


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:", future=True)
    from app.database import Base

    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            Brand.__table__,
            BrandVariation.__table__,
            AnalysisPrompt.__table__,
            Scan.__table__,
            ScanResult.__table__,
            RawResponse.__table__,
        ],
    )
    Session = sessionmaker(bind=engine, future=True)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _seed(db, *, primary_finished, secondary_finished, primary_has_moved=False):
    db.add(User(id="u1", email="ana@acme.com", plan="admin"))
    db.add(Brand(id="b1", user_id="u1", url="https://acme.com", country_iso="ES"))
    db.add(BrandVariation(id="v1", brand_id="b1", variation="Acme"))
    db.add(
        AnalysisPrompt(
            id="p-moved",
            brand_id="b1",
            text="hoteles con ia en madrid",
            order=0,
            included_in_scan=True,
            prompt_set="primary",
        )
    )
    db.add(
        AnalysisPrompt(
            id="p-stay",
            brand_id="b1",
            text="prompt que sigue en secundarios",
            order=1,
            included_in_scan=True,
            prompt_set="secondary",
        )
    )
    db.add(
        AnalysisPrompt(
            id="p-primary",
            brand_id="b1",
            text="prompt que ya estaba en primarios",
            order=2,
            included_in_scan=True,
            prompt_set="primary",
        )
    )
    db.add(
        Scan(
            id="s-primary",
            brand_id="b1",
            finished_at=primary_finished,
            execution_status="completed",
            prompt_set="primary",
            visibility_pct=0,
            summary={"competitors_by_prompt": {}},
            panel_cache={"stale": True},
            analysis_prompt_text_at_scan="prompt que ya estaba en primarios",
        )
    )
    db.add(
        Scan(
            id="s-secondary",
            brand_id="b1",
            finished_at=secondary_finished,
            execution_status="completed",
            prompt_set="secondary",
            visibility_pct=50,
            summary={
                "competitors_by_prompt": {
                    "p-moved": [{"name": "Otro", "visibility_pct": 80, "avg_position": 2}]
                }
            },
        )
    )
    db.add(
        ScanResult(
            id="r-primary",
            scan_id="s-primary",
            prompt_id="p-primary",
            provider="chatgpt",
            run_index=1,
            brand_mentioned=False,
        )
    )
    db.add(
        ScanResult(
            id="r-moved",
            scan_id="s-secondary",
            prompt_id="p-moved",
            provider="chatgpt",
            run_index=1,
            brand_mentioned=True,
            position=1,
            raw_text="Acme aparece primera",
        )
    )
    db.add(
        RawResponse(
            id="raw-moved",
            scan_result_id="r-moved",
            provider="chatgpt",
            prompt="hoteles con ia en madrid",
            response_text="Acme aparece primera",
            sources=[{"url": "https://acme.com", "label": "Acme"}],
        )
    )
    db.add(
        ScanResult(
            id="r-stay",
            scan_id="s-secondary",
            prompt_id="p-stay",
            provider="chatgpt",
            run_index=1,
            brand_mentioned=False,
        )
    )
    if primary_has_moved:
        db.add(
            ScanResult(
                id="r-moved-old",
                scan_id="s-primary",
                prompt_id="p-moved",
                provider="chatgpt",
                run_index=1,
                brand_mentioned=False,
                raw_text="medicion vieja",
            )
        )
    db.commit()


def _recalc(db, monkeypatch):
    monkeypatch.setattr("app.dashboard.run_scan.SessionLocal", lambda: _SessionProxy(db))
    prompt_delete_recalc_background_task(
        ["s-primary", "s-secondary"],
        "b1",
        ["p-moved"],
    )
    db.expire_all()


def _rows(db, scan_id, prompt_id):
    return (
        db.query(ScanResult)
        .filter(ScanResult.scan_id == scan_id, ScanResult.prompt_id == prompt_id)
        .all()
    )


def test_move_to_primary_reuses_secondary_answers(db, monkeypatch):
    _seed(
        db,
        primary_finished=datetime(2026, 1, 1, tzinfo=timezone.utc),
        secondary_finished=datetime(2026, 2, 1, tzinfo=timezone.utc),
    )
    _recalc(db, monkeypatch)

    primary = db.query(Scan).filter(Scan.id == "s-primary").one()
    secondary = db.query(Scan).filter(Scan.id == "s-secondary").one()
    moved = _rows(db, "s-primary", "p-moved")
    assert primary.visibility_pct == 50.0
    assert len(moved) == 1
    assert moved[0].brand_mentioned is True
    assert moved[0].position == 1
    raw = db.query(RawResponse).filter(RawResponse.scan_result_id == moved[0].id).one()
    assert raw.sources == [{"url": "https://acme.com", "label": "Acme"}]
    assert _rows(db, "s-primary", "p-stay") == []
    assert len(_rows(db, "s-secondary", "p-moved")) == 1
    assert secondary.visibility_pct == 0.0
    assert primary.panel_cache is None
    assert "hoteles con ia en madrid" in (primary.analysis_prompt_text_at_scan or "")
    comps = (primary.summary or {}).get("competitors_by_prompt") or {}
    assert comps.get("p-moved")[0]["name"] == "Otro"

    _recalc(db, monkeypatch)
    assert len(_rows(db, "s-primary", "p-moved")) == 1
    assert db.query(Scan).filter(Scan.id == "s-primary").one().visibility_pct == 50.0


def test_newer_destination_measurement_is_kept(db, monkeypatch):
    _seed(
        db,
        primary_finished=datetime(2026, 3, 1, tzinfo=timezone.utc),
        secondary_finished=datetime(2026, 2, 1, tzinfo=timezone.utc),
        primary_has_moved=True,
    )
    _recalc(db, monkeypatch)

    moved = _rows(db, "s-primary", "p-moved")
    primary = db.query(Scan).filter(Scan.id == "s-primary").one()
    assert len(moved) == 1
    assert moved[0].id == "r-moved-old"
    assert moved[0].brand_mentioned is False
    assert primary.visibility_pct == 0.0


def test_newer_primary_scan_still_receives_prompt_it_never_ran(db, monkeypatch):
    _seed(
        db,
        primary_finished=datetime(2026, 3, 1, tzinfo=timezone.utc),
        secondary_finished=datetime(2026, 2, 1, tzinfo=timezone.utc),
    )
    _recalc(db, monkeypatch)

    moved = _rows(db, "s-primary", "p-moved")
    primary = db.query(Scan).filter(Scan.id == "s-primary").one()
    assert len(moved) == 1
    assert moved[0].brand_mentioned is True
    assert primary.visibility_pct == 50.0
