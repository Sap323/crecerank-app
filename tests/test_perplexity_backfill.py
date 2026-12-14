"""Backfill admin: Perplexity entra al análisis existente; el resto de los LLMs queda."""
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
from app.dashboard.provider_backfill import (
    _IN_FLIGHT,
    execute_perplexity_backfill,
    prepare_perplexity_backfill,
    release_backfill_flight,
)
from app.setup.models import AnalysisPrompt, Brand, BrandVariation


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
        _IN_FLIGHT.clear()


def _seed(db, *, finished=True, with_old_perplexity=False):
    db.add(User(id="u1", email="ana@acme.com", plan="profesional"))
    db.add(Brand(id="b1", user_id="u1", url="https://acme.com", country_iso="MX"))
    db.add(BrandVariation(id="v1", brand_id="b1", variation="Acme"))
    db.add(
        AnalysisPrompt(
            id="p1",
            brand_id="b1",
            text="texto editado después del análisis",
            order=0,
            included_in_scan=True,
        )
    )
    db.add(
        Scan(
            id="s1",
            brand_id="b1",
            brand_url_at_scan="https://acme.com",
            finished_at=datetime.now(timezone.utc) if finished else None,
            execution_status="completed" if finished else "running",
            visibility_pct=0,
            summary={
                "runs_per_llm": 1,
                "by_provider": {"chatgpt": {"total": 1, "mentioned": 0}},
                "api_costs": {"total_usd_estimate": 0.2, "cloro": {"usd": 0.2}},
                "phase_timings": {"cloro_fetch_ms": 10},
                "brand_url": "https://acme.com",
            },
            panel_cache={"stale": True},
            sources_analysis_cache={"sources": [{"url": "https://vieja.example"}]},
        )
    )
    db.add(
        ScanResult(
            id="r-gpt",
            scan_id="s1",
            prompt_id="p1",
            provider="chatgpt",
            run_index=1,
            brand_mentioned=False,
            raw_text="sin marca en chatgpt",
        )
    )
    db.add(
        RawResponse(
            id="raw-gpt",
            scan_result_id="r-gpt",
            provider="chatgpt",
            prompt="mejores clínicas en Monterrey",
            response_text="sin marca en chatgpt",
            sources=[{"url": "https://chatgpt.example", "label": "Chat"}],
        )
    )
    if with_old_perplexity:
        db.add(
            ScanResult(
                id="r-px",
                scan_id="s1",
                prompt_id="p1",
                provider="perplexity",
                run_index=1,
                brand_mentioned=False,
                raw_text="respuesta vieja vacía",
            )
        )
        db.add(
            RawResponse(
                id="raw-px",
                scan_result_id="r-px",
                provider="perplexity",
                prompt="mejores clínicas en Monterrey",
                response_text="respuesta vieja vacía",
                sources=[],
            )
        )
    db.commit()


def _patch_queries(monkeypatch, results):
    def fake_queries(country, tasks, **kwargs):
        assert country == "MX"
        assert tasks == [("p1", "mejores clínicas en Monterrey", "perplexity", 1)]
        assert kwargs.get("scan_id") == "s1"
        return results

    monkeypatch.setattr("app.dashboard.provider_backfill.run_queries_concurrent", fake_queries)
    monkeypatch.setattr(
        "app.dashboard.provider_backfill.get_brand_mention_and_position_batch",
        lambda texts, variations: [(True, 2) for _ in texts],
    )
    monkeypatch.setattr(
        "app.dashboard.provider_backfill.extract_competitors_from_responses",
        lambda *args, **kwargs: ([{"name": "Rival"}], {"p1": []}, {"perplexity": []}, {}),
    )
    monkeypatch.setattr(
        "app.dashboard.sources_panel._schedule_sources_panel_rebuild",
        lambda scan_id: scheduled.append(scan_id),
    )


scheduled: list[str] = []


def test_backfill_adds_perplexity_and_keeps_chatgpt(db, monkeypatch):
    global scheduled
    scheduled = []
    _seed(db)
    _patch_queries(
        monkeypatch,
        [
            (
                "p1",
                "mejores clínicas en Monterrey",
                "perplexity",
                1,
                {
                    "success": True,
                    "text": "Acme es una opción en Monterrey",
                    "sources": [{"url": "https://acme.com", "label": "Acme"}],
                    "cloro_extracts": {"engine": "dataforseo", "search_queries": ["clínicas monterrey"]},
                },
            )
        ],
    )

    out = execute_perplexity_backfill(db, "s1")

    assert out["ok"] is True
    assert out["saved"] == 1
    assert db.query(Scan).count() == 1
    scan = db.query(Scan).filter(Scan.id == "s1").one()
    assert scan.execution_status == "completed"
    assert scan.finished_at is not None
    gpt = db.query(ScanResult).filter_by(scan_id="s1", provider="chatgpt").one()
    assert gpt.raw_text == "sin marca en chatgpt"
    assert gpt.brand_mentioned is False
    px = db.query(ScanResult).filter_by(scan_id="s1", provider="perplexity").one()
    assert px.prompt_id == "p1"
    assert px.brand_mentioned is True
    assert px.position == 2
    assert px.raw_text == "Acme es una opción en Monterrey"
    raw = db.query(RawResponse).filter_by(scan_result_id=px.id).one()
    assert raw.prompt == "mejores clínicas en Monterrey"
    assert raw.sources[0]["url"] == "https://acme.com"
    assert scan.visibility_pct == 50.0
    assert scan.summary["by_provider"]["chatgpt"]["total"] == 1
    assert scan.summary["by_provider"]["perplexity"]["mentioned"] == 1
    assert scan.summary["api_costs"]["total_usd_estimate"] == 0.2
    assert scan.summary["phase_timings"]["cloro_fetch_ms"] == 10
    assert scan.summary["provider_backfill"]["status"] == "completed"
    assert scan.summary["provider_backfill"]["saved"] == 1
    assert scan.summary["competitors"][0]["name"] == "Rival"
    assert scan.panel_cache is None
    assert scan.sources_analysis_cache is None
    assert scheduled == ["s1"]
    gpt_raw = db.query(RawResponse).filter_by(id="raw-gpt").one()
    assert gpt_raw.response_text == "sin marca en chatgpt"


def test_failed_perplexity_does_not_touch_existing_rows(db, monkeypatch):
    _seed(db, with_old_perplexity=True)
    _patch_queries(
        monkeypatch,
        [
            (
                "p1",
                "mejores clínicas en Monterrey",
                "perplexity",
                1,
                {"success": False, "text": "", "error": "perplexity_failed"},
            )
        ],
    )

    out = execute_perplexity_backfill(db, "s1")

    assert out["error"] == "no_results"
    assert db.query(Scan).count() == 1
    px = db.query(ScanResult).filter_by(provider="perplexity").one()
    assert px.id == "r-px"
    assert px.raw_text == "respuesta vieja vacía"
    gpt = db.query(ScanResult).filter_by(provider="chatgpt").one()
    assert gpt.raw_text == "sin marca en chatgpt"
    scan = db.query(Scan).filter(Scan.id == "s1").one()
    assert scan.visibility_pct == 0
    assert scan.summary["api_costs"]["cloro"]["usd"] == 0.2
    assert scan.summary["provider_backfill"]["status"] == "failed"
    assert scan.panel_cache == {"stale": True}


def test_successful_rerun_replaces_only_perplexity(db, monkeypatch):
    global scheduled
    scheduled = []
    _seed(db, with_old_perplexity=True)
    _patch_queries(
        monkeypatch,
        [
            (
                "p1",
                "mejores clínicas en Monterrey",
                "perplexity",
                1,
                {
                    "success": True,
                    "text": "Acme aparece en Perplexity",
                    "sources": [],
                    "cloro_extracts": {"engine": "dataforseo"},
                },
            )
        ],
    )

    out = execute_perplexity_backfill(db, "s1")

    assert out["saved"] == 1
    rows = db.query(ScanResult).filter_by(scan_id="s1", provider="perplexity").all()
    assert len(rows) == 1
    assert rows[0].id != "r-px"
    assert rows[0].raw_text == "Acme aparece en Perplexity"
    assert db.query(RawResponse).filter_by(id="raw-px").count() == 0
    assert db.query(ScanResult).filter_by(id="r-gpt").one().raw_text == "sin marca en chatgpt"


def test_prepare_rejects_unfinished_and_a_second_run(db, monkeypatch):
    monkeypatch.setattr("app.dashboard.provider_backfill.perplexity_via_dataforseo", lambda: True)
    _seed(db, finished=False)
    assert prepare_perplexity_backfill(db, "s1")["error"] == "scan_not_completed"

    scan = db.query(Scan).filter(Scan.id == "s1").one()
    scan.finished_at = datetime.now(timezone.utc)
    scan.execution_status = "completed"
    db.commit()

    first = prepare_perplexity_backfill(db, "s1")
    assert first["status"] == "started"
    assert first["prompts"] == 1
    assert first["tasks"] == 1
    assert db.query(Scan).filter(Scan.id == "s1").one().summary["provider_backfill"]["status"] == "running"
    second = prepare_perplexity_backfill(db, "s1")
    assert second["error"] == "already_running"
    release_backfill_flight("s1")
    assert prepare_perplexity_backfill(db, "s1")["error"] == "already_running"
