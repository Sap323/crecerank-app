"""Autopilot Fase 1A: fingerprint, score, detectores por reglas, elegibilidad de plan."""
from types import SimpleNamespace

from app.dashboard.autopilot.detect import (
    collect_raw_candidates,
    detect_directory_candidates,
    detect_technical_candidates,
    detect_visibility_drop_candidate,
)
from app.dashboard.autopilot.fingerprint import normalize_target, project_fingerprint
from app.dashboard.autopilot.scoring import gap_factor, intention_factor, score_project
from app.plans import (
    PLAN_ADMIN,
    PLAN_AGENCIA,
    PLAN_INICIAL,
    PLAN_PROFESIONAL,
    PLAN_PRUEBA,
    plan_includes_autopilot,
    user_eligible_for_autopilot,
)


def test_normalize_target_strips_www_and_path_root():
    assert normalize_target("https://www.Example.com/") == "example.com"
    assert normalize_target("example.com") == "example.com"
    assert normalize_target("https://example.com/guia/x") == "example.com/guia/x"


def test_fingerprint_stable_for_same_gap():
    a = project_fingerprint("technical_fix", target="https://www.Acme.com", check_id="llms_txt")
    b = project_fingerprint("technical_fix", target="acme.com", check_id="llms_txt")
    assert a == b
    c = project_fingerprint("insight", target="Rival", prompt_ids=["p2", "p1"])
    d = project_fingerprint("insight", target="rival", prompt_ids=["p1", "p2"])
    assert c == d
    assert a != c


def test_score_formula_and_breakdown():
    out = score_project(
        project_type="technical_fix",
        intention=2.0,
        gap=0.8,
        reach=1.0,
        confidence=0.5,
    )
    assert out["score"] == round((2.0 * 0.8 * 1.0 * 0.5) / 1.0, 6)
    assert out["score_breakdown"]["effort"] == 1.0
    hard = score_project(
        project_type="third_party_listing",
        intention=2.0,
        gap=0.8,
        reach=1.0,
        confidence=1.0,
    )
    assert hard["score"] < out["score"]  # esfuerzo 5 baja el score


def test_intention_and_gap_helpers():
    assert intention_factor("mejores crm para pymes") >= 2.0
    assert intention_factor("qué es un crm") == 1.0
    assert gap_factor(brand_visibility=10, competitor_visibility=40) == 0.3
    assert gap_factor(brand_visibility=50, competitor_visibility=40) == 0.0


def test_detect_technical_from_geo_cache():
    cache = {
        "checks": [
            {"id": "llms_txt", "title": "llms.txt", "status": "fail", "summary": "Falta llms.txt"},
            {"id": "ga4", "title": "GA4", "status": "fail", "summary": "sin ga4"},
            {"id": "ai_crawlers_access", "title": "Bots IA", "status": "pass", "summary": "ok"},
        ]
    }
    cands = detect_technical_candidates(brand_url="https://acme.com", geo_cache=cache)
    assert len(cands) == 1
    assert cands[0]["type"] == "technical_fix"
    assert cands[0]["source_check_id"] == "llms_txt"
    assert cands[0]["fingerprint"]


def test_detect_directory_only_when_not_listed():
    items = [
        {"payload": {"host": "g2.com", "name": "G2", "listed": False, "citation_count": 3}},
        {"payload": {"host": "capterra.com", "name": "Capterra", "listed": True}},
    ]
    cands = detect_directory_candidates(directory_items=items)
    assert len(cands) == 1
    assert cands[0]["type"] == "third_party_listing"
    assert "g2.com" in (cands[0].get("listado_url") or cands[0]["evidence"]["host"])


def test_detect_visibility_drop_respects_noise_floor(monkeypatch):
    monkeypatch.setenv("AUTOPILOT_NOISE_FLOOR_PP", "5")
    assert detect_visibility_drop_candidate(
        visibility_history=[40.0, 38.0, 37.0], brand_url="https://acme.com"
    ) is None
    drop = detect_visibility_drop_candidate(
        visibility_history=[50.0, 40.0, 28.0], brand_url="https://acme.com"
    )
    assert drop is not None
    assert drop["type"] == "content_refresh"
    assert drop["evidence"]["drop_pp"] == 22.0
    assert drop["priority_rank"] == 9


def test_collect_raw_candidates_merges_sources():
    raw = collect_raw_candidates(
        brand_url="https://acme.com",
        brand_names=["Acme"],
        geo_cache={
            "checks": [
                {"id": "structured_data", "title": "Schema", "status": "fail", "summary": "sin json-ld"},
            ]
        },
        competitors=[],
        competitors_by_prompt={},
        brand_visibility_by_prompt={},
        prompt_labels={},
        providers=["chatgpt"],
        directory_items=[
            {"payload": {"host": "clutch.co", "name": "Clutch", "listed": False, "citation_count": 2}}
        ],
        visibility_history=[10.0, 10.0, 10.0],
        scan_count=2,
        include_external_content=False,
    )
    types = {c["type"] for c in raw}
    assert "technical_fix" in types
    assert "third_party_listing" in types


def test_plan_includes_autopilot():
    assert plan_includes_autopilot(PLAN_PROFESIONAL)
    assert plan_includes_autopilot(PLAN_AGENCIA)
    assert plan_includes_autopilot(PLAN_ADMIN)
    assert not plan_includes_autopilot(PLAN_INICIAL)
    assert not plan_includes_autopilot(PLAN_PRUEBA)


def test_user_eligible_for_autopilot():
    pro = SimpleNamespace(plan=PLAN_PROFESIONAL, email="a@b.com", trial_ends_at=None, created_at=None)
    inicial = SimpleNamespace(plan=PLAN_INICIAL, email="a@b.com", trial_ends_at=None, created_at=None)
    assert user_eligible_for_autopilot(pro)
    assert not user_eligible_for_autopilot(inicial)
    assert not user_eligible_for_autopilot(None)
