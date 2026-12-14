"""Google Maps profile analysis (DataForSEO my_business_info)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dashboard import gmb_profile as gmb
from app.database import get_db


def _item(**overrides):
    base = {
        "type": "google_business_info",
        "rank_absolute": 1,
        "title": "RustyBrick, Inc.",
        "description": "Software for businesses.",
        "category": "Software company",
        "additional_categories": ["Website designer"],
        "address": "250 W Nyack Rd #200, West Nyack, NY 10994",
        "place_id": "ChIJP0warDDowokRfvXMkBqL5Cg",
        "phone": "+1877-467-8789",
        "url": "https://www.rustybrick.com/",
        "domain": "www.rustybrick.com",
        "logo": "https://example.com/logo.jpg",
        "main_image": "https://example.com/cover.jpg",
        "total_photos": 35,
        "is_claimed": True,
        "rating": {"value": 4.7, "votes_count": 49},
        "rating_distribution": {"1": 2, "2": 0, "3": 2, "4": 4, "5": 41},
        "work_time": {
            "work_hours": {
                "current_status": "opened",
                "timetable": {"monday": [{"open": {"hour": 8, "minute": 30}}]},
            }
        },
        "attributes": {"available_attributes": {"planning": ["requires_appointments"]}},
        "place_topics": {"SEO": 4},
        "people_also_search": [{"title": "Mosaic Design Group", "rating": {"value": 5, "votes_count": 2}}],
    }
    base.update(overrides)
    return base


def test_pick_item_prefers_matching_domain():
    items = [
        _item(title="Other Shop", domain="other.com", url="https://other.com", rank_absolute=1),
        _item(title="RustyBrick", domain="rustybrick.com", rank_absolute=2),
    ]
    picked, reason = gmb.pick_item(items, brand_domain="rustybrick.com", names=["RustyBrick"])
    assert picked["domain"] == "rustybrick.com"
    assert reason == "domain"


def test_pick_item_rejects_similar_wrong_brand():
    items = [
        _item(title="Createk Uruguay", domain="createk.uy", url="https://createk.uy", rank_absolute=1),
        _item(title="VK Truck Ltda", domain="vktruck.com", rank_absolute=2),
    ]
    picked, reason = gmb.pick_item(items, brand_domain="crecerank.com", names=["CreceRank", "Crece Rank"])
    assert picked is None
    assert reason == ""


def test_pick_item_prefers_crecerank_over_createk():
    items = [
        _item(title="Createk Uruguay", domain="createk.uy", url="https://createk.uy", rank_absolute=1),
        _item(title="CreceRank", domain="crecerank.com", url="https://crecerank.com", rank_absolute=2),
    ]
    picked, reason = gmb.pick_item(items, brand_domain="crecerank.com", names=["CreceRank"])
    assert picked["title"] == "CreceRank"
    assert reason == "domain"


def test_pick_item_falls_back_to_title():
    items = [
        _item(title="RustyBrick", domain="maps-cdn.example", url="https://maps-cdn.example", rank_absolute=1),
        _item(title="Unrelated", domain="unrelated.com", rank_absolute=2),
    ]
    picked, reason = gmb.pick_item(items, brand_domain="rustybrick.com", names=["RustyBrick"])
    assert picked["title"] == "RustyBrick"
    assert reason == "title"


def test_completeness_full_profile_scores_100():
    out = gmb.completeness_from_item(_item())
    assert out["score"] == 100
    assert out["done"] == 9
    assert all(c["ok"] for c in out["checks"])


def test_completeness_empty_profile():
    out = gmb.completeness_from_item({
        "is_claimed": False,
        "total_photos": 0,
        "work_time": {"work_hours": {"timetable": {"monday": None}}},
    })
    assert out["score"] == 0
    assert out["done"] == 0


def test_recommendations_cover_gaps_and_reputation():
    recs = gmb.recommendations_from_item(
        {
            "is_claimed": False,
            "total_photos": 2,
            "rating": {"value": 3.2, "votes_count": 12},
            "rating_distribution": {"1": 6, "2": 2, "3": 1, "4": 1, "5": 2},
            "domain": "otro.com",
            "work_time": {"work_hours": {"current_status": "temporarily_closed"}},
        },
        brand_domain="marca.com",
        match_reason="title",
    )
    ids = [r["id"] for r in recs]
    assert "unclaimed" in ids
    assert "temporarily_closed" in ids
    assert "few_photos" in ids
    assert "low_rating" in ids
    assert "negative_reviews" in ids
    assert "domain_mismatch" in ids
    assert "no_reviews" not in ids
    assert "publish_content" in ids
    assert "upload_videos" in ids
    assert "keywords_copy" in ids
    assert "ask_reviews" in ids


def test_search_keyword_uses_official_name_then_override():
    brand = SimpleNamespace(official_name="Acme Dental", variations=[], url="https://acme.com")
    assert gmb.search_keyword_for_brand(brand) == "Acme Dental"
    assert gmb.search_keyword_for_brand(brand, "place_id:ChIJ123") == "place_id:ChIJ123"


def test_search_keyword_falls_back_to_domain():
    brand = SimpleNamespace(official_name="", variations=[], url="https://www.acme.com/es")
    assert gmb.search_keyword_for_brand(brand) == "acme.com"


def test_analyze_brand_builds_profile(monkeypatch):
    brand = SimpleNamespace(
        id="brand-1",
        official_name="RustyBrick",
        url="https://rustybrick.com",
        country_iso="US",
        variations=[],
    )
    payload = {
        "status_code": 20000,
        "cost": 0.0054,
        "tasks": [
            {
                "status_code": 20000,
                "cost": 0.0054,
                "result": [
                    {
                        "check_url": "https://www.google.com/maps?cid=1",
                        "location_code": 2840,
                        "language_code": "en",
                        "items": [_item()],
                    }
                ],
            }
        ],
    }
    monkeypatch.setattr(gmb, "places_configured", lambda: False)
    monkeypatch.setattr(gmb.dfs, "configured", lambda: True)
    monkeypatch.setattr(gmb.dfs, "_post_json", lambda *a, **k: payload)
    out = gmb.analyze_brand(brand)
    assert out["found"] is True
    assert out["keyword"] == "RustyBrick"
    assert out["profile"]["votes_count"] == 49
    assert out["profile"]["total_photos"] == 35
    assert out["profile"]["is_claimed"] is True
    assert out["profile"]["completeness"]["score"] == 100
    assert out["profile"]["maps_url"].startswith("https://www.google.com/maps")
    assert "placeid=ChIJP0warDDowokRfvXMkBqL5Cg" in (out["profile"]["review_url"] or "")
    assert out["cost_usd"] == 0.0054


def test_analyze_brand_returns_not_found_when_empty(monkeypatch):
    brand = SimpleNamespace(id="b", official_name="Ghost", url="https://ghost.test", country_iso="UY", variations=[])
    payload = {
        "status_code": 20000,
        "tasks": [{"status_code": 40102, "status_message": "No Search Results.", "result": None}],
    }
    monkeypatch.setattr(gmb, "places_configured", lambda: False)
    monkeypatch.setattr(gmb.dfs, "configured", lambda: True)
    monkeypatch.setattr(gmb.dfs, "_post_json", lambda *a, **k: payload)
    out = gmb.analyze_brand(brand)
    assert out["found"] is False
    assert out["profile"] is None
    assert out["recommendations"][0]["id"] == "no_listing"


def test_search_queries_include_spaced_name_and_domain():
    brand = SimpleNamespace(official_name="CreceRank", variations=[], url="https://crecerank.com", country_iso="UY")
    queries = gmb.search_queries_for_brand(brand)
    assert "CreceRank" in queries
    assert "Crece Rank" in queries
    assert "crecerank.com" in queries
    assert any("Uruguay" in q for q in queries)


def test_place_to_item_maps_places_payload():
    place = {
        "id": "places/ChIJ123",
        "displayName": {"text": "CreceRank"},
        "formattedAddress": "Montevideo",
        "websiteUri": "https://crecerank.com",
        "rating": 5,
        "userRatingCount": 3,
        "businessStatus": "OPERATIONAL",
        "primaryTypeDisplayName": {"text": "Software company"},
        "photos": [{}, {}],
        "regularOpeningHours": {
            "periods": [{"open": {"day": 1, "hour": 9, "minute": 0}, "close": {"day": 1, "hour": 18, "minute": 0}}]
        },
    }
    item = gmb.place_to_item(place)
    assert item["place_id"] == "ChIJ123"
    assert item["title"] == "CreceRank"
    assert item["domain"] == "crecerank.com"
    assert item["total_photos"] == 2
    assert item["photos_is_sample"] is True
    assert item["is_claimed"] is None
    assert item["rating"]["votes_count"] == 3
    assert gmb._has_hours(item) is True


def test_analyze_brand_uses_places_when_dfs_has_no_results(monkeypatch):
    brand = SimpleNamespace(
        id="brand-1",
        official_name="CreceRank",
        url="https://crecerank.com",
        country_iso="UY",
        variations=[],
    )
    place = {
        "id": "places/ChIJabc",
        "displayName": {"text": "CreceRank"},
        "websiteUri": "https://crecerank.com",
        "formattedAddress": "Montevideo, Uruguay",
        "rating": 4.9,
        "userRatingCount": 8,
    }
    empty_dfs = {
        "status_code": 20000,
        "cost": 0.0,
        "tasks": [{"status_code": 40102, "status_message": "No Search Results.", "result": None}],
    }
    monkeypatch.setattr(gmb, "places_configured", lambda: True)
    monkeypatch.setattr(gmb, "places_search_text", lambda *a, **k: [place])
    monkeypatch.setattr(gmb, "places_details", lambda *a, **k: place)
    monkeypatch.setattr(gmb.dfs, "configured", lambda: True)
    monkeypatch.setattr(gmb.dfs, "_post_json", lambda *a, **k: empty_dfs)
    out = gmb.analyze_brand(brand)
    assert out["found"] is True
    assert out["source"] == "places"
    assert out["profile"]["title"] == "CreceRank"
    assert out["profile"]["votes_count"] == 8
    assert out["profile"]["is_claimed"] is None


def test_analyze_route_returns_profile():
    from app.auth.routes import get_current_user, get_real_actor_user
    from app.dashboard.gmb_profile_routes import router

    admin = SimpleNamespace(id="admin", email="a@b.com", plan="admin")
    brand = SimpleNamespace(
        id="brand-1",
        official_name="RustyBrick",
        url="https://rustybrick.com",
        country_iso="US",
        variations=[],
    )
    app = FastAPI()
    app.include_router(router, prefix="/auth")
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[get_real_actor_user] = lambda: admin

    with patch("app.dashboard.gmb_profile_routes.is_platform_admin", return_value=True), patch(
        "app.dashboard.gmb_profile_routes.ensure_brand_accessible", return_value=brand
    ), patch(
        "app.dashboard.gmb_profile_routes.gmb.analyze_brand",
        return_value={"brand_id": "brand-1", "profile": {"title": "RustyBrick", "votes_count": 49}},
    ):
        r = TestClient(app).post(
            "/auth/admin/testing/google-maps/analyze",
            json={"brand_id": "brand-1"},
        )
    assert r.status_code == 200
    assert r.json()["profile"]["votes_count"] == 49


def test_without_excluded_skips_rejected_place():
    items = [
        _item(title="Createk Uruguay", place_id="ChIJ-wrong", domain="createk.uy"),
        _item(title="CreceRank", place_id="ChIJ-ok", domain="crecerank.com"),
    ]
    kept = gmb._without_excluded(items, ["ChIJ-wrong"])
    assert [it["place_id"] for it in kept] == ["ChIJ-ok"]


def test_load_and_save_profile_cache():
    brand = SimpleNamespace(id="b1", gmb_profile_cache=None)
    db = MagicMock()
    saved = gmb.save_profile_cache(
        db,
        brand,
        result={"found": True, "profile": {"title": "CreceRank"}},
        excluded_place_ids=["ChIJ-wrong"],
    )
    assert saved["excluded_place_ids"] == ["ChIJ-wrong"]
    assert brand.gmb_profile_cache["result"]["profile"]["title"] == "CreceRank"
    db.commit.assert_called_once()
    loaded = gmb.load_profile_cache(brand)
    assert loaded["excluded_place_ids"] == ["ChIJ-wrong"]


def test_analyze_brand_skips_excluded_place(monkeypatch):
    brand = SimpleNamespace(
        id="brand-1",
        official_name="CreceRank",
        url="https://crecerank.com",
        country_iso="UY",
        variations=[],
    )
    wrong = {
        "id": "places/ChIJ-wrong",
        "displayName": {"text": "CreceRank Oficina"},
        "websiteUri": "https://crecerank.com",
    }
    right = {
        "id": "places/ChIJ-ok",
        "displayName": {"text": "CreceRank"},
        "websiteUri": "https://crecerank.com",
        "rating": 5,
        "userRatingCount": 3,
    }
    monkeypatch.setattr(gmb, "places_configured", lambda: True)
    monkeypatch.setattr(gmb, "places_search_text", lambda *a, **k: [wrong, right])
    monkeypatch.setattr(gmb, "places_details", lambda *a, **k: right)
    monkeypatch.setattr(gmb.dfs, "configured", lambda: False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    out = gmb.analyze_brand(brand, exclude_place_ids=["ChIJ-wrong"])
    assert out["found"] is True
    assert out["profile"]["place_id"] == "ChIJ-ok"


def test_latest_and_reject_routes_persist_cache():
    from app.auth.routes import get_current_user, get_real_actor_user
    from app.dashboard.gmb_profile_routes import router

    admin = SimpleNamespace(id="admin", email="a@b.com", plan="admin")
    brand = SimpleNamespace(
        id="brand-1",
        official_name="RustyBrick",
        url="https://rustybrick.com",
        country_iso="US",
        variations=[],
        gmb_profile_cache={
            "result": {"found": True, "profile": {"title": "RustyBrick", "place_id": "ChIJ123", "votes_count": 49}},
            "excluded_place_ids": [],
            "updated_at": "2026-01-01T00:00:00Z",
        },
    )
    app = FastAPI()
    app.include_router(router, prefix="/auth")
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[get_real_actor_user] = lambda: admin

    with patch("app.dashboard.gmb_profile_routes.is_platform_admin", return_value=True), patch(
        "app.dashboard.gmb_profile_routes.ensure_brand_accessible", return_value=brand
    ):
        latest = TestClient(app).get("/auth/admin/testing/google-maps/latest?brand_id=brand-1")
    assert latest.status_code == 200
    assert latest.json()["result"]["profile"]["title"] == "RustyBrick"

    with patch("app.dashboard.gmb_profile_routes.is_platform_admin", return_value=True), patch(
        "app.dashboard.gmb_profile_routes.ensure_brand_accessible", return_value=brand
    ), patch(
        "app.dashboard.gmb_profile_routes.gmb.analyze_brand",
        return_value={"found": False, "profile": None, "recommendations": [{"id": "no_listing"}]},
    ) as analyze:
        rejected = TestClient(app).post(
            "/auth/admin/testing/google-maps/reject",
            json={"brand_id": "brand-1", "place_id": "ChIJ123"},
        )
    assert rejected.status_code == 200
    assert analyze.call_args.kwargs["exclude_place_ids"] == ["ChIJ123"]


def test_reviews_from_places_payload():
    details = {
        "reviews": [
            {"rating": 5, "text": {"text": "Muy buen servicio"}, "authorAttribution": {"displayName": "Ana"}},
            {"rating": 2, "originalText": {"text": "Caro y lento"}},
            {"rating": 4, "text": {"text": ""}},
        ]
    }
    rows = gmb.reviews_from_places(details)
    assert [r["text"] for r in rows] == ["Muy buen servicio", "Caro y lento"]
    assert rows[0]["author"] == "Ana"


def test_heuristic_review_sentiment_splits_sides():
    reviews = [
        {"rating": 5, "text": "Excelente atención y muy rápido el envío."},
        {"rating": 1, "text": "Tardaron una semana y nadie contestó el teléfono."},
    ]
    out = gmb.heuristic_review_sentiment(reviews, language_code="es")
    assert "Excelente atención" in out["positive"]
    assert "Tardaron una semana" in out["negative"]
    assert out["source"] == "heuristic"


def test_summarize_uses_heuristic_without_openai(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    out = gmb.summarize_review_sentiment(
        [{"rating": 5, "text": "Rápidos y claros."}],
        brand_name="CreceRank",
        language_code="es",
    )
    assert out["source"] == "heuristic"
    assert "Rápidos" in out["positive"]
    assert out["negative"] == ""


def test_analyze_brand_summarizes_review_sentiment(monkeypatch):
    brand = SimpleNamespace(
        id="brand-1",
        official_name="CreceRank",
        url="https://crecerank.com",
        country_iso="UY",
        variations=[],
    )
    place = {
        "id": "places/ChIJabc",
        "displayName": {"text": "CreceRank"},
        "websiteUri": "https://crecerank.com",
        "formattedAddress": "Montevideo, Uruguay",
        "rating": 4.6,
        "userRatingCount": 12,
        "reviews": [
            {"rating": 5, "text": {"text": "Claro y fácil de usar."}},
            {"rating": 1, "text": {"text": "El soporte tarda demasiado."}},
        ],
    }
    monkeypatch.setattr(gmb, "places_configured", lambda: True)
    monkeypatch.setattr(gmb, "places_search_text", lambda *a, **k: [place])
    monkeypatch.setattr(gmb, "places_details", lambda *a, **k: place)
    monkeypatch.setattr(gmb.dfs, "configured", lambda: False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    out = gmb.analyze_brand(brand)
    sent = out["profile"]["sentiment"]
    assert sent["source"] == "heuristic"
    assert "fácil" in sent["positive"]
    assert "soporte" in sent["negative"]
