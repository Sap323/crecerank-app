"""Tests for brand-adaptive GEO playbook scoring."""

from app.dashboard.geo_playbook_adaptation import (
    adapted_category_targets,
    build_adaptation_notes,
    build_brand_playbook_context,
    build_ugc_channel_profile,
    check_urgency_score,
    sort_checks_for_brand,
)


def _ugc_sources_linkedin_beats_youtube():
    return [
        {
            "url": "https://www.linkedin.com/posts/acme-ceo-123",
            "url_category": "ugc",
            "relevance_score": 72,
            "relevance_meta": {
                "domain_citation_pct": 38,
                "domain_relevance_pct": 55,
                "citations_domain_scan": 4,
            },
        },
        {
            "url": "https://www.linkedin.com/pulse/geo-trends-acme",
            "url_category": "ugc",
            "relevance_score": 65,
            "relevance_meta": {
                "domain_citation_pct": 30,
                "domain_relevance_pct": 48,
                "citations_domain_scan": 3,
            },
        },
        {
            "url": "https://www.youtube.com/watch?v=abc123",
            "url_category": "ugc",
            "relevance_score": 40,
            "relevance_meta": {
                "domain_citation_pct": 12,
                "domain_relevance_pct": 18,
                "citations_domain_scan": 1,
            },
        },
        {
            "url": "https://www.reddit.com/r/marketing/comments/xyz",
            "url_category": "ugc",
            "relevance_score": 8,
            "relevance_meta": {
                "domain_citation_pct": 2,
                "domain_relevance_pct": 5,
                "citations_domain_scan": 0,
            },
        },
    ]


def test_platform_weights_favor_linkedin_over_youtube_from_ugc_sources():
    ctx = build_brand_playbook_context(
        {"checks": []},
        citation_sources=_ugc_sources_linkedin_beats_youtube(),
    )
    assert ctx.ugc_from_citations is True
    assert ctx.platform_weights["linkedin"] > ctx.platform_weights["youtube"]
    assert ctx.platform_weights["reddit"] < 0.25
    assert ctx.ugc_citation_counts["linkedin"] >= ctx.ugc_citation_counts["youtube"]
    assert any("LinkedIn" in n for n in ctx.notes)
    assert any("Reddit" in n for n in ctx.notes)


def test_build_ugc_channel_profile_ignores_non_ugc_sources():
    sources = [
        {
            "url": "https://acme.com/blog/post",
            "url_category": "own_brand",
            "relevance_meta": {"citations_domain_scan": 10},
        },
        *_ugc_sources_linkedin_beats_youtube(),
    ]
    relevance, weights, counts, notes, used = build_ugc_channel_profile(sources)
    assert used is True
    assert relevance["linkedin"] > relevance["reddit"]
    assert weights["reddit"] < 0.22


def test_adapted_targets_reduce_reddit_when_low_ugc_relevance():
    ctx = build_brand_playbook_context(
        {"checks": []},
        citation_sources=_ugc_sources_linkedin_beats_youtube(),
    )
    base = {
        "custom_mentions": 1,
        "relevant_mentions": 1,
        "technical": 1,
        "reddit": 1,
        "youtube": 1,
        "linkedin": 0,
    }
    out = adapted_category_targets(base, ctx, fortnight_id="m2_q1")
    assert out["reddit"] <= base["reddit"]


def test_gsc_scores_higher_than_passed_check():
    ctx = build_brand_playbook_context({"checks": []})
    gsc = {"id": "gsc", "relevance": 80, "status": "fail"}
    ok = {"id": "llms_txt", "relevance": 80, "status": "pass"}
    assert check_urgency_score(gsc, ctx, "technical") > check_urgency_score(ok, ctx, "technical")


def test_sort_puts_failures_first():
    ctx = build_brand_playbook_context({"checks": []})
    checks = [
        {"id": "ga4", "relevance": 70, "status": "pass"},
        {"id": "gsc", "relevance": 90, "status": "fail"},
        {"id": "robots_txt", "relevance": 60, "status": "warn"},
    ]
    ordered = sort_checks_for_brand(checks, ctx, "technical")
    assert ordered[0]["id"] == "gsc"


def test_adaptation_notes_include_visibility_and_audit():
    checks = [
        {"id": "gsc", "title": "GSC", "relevance": 90, "status": "fail", "category": "technical"},
        {"id": "site_speed", "title": "Speed", "relevance": 70, "status": "fail", "category": "technical"},
        {"id": "schema_markup", "title": "Schema", "relevance": 60, "status": "fail", "category": "technical"},
        {"id": "src_geo_1", "title": "Medio X", "relevance": 80, "status": "fail", "category": "off_page"},
    ]
    ctx = build_brand_playbook_context(
        {"checks": checks, "ai_crawler_access": [{"crawler": "GPTBot", "status": "blocked"}]},
        visibility_pct=2.5,
        domain_rating=18,
        citation_sources=[
            {"url": "https://competitor.com/blog", "url_category": "corporate"},
            {"url": "https://competitor.com/blog2", "url_category": "corporate"},
            {"url": "https://www.linkedin.com/posts/foo", "url_category": "ugc"},
        ],
    )
    blob = " ".join(ctx.notes)
    assert "2.5%" in blob or "Visibilidad" in blob
    assert "Auditoría GEO" in blob
    assert any("Prioridad técnica" in n for n in ctx.notes)
    assert any("GPTBot" in n or "crawlers" in n.lower() for n in ctx.notes)
    assert any("fuentes citadas" in n.lower() for n in ctx.notes)


def test_build_adaptation_notes_src_geo_outreach():
    notes = build_adaptation_notes(
        checks=[
            {"id": "src_geo_abc", "title": "Forbes LATAM", "status": "fail"},
            {"id": "src_geo_def", "title": "Blog sector", "status": "warn"},
        ],
        audit_overall=50,
        pillar_scores={"technical_foundations": 30},
        visibility_pct=25,
        domain_rating=None,
        is_beginner=False,
        high_authority=False,
        urgent_check_ids=set(),
        blocked_llm_count=0,
        blocked_llm_names=[],
        ugc_notes=[],
        ugc_from_citations=True,
        citation_sources=[],
    )
    assert any("2 fuentes citadas" in n for n in notes)
