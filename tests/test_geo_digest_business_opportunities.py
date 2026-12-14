"""Oportunidades de negocio: frecuencia, evidencia con URL y serialización digest."""
from __future__ import annotations

from types import SimpleNamespace

from app.dashboard import geo_digest_business_opportunities as opp
from app.dashboard import geo_digest_service as svc


def test_compute_relevance_frequency_ranking():
    high = opp.compute_relevance(18, 0.90, ["google", "reddit"])
    low = opp.compute_relevance(1, 0.05, ["google"])
    assert high >= 90
    assert low <= 35
    assert high > low


def test_compute_relevance_single_capped():
    # Even high share with a single mention stays capped.
    assert opp.compute_relevance(1, 1.0, ["google"]) <= 35


def test_compute_relevance_multi_channel_boost():
    one = opp.compute_relevance(5, 0.5, ["google"])
    multi = opp.compute_relevance(5, 0.5, ["google", "reddit", "youtube"])
    assert multi == min(100, one + 10)


def test_looks_like_complaint_rating_and_language():
    assert opp.looks_like_complaint("Great product", rating=3.0)
    assert opp.looks_like_complaint("wish they offered night support")
    assert opp.looks_like_complaint("ojalá respondieran más rápido")
    assert not opp.looks_like_complaint("Excellent service always", rating=5.0)


def test_cluster_es_en_same_theme_and_discards_without_url():
    signals = [
        {
            "channel": "google",
            "competitor_name": "Rival",
            "competitor_domain": "rival.com",
            "quote": "Support is too slow to reply",
            "url": "https://maps.google.com/?q=rival",
            "rating": 3.0,
            "language": "en",
        },
        {
            "channel": "reddit",
            "competitor_name": "Rival",
            "competitor_domain": "rival.com",
            "quote": "El soporte tardan mucho en responder",
            "url": "https://reddit.com/r/x/comments/1",
            "rating": None,
            "language": "es",
        },
        {
            "channel": "google",
            "competitor_name": "Rival",
            "competitor_domain": "rival.com",
            "quote": "too expensive for what you get",
            "url": "https://maps.google.com/?q=rival2",
            "rating": 2.0,
            "language": "en",
        },
        {
            "channel": "linkedin",
            "competitor_name": "Rival",
            "competitor_domain": "rival.com",
            "quote": "wish they had better support",
            "url": "",  # discarded in cluster
            "language": "en",
        },
    ]
    clusters = opp.cluster_signals_heuristic(signals)
    assert clusters
    support = next(c for c in clusters if "soporte" in c["theme"] or "lento" in c["theme"])
    assert support["mention_count"] >= 2
    assert support["relevance"] > opp.compute_relevance(1, 0.1, ["google"])
    assert all(_text_url_ok(s) for s in support["signals"])


def _text_url_ok(s):
    return str(s.get("url") or "").startswith("http")


def test_build_drops_items_without_evidence_url():
    def fake_collect(competitor, **kwargs):
        return (
            [
                {
                    "channel": "google",
                    "competitor_name": competitor["name"],
                    "competitor_domain": competitor["domain"],
                    "quote": "Support is too slow",
                    "url": "https://example.com/review",
                    "rating": 2.0,
                    "language": "en",
                }
            ],
            0.0,
        )

    def fake_synth(clusters, **kwargs):
        return (
            [
                {
                    "id": "opp_bad",
                    "title": "No link",
                    "summary": "x",
                    "competitor_name": "Rival",
                    "competitor_domain": "rival.com",
                    "channel": "google",
                    "relevance": 80,
                    "mention_count": 2,
                    "mention_share": 0.8,
                    "evidence_quote": "slow",
                    "evidence_url": "",  # must drop
                    "justification": {"theme": "soporte lento", "sources": []},
                    "why_it_matters": "x",
                },
                {
                    "id": "opp_good",
                    "title": "Win on support",
                    "summary": "Offer faster support",
                    "competitor_name": "Rival",
                    "competitor_domain": "rival.com",
                    "channel": "google",
                    "relevance": 90,
                    "mention_count": 5,
                    "mention_share": 0.9,
                    "evidence_quote": "too slow",
                    "evidence_url": "https://example.com/review",
                    "justification": {
                        "theme": "soporte lento",
                        "sources": [
                            {
                                "channel": "google",
                                "url": "https://example.com/review",
                                "quote": "too slow",
                                "language": "en",
                            }
                        ],
                    },
                    "why_it_matters": "Repeated complaints",
                },
            ],
            1,
        )

    out = opp.build_business_opportunities(
        brand_name="Acme",
        brand_domain="acme.com",
        brand_visibility=40.0,
        competitors=[{"name": "Rival", "domain": "rival.com", "visibility_pct": 70.0}],
        country_iso="UY",
        english=False,
        collect_fn=fake_collect,
        synthesize_fn=fake_synth,
    )
    assert len(out["items"]) == 1
    assert out["items"][0]["id"] == "opp_good"
    assert out["items"][0]["evidence_url"].startswith("http")
    assert out["cost"]["openai_calls"] == 1


def test_serialize_run_includes_opportunity_kind():
    run = SimpleNamespace(
        id="r1",
        brand_id="b1",
        scan_id=None,
        status="done",
        error_message=None,
        country_iso="UY",
        visibility_pct=55.0,
        step_progress={},
        cost_summary={},
        email_subject=None,
        email_to=None,
        email_sent_at=None,
        email_test_sent_at=None,
        email_log=[],
        sections={
            "business_opportunities": {"count": 1, "meta": {}},
            "ugc": {"items": []},
        },
        created_at=None,
        updated_at=None,
        items=[
            SimpleNamespace(
                id="i1",
                run_id="r1",
                kind=svc.KIND_OPPORTUNITY,
                item_key="opportunity:opp_abc",
                title="Gana con soporte más rápido",
                ok=False,
                payload={
                    "id": "opp_abc",
                    "relevance": 92,
                    "mention_count": 9,
                    "evidence_url": "https://example.com/r",
                    "title": "Gana con soporte más rápido",
                },
                done=False,
                done_at=None,
                dismissed=False,
                include_in_email=True,
                created_at=None,
            )
        ],
    )
    payload = svc.serialize_run(run, with_items=True)
    assert "opportunity" in payload["items"]
    assert len(payload["items"]["opportunity"]) == 1
    assert payload["summary"]["opportunities"] == 1
    assert payload["items"]["opportunity"][0]["payload"]["evidence_url"].startswith("http")


def test_stable_opp_id_deterministic():
    a = opp.stable_opp_id("www.Rival.com", "Soporte lento")
    b = opp.stable_opp_id("rival.com", "soporte lento")
    assert a == b
    assert a.startswith("opp_")
