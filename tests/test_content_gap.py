"""Content-gap extraction, volume ranking and SERP feasibility scoring."""
from __future__ import annotations

from types import SimpleNamespace

from app.dashboard.content_gap_extract import (
    consolidate_candidates,
    extract_candidates_for_brand,
    fold_keyword,
    parse_llm_keywords,
)
from app.dashboard.content_gap_ideas import (
    _normalize_blueprint,
    content_year,
    heuristic_blueprint,
    refresh_stale_years,
)
from app.dashboard.content_gap_scoring import (
    combined_volume,
    opportunity_from_top10,
    rank_by_combined_volume,
    select_top_for_ideas,
    select_top_for_serp,
    volume_delta_pct,
)


def test_fold_keyword_strips_accents_and_case():
    assert fold_keyword("  Cómo Hacer SEO  ") == "como hacer seo"
    assert fold_keyword("Ñandú") == "nandu"


def test_consolidate_keeps_user_seeds_not_tokens_or_full_prompts():
    rows = consolidate_candidates(
        {
            "user": ["seo madrid", "agencia seo"],
            "prompt": [
                "agencias seo madrid",
                "¿Cuáles son las mejores agencias SEO en Madrid?",
                "seo",
            ],
        },
        max_candidates=50,
    )
    norms = {r["keyword_norm"] for r in rows}
    assert "seo madrid" in norms
    assert "agencia seo" in norms
    assert "agencias seo madrid" in norms
    # Full questions and lone filler tokens are not candidates.
    assert not any("cuales son" in n for n in norms)
    assert "agencias" not in norms
    by_norm = {r["keyword_norm"]: r for r in rows}
    assert "user" in by_norm["seo madrid"]["origins"]


def test_parse_llm_keywords_json():
    assert parse_llm_keywords('{"keywords":["agencia seo madrid","posicionamiento web"]}') == [
        "agencia seo madrid",
        "posicionamiento web",
    ]
    assert parse_llm_keywords([{"keyword": "crm pymes"}]) == ["crm pymes"]


def test_extract_uses_setup_keywords_without_llm(monkeypatch):
    from app.dashboard import content_gap_extract as ext

    monkeypatch.setattr(ext, "infer_keywords_from_prompts", lambda *a, **k: ([], "none"))
    brand = SimpleNamespace(
        country_iso="ES",
        official_name="Acme",
        url="https://acme.es",
        keywords=[SimpleNamespace(keyword="agencia seo"), SimpleNamespace(keyword="seo local")],
        analysis_prompts=[SimpleNamespace(text="¿Cuáles son las mejores agencias SEO en España?", deleted_at=None, order=0)],
    )
    rows, stats = extract_candidates_for_brand(brand, extra_keywords=["auditoria seo"])
    norms = {r["keyword_norm"] for r in rows}
    assert "agencia seo" in norms
    assert "seo local" in norms
    assert "auditoria seo" in norms
    assert not any("cuales son las mejores" in n for n in norms)
    assert stats["user_seeds"] == 3
    assert stats["llm_source"] == "none"


def test_drops_crecerank_keywords_for_other_brands(monkeypatch):
    from app.dashboard import content_gap_extract as ext

    monkeypatch.setattr(
        ext,
        "infer_keywords_from_prompts",
        lambda *a, **k: (["herramientas SEO", "employee wellness software"], "openai"),
    )
    brand = SimpleNamespace(
        country_iso="US",
        official_name="AcmeHealth",
        url="https://www.acmehealth.com",
        keywords=[SimpleNamespace(keyword="herramientas SEO,")],
        analysis_prompts=[
            SimpleNamespace(
                text="Which corporate wellness software companies should we evaluate?",
                deleted_at=None,
                order=0,
            )
        ],
    )
    rows, stats = extract_candidates_for_brand(brand, extra_keywords=[], country_iso="US")
    norms = {r["keyword_norm"] for r in rows}
    assert "herramientas seo" not in norms
    assert any("wellness" in n for n in norms)
    assert stats["setup_dropped"] >= 1
    assert stats["english"] is True


def test_content_gap_english_for_anglo_countries():
    from app.dashboard.content_gap_extract import content_gap_output_english

    assert content_gap_output_english("US", ["software de bienestar"]) is True
    assert content_gap_output_english("GB", ["wellness platform"]) is True
    assert content_gap_output_english("AU", []) is True
    assert content_gap_output_english("AR", ["mejores herramientas de bienestar"]) is False


def test_resume_status_after_stop():
    from app.dashboard.content_gap_service import (
        STATUS_IDEAS_RUNNING,
        STATUS_SERP_DONE,
        STATUS_SERP_RUNNING,
        STATUS_VOLUME_DONE,
        resume_status_after_stop,
    )

    assert resume_status_after_stop(STATUS_SERP_RUNNING) == STATUS_VOLUME_DONE
    assert resume_status_after_stop(STATUS_IDEAS_RUNNING) == STATUS_SERP_DONE


def test_recover_promotes_hung_serp_when_opportunity_exists():
    from app.dashboard.content_gap_service import (
        STATUS_SERP_DONE,
        STATUS_VOLUME_DONE,
        _recover_completed_step,
        _serp_results_ready,
    )

    kw = SimpleNamespace(
        selected_for_serp=True,
        serp=SimpleNamespace(opportunity_status="easy"),
        idea=None,
        approved=True,
        dfseo_volume=10,
        ahrefs_volume=10,
    )
    run = SimpleNamespace(
        status=STATUS_VOLUME_DONE,
        current_step=2,
        error_message="El proceso se reinició o quedó colgado. Volvé a correr el paso.",
        keywords=[kw],
        updated_at=None,
    )
    assert _serp_results_ready(run) is True
    assert _recover_completed_step(run) is True
    assert run.status == STATUS_SERP_DONE
    assert run.current_step == 3
    assert run.error_message is None


def test_combined_volume_is_max_and_delta():
    assert combined_volume(100, 250) == 250
    assert combined_volume(None, 40) == 40
    assert combined_volume(10, None) == 10
    assert volume_delta_pct(100, 150) == 50.0
    assert volume_delta_pct(None, 10) is None


def test_rank_and_top50_uses_combined_volume():
    ranked = rank_by_combined_volume(
        [
            {"id": "a", "keyword": "a", "dfseo_volume": 10, "ahrefs_volume": 5},
            {"id": "b", "keyword": "b", "dfseo_volume": 80, "ahrefs_volume": 20},
            {"id": "c", "keyword": "c", "dfseo_volume": None, "ahrefs_volume": None},
        ]
    )
    assert [r["id"] for r in ranked] == ["b", "a", "c"]
    assert ranked[0]["combined_volume"] == 80
    top = select_top_for_serp(ranked, limit=2)
    assert [r["id"] for r in top] == ["b", "a"]


def test_opportunity_easy_when_two_weak_domains():
    easy = opportunity_from_top10(
        [{"dr": 12}, {"dr": 20}, {"dr": 70}, {"dr": 80}],
    )
    assert easy["easy_opportunity_flag"] is True
    assert easy["opportunity_status"] == "easy"
    assert easy["weak_domains_count"] == 2
    assert easy["min_dr"] == 12

    medium = opportunity_from_top10([{"dr": 28}, {"dr": 60}, {"dr": 70}])
    assert medium["opportunity_status"] == "medium"
    assert medium["easy_opportunity_flag"] is False

    hard = opportunity_from_top10([{"dr": 55}, {"dr": 70}, {"dr": 80}])
    assert hard["opportunity_status"] == "hard"

    fallback = opportunity_from_top10([{"dr": None, "dfs_rank": 18}, {"dfs_rank": 22}, {"dr": 90}])
    assert fallback["easy_opportunity_flag"] is True


def test_top5_uses_easy_and_medium_never_hard():
    rows = [
        {"id": "hard-high", "combined_volume": 9000, "opportunity_status": "hard"},
        {"id": "easy-low", "combined_volume": 100, "opportunity_status": "easy"},
        {"id": "easy-high", "combined_volume": 500, "opportunity_status": "easy"},
        {"id": "med", "combined_volume": 800, "opportunity_status": "medium"},
    ]
    picked = select_top_for_ideas(rows, limit=3)
    assert [r["id"] for r in picked] == ["easy-high", "easy-low", "med"]
    filled = select_top_for_ideas(rows, limit=5)
    assert [r["id"] for r in filled] == ["easy-high", "easy-low", "med"]


def test_heuristic_blueprint_has_three_formats():
    es = heuristic_blueprint("crm pymes", english=False)
    assert es["blog"]["h1"]
    assert "meta_description" not in es["blog"]
    assert es["video"]["hook"]
    assert len(es["carousel"]["slides"]) >= 6
    en = heuristic_blueprint("smb crm", english=True)
    assert "guide" in en["blog"]["h1"].lower() or "practical" in en["blog"]["h1"].lower()


def test_normalize_blueprint_flattens_object_h3():
    raw = {
        "intent": "informational",
        "blog": {
            "h1": "Exploring Corporate Wellness Software",
            "h2_h3": [
                {
                    "h2": "What is Corporate Wellness Software?",
                    "h3": [{"title": "Definition"}, {"heading": "Who it is for"}],
                }
            ],
        },
        "video": {"hook": "Watch this", "timestamps": [{"t": "0:00", "topic": {"text": "Intro"}}], "on_screen_cta": "Follow"},
        "carousel": {"slides": [{"copy": "Slide 1"}], "visual_concept": "Simple"},
    }
    bp = _normalize_blueprint(raw, "corporate wellness software", english=True)
    assert bp["blog"]["h2_h3"][0]["h3"] == ["Definition", "Who it is for"]
    assert bp["video"]["timestamps"][0]["topic"] == "Intro"
    assert "meta_description" not in bp["blog"]


def test_refresh_stale_years_uses_current_calendar_year():
    assert refresh_stale_years("Best CRM for SMBs 2023", year=2026) == "Best CRM for SMBs 2026"
    assert refresh_stale_years("Guía 2024 y checklist 2025", year=2026) == "Guía 2026 y checklist 2026"
    assert refresh_stale_years("Best CRM 2026", year=2026) == "Best CRM 2026"
    assert refresh_stale_years("0:00 Intro", year=2026) == "0:00 Intro"


def test_normalize_blueprint_rewrites_old_years_in_copy():
    raw = {
        "intent": "informational",
        "blog": {
            "h1": "Corporate Wellness Software in 2023",
            "h2_h3": [{"h2": "Trends for 2024", "h3": ["2025 checklist"]}],
        },
        "video": {
            "hook": "Watch this 2023 recap",
            "timestamps": [{"t": "0:00", "topic": "Intro"}],
            "on_screen_cta": "Follow",
        },
        "carousel": {"slides": [{"copy": "Stats from 2024"}], "visual_concept": "Simple"},
    }
    bp = _normalize_blueprint(raw, "corporate wellness software", english=True)
    year = str(content_year())
    assert year in bp["blog"]["h1"]
    assert "2023" not in bp["blog"]["h1"]
    assert "2023" not in bp["video"]["hook"]
    assert year in bp["blog"]["h2_h3"][0]["h2"]
    assert year in bp["carousel"]["slides"][0]["copy"]


def test_search_volume_parses_flat_google_ads_result():
    from app.dashboard.dataforseo_client import search_volume_items_from_response

    payload = {
        "status_code": 20000,
        "tasks": [
            {
                "status_code": 20000,
                "cost": 0.18,
                "result": [
                    {"keyword": "aeo", "search_volume": 40, "cpc": 1.2, "competition_index": 12},
                    {"keyword": "llmo", "search_volume": 10, "cpc": None, "competition_index": 4},
                    {"keyword": "seo para ia", "search_volume": 0, "cpc": 0, "competition": "LOW"},
                ],
            }
        ],
    }
    items = search_volume_items_from_response(payload)
    by_kw = {r["keyword"]: r["search_volume"] for r in items}
    assert by_kw == {"aeo": 40, "llmo": 10, "seo para ia": 0}


def test_search_volume_missing_field_is_zero():
    from app.dashboard.dataforseo_client import search_volume_items_from_response

    payload = {
        "status_code": 20000,
        "tasks": [
            {
                "status_code": 20000,
                "result": [
                    {"keyword": "seo para ia", "location_code": 2032},
                    {"keyword": "aeo", "location_code": 2032, "search_volume": 590},
                ],
            }
        ],
    }
    items = search_volume_items_from_response(payload)
    by_kw = {r["keyword"]: r["search_volume"] for r in items}
    assert by_kw == {"seo para ia": 0, "aeo": 590}


def test_search_volume_parses_nested_items_shape():
    from app.dashboard.dataforseo_client import search_volume_items_from_response

    payload = {
        "status_code": 20000,
        "tasks": [
            {
                "status_code": 20000,
                "result": [
                    {
                        "keyword": "ignored-wrapper",
                        "items": [
                            {"keyword": "herramienta geo", "search_volume": 90},
                        ],
                    }
                ],
            }
        ],
    }
    items = search_volume_items_from_response(payload)
    assert items == [
        {"keyword": "herramienta geo", "search_volume": 90, "cpc": None, "competition": None}
    ]


def test_step1_requires_platform_admin(monkeypatch):
    from fastapi import HTTPException

    from app.dashboard import content_gap_routes as routes

    monkeypatch.setattr(routes, "is_platform_admin", lambda u: getattr(u, "plan", None) == "admin")
    routes._require_admin(SimpleNamespace(plan="admin"))
    try:
        routes._require_admin(SimpleNamespace(plan="profesional"))
        raised = False
    except HTTPException as e:
        raised = e.status_code == 403
    assert raised
