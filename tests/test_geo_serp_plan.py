"""Plan de SERP de la auditoría GEO: cuatro fijas, directorios solo B2B, cache."""
from __future__ import annotations

from app.dashboard import dataforseo_client as dfs
from app.dashboard import geo_recommendations as geo


def setup_function() -> None:
    with geo._GEO_EXT_LOCK:
        geo._GEO_EXT_CACHE.clear()


def test_company_gets_four_serps_only():
    rows = geo.geo_serp_queries('"acme"', include_vendor_directories=False)
    keys = [key for key, _, _ in rows]
    queries = " ".join(q for _, q, _ in rows)
    assert keys == ["serp_reddit", "serp_youtube", "serp_wikipedia", "serp_linkedin"]
    assert "clutch.co" not in queries
    assert "facebook.com" not in queries
    assert "agencyspotter.com" not in queries


def test_agency_adds_clutch_g2_designrush():
    rows = geo.geo_serp_queries('"acme"', include_vendor_directories=True)
    keys = [key for key, _, _ in rows]
    assert keys[:4] == ["serp_reddit", "serp_youtube", "serp_wikipedia", "serp_linkedin"]
    assert keys[4:] == ["serp_clutch", "serp_g2", "serp_designrush"]


def test_serp_and_referring_domains_reuse_cache(monkeypatch):
    calls = {"serp": 0, "ref": 0}

    def fake_serp(*_a, **_k):
        calls["serp"] += 1
        return {"items": []}

    def fake_ref(*_a, **_k):
        calls["ref"] += 1
        return [{"domain": "wikipedia.org"}]

    monkeypatch.setattr(dfs, "serp_google_organic", fake_serp)
    monkeypatch.setattr(dfs, "fetch_referring_domains", fake_ref)

    assert geo._serp_cached("site:reddit.com acme", 2724, "es", 10) == {"items": []}
    assert geo._serp_cached("site:reddit.com acme", 2724, "es", 10) == {"items": []}
    assert geo._referring_domains_cached("acme.com", 400)[0]["domain"] == "wikipedia.org"
    assert geo._referring_domains_cached("acme.com", 400)[0]["domain"] == "wikipedia.org"
    assert calls == {"serp": 1, "ref": 1}
