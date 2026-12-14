"""Autopilot: prioridad, pipeline operador→cliente, tokens."""
from types import SimpleNamespace

from app.dashboard.autopilot.config import PRIORITY_BY_TYPE, priority_rank_for
from app.dashboard.autopilot.detect import collect_raw_candidates, sort_candidates
from app.dashboard.autopilot.client_mail import issue_client_token, verify_client_token
from app.dashboard.autopilot.fingerprint import project_fingerprint
from app.dashboard.autopilot.scoring import score_project


def test_priority_order_matches_plan():
    assert PRIORITY_BY_TYPE["third_party_listing"] == 1
    assert PRIORITY_BY_TYPE["authority_fix"] == 2
    assert PRIORITY_BY_TYPE["entity_fix"] == 3
    assert PRIORITY_BY_TYPE["ugc_comment"] == 4
    assert PRIORITY_BY_TYPE["social_text"] == 5
    assert PRIORITY_BY_TYPE["external_content"] == 6
    assert PRIORITY_BY_TYPE["technical_fix"] == 7
    assert PRIORITY_BY_TYPE["faq_block"] == 8
    assert PRIORITY_BY_TYPE["content_refresh"] == 9
    assert PRIORITY_BY_TYPE["new_page"] == 10
    assert PRIORITY_BY_TYPE["own_data"] == 11


def test_sort_candidates_priority_then_score():
    a = {"type": "new_page", "priority_rank": 10, "score": 9.0, "fingerprint": "a"}
    b = {"type": "third_party_listing", "priority_rank": 1, "score": 0.1, "fingerprint": "b"}
    c = {"type": "third_party_listing", "priority_rank": 1, "score": 2.0, "fingerprint": "c"}
    ordered = sort_candidates([a, b, c])
    assert [x["fingerprint"] for x in ordered] == ["c", "b", "a"]


def test_collect_includes_priority_types():
    raw = collect_raw_candidates(
        brand_url="https://acme.com",
        brand_names=["Acme"],
        geo_cache={
            "checks": [
                {"id": "llms_txt", "title": "llms", "status": "fail", "summary": "falta"},
            ]
        },
        competitors=[{"name": "Rival", "visibility_pct": 40}],
        competitors_by_prompt={},
        brand_visibility_by_prompt={"p1": 5.0},
        prompt_labels={"p1": "qué es un crm para pymes"},
        providers=["chatgpt"],
        directory_items=[
            {"host": "g2.com", "name": "G2", "url": "https://g2.com/x", "cites": 4, "listed": False}
        ],
        visibility_history=[10, 10, 10],
        credibility_items=[{"id": "about", "title": "Sobre nosotros", "ok": False}],
        ideas=[
            {
                "title": "Mejores CRM",
                "keyword": "mejores crm",
                "type": "Gap",
                "content_priority": 8,
                "content_priority_label": "Listas de mejores o ranking",
            }
        ],
        own_data_rows=[
            {
                "id": "od1",
                "title": "Estudio propio",
                "why": "cifras",
                "needs": ["N clientes"],
                "content_priority": 1,
                "content_kind": "original_metrics",
            }
        ],
        ugc_rows=[
            {
                "id": "u1",
                "channel": "reddit",
                "url": "https://reddit.com/r/crm/comments/1",
                "title": "Qué CRM usan",
                "comment": "Un dato útil.",
            }
        ],
        social_rows=[
            {
                "id": "linkedin_post",
                "channel": "linkedin",
                "title": "Post LinkedIn CRM",
                "why": "Texto externo",
                "angle": "dato + pregunta",
            }
        ],
        country="Uruguay",
    )
    types = {c["type"] for c in raw}
    assert "third_party_listing" in types
    assert "technical_fix" in types
    assert "authority_fix" in types
    assert "new_page" in types
    assert "own_data" in types
    assert "external_content" in types
    assert "ugc_comment" in types
    assert "social_text" in types
    assert "faq_block" in types
    for c in raw:
        assert c.get("priority_rank") == priority_rank_for(c["type"])


def test_client_token_roundtrip():
    project = SimpleNamespace(
        client_token_hash=None,
        client_token_expires_at=None,
    )

    class FakeDb:
        def commit(self):
            return None

    # issue_client_token needs SQLAlchemy-ish object; simulate hash manually
    from datetime import datetime, timedelta, timezone
    import hashlib

    token = "test-token-value"
    project.client_token_hash = hashlib.sha256(token.encode()).hexdigest()
    project.client_token_expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    assert verify_client_token(project, token)
    assert not verify_client_token(project, "wrong")


def test_score_still_works_for_new_types():
    out = score_project(
        project_type="authority_fix",
        intention=2.0,
        gap=0.7,
        reach=0.9,
        confidence=0.75,
    )
    assert out["score"] > 0
    assert project_fingerprint("faq_block", target="acme.com", prompt_ids=["1"])
