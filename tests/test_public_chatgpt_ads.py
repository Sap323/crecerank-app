from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response

from app.database import get_db
from app.public_chatgpt_ads import public_ad_payload, public_country, router
from app.dashboard.chatgpt_ad_categories import category_label
from app.security_headers import (
    apply_security_headers,
    is_indexable_ad_library_path,
    is_public_ad_library_path,
)


def _client(monkeypatch) -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/public")
    app.dependency_overrides[get_db] = lambda: None

    monkeypatch.setattr(
        "app.public_chatgpt_ads.ad_library_catalog.list_ads",
        lambda db, **kwargs: {
            "total": 1,
            "ads": [
                {
                    "id": "ad-1",
                    "fingerprint": "secret-fingerprint",
                    "title": "Hotel en Cancún",
                    "body": "Reservá hoy",
                    "category": "hoteles",
                    "dest_url_normalized": "https://booking.com/cancun",
                    "dest_url_raw_sample": "https://booking.com/cancun?olref=abc",
                    "image_asset_id": "img-1",
                    "countries": ["MX"],
                    "first_seen_at": "2026-08-16T13:00:00+00:00",
                    "last_seen_at": "2026-08-16T13:00:00+00:00",
                    "impressions_total": 4,
                    "preview_prompt_text": "mejor hotel en cancun",
                    "advertiser": {"name": "Booking.com", "domain": "booking.com"},
                }
            ],
        },
    )
    monkeypatch.setattr(
        "app.public_chatgpt_ads.ad_library_catalog.library_facets",
        lambda db, country="": {
            "categories": ["hoteles"],
            "countries": ["MX"],
            "blocks": ["consumo"],
            "advertisers": [{"id": "adv-1", "name": "Booking.com", "domain": "booking.com"}],
            "stats": {"ads": 1, "advertisers": 1, "categories": 1, "fill_rate_pct": 80, "searches": 10, "searches_with_ads": 8},
        },
    )
    monkeypatch.setattr(
        "app.public_chatgpt_ads.ad_library_catalog.get_ad_detail",
        lambda db, ad_id: {
            "id": "ad-1",
            "fingerprint": "secret-fingerprint",
            "title": "Hotel en Cancún",
            "body": "Reservá hoy",
            "category": "hoteles",
            "dest_url_normalized": "https://booking.com/cancun",
            "image_asset_id": "img-1",
            "countries": ["MX"],
            "first_seen_at": "2026-08-16T13:00:00+00:00",
            "last_seen_at": "2026-08-16T13:00:00+00:00",
            "impressions_total": 4,
            "advertiser": {"name": "Booking.com", "domain": "booking.com"},
            "prompts": [{"prompt_id": "MX-HOT-01", "prompt_text": "hotel cancun", "countries": ["MX"], "impressions": 1}],
            "impressions": [{
                "id": "imp-1",
                "prompt_id": "MX-HOT-01",
                "prompt_text": "hotel cancun",
                "country": "MX",
                "captured_at": "2026-08-16T13:00:00+00:00",
                "rendered": True,
                "ads_response_index": 1,
                "raw_json": {"secret": True},
            }],
        } if ad_id == "ad-1" else None,
    )
    monkeypatch.setattr(
        "app.public_chatgpt_ads.ad_library_catalog.country_coverage",
        lambda db: [{"country": "UY", "ads": 4, "advertisers": 2}],
    )
    monkeypatch.setattr(
        "app.public_chatgpt_ads.ad_library_catalog.get_asset",
        lambda db, asset_id: SimpleNamespace(
            bytes=b"fake-image",
            mime="image/png",
            sha256="abc123",
        )
        if asset_id == "img-1"
        else None,
    )
    return TestClient(app)


def test_public_payload_omits_internal_fields():
    payload = public_ad_payload(
        {
            "id": "ad-1",
            "fingerprint": "secret",
            "title": "Hotel",
            "body": "Texto",
            "category": "hoteles",
            "dest_url_normalized": "https://example.com",
            "dest_url_raw_sample": "https://example.com?olref=1",
            "image_asset_id": "img-1",
            "countries": ["MX"],
            "impressions_total": 2,
            "preview_prompt_text": "hotel cancun",
            "advertiser": {"name": "Hotel Co", "domain": "hotel.co"},
        }
    )
    assert payload["dest_url"] == "https://example.com"
    assert payload["advertiser_name"] == "Hotel Co"
    assert payload["category_label"] == "Hoteles"
    assert "fingerprint" not in payload
    assert "dest_url_raw_sample" not in payload
    assert "advertiser" not in payload


def test_public_labels_are_human_readable():
    assert category_label("viajes") == "Agencia de viajes"
    assert category_label("comida_domicilio") == "Comida a domicilio"
    assert public_country("MX") == {
        "code": "MX",
        "name": "México",
        "flag": "🇲🇽",
        "label": "🇲🇽 México",
    }
    assert public_country("ES")["name"] == "España"


def test_public_gallery_is_html(monkeypatch):
    response = _client(monkeypatch).get("/public/chatgpt-ads")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Biblioteca de anuncios de ChatGPT" in response.text
    assert response.headers.get("x-robots-tag") == "noindex"
    assert 'href="https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais/uruguay/"' in response.text
    assert 'content="noindex"' in response.text
    assert "[hidden] { display: none !important; }" in response.text
    assert "grid-column: 1 / -1" in response.text
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in response.text
    assert "function attachPanel(card)" in response.text
    assert "Ver más" in response.text
    assert "h3>Impresiones" not in response.text
    assert "prompt_id" not in response.text
    assert "overflow: hidden" in response.text
    assert "els.modal.classList.remove(\"is-open\")" in response.text


def test_public_ads_json_is_sanitized(monkeypatch):
    response = _client(monkeypatch).get("/public/chatgpt-ads/ads")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    ad = body["ads"][0]
    assert ad["title"] == "Hotel en Cancún"
    assert ad["dest_url"] == "https://booking.com/cancun"
    assert ad["category_label"] == "Hoteles"
    assert "fingerprint" not in ad
    assert "raw_json" not in ad


def test_public_facets_include_fill_rate(monkeypatch):
    response = _client(monkeypatch).get("/public/chatgpt-ads/facets")
    assert response.json() == {
        "categories": [{"id": "hoteles", "label": "Hoteles"}],
        "countries": [{"code": "MX", "name": "México", "flag": "🇲🇽", "label": "🇲🇽 México"}],
        "stats": {
            "ads": 1,
            "advertisers": 1,
            "categories": 1,
            "searches": 10,
            "searches_with_ads": 8,
            "fill_rate_pct": 80,
        },
    }


def test_public_ad_detail_omits_raw_json(monkeypatch):
    response = _client(monkeypatch).get("/public/chatgpt-ads/ads/ad-1")
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Hotel en Cancún"
    assert body["prompts"][0]["prompt_text"] == "hotel cancun"
    assert body["impressions"][0]["rendered"] is True
    assert "raw_json" not in body["impressions"][0]
    assert "fingerprint" not in body
    missing = _client(monkeypatch).get("/public/chatgpt-ads/ads/missing")
    assert missing.status_code == 404


def test_public_asset_is_cacheable(monkeypatch):
    response = _client(monkeypatch).get("/public/chatgpt-ads/asset/img-1")
    assert response.status_code == 200
    assert response.content == b"fake-image"
    assert "public" in response.headers["cache-control"]
    missing = _client(monkeypatch).get("/public/chatgpt-ads/asset/missing")
    assert missing.status_code == 404


def test_wordpress_can_iframe_public_gallery():
    assert is_public_ad_library_path("/public/chatgpt-ads")
    assert is_public_ad_library_path("/public/chatgpt-ads/ads")
    assert not is_public_ad_library_path("/auth/admin/testing/ad-library/ads")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/public/chatgpt-ads",
        "raw_path": b"/public/chatgpt-ads",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 123),
        "server": ("test", 80),
    }
    request = Request(scope)
    response = Response("ok")
    apply_security_headers(response, request, production=True)
    assert "X-Frame-Options" not in response.headers
    assert "https://crecerank.com" in response.headers["content-security-policy"]
    assert "frame-ancestors" in response.headers["content-security-policy"]
    assert response.headers["x-robots-tag"] == "noindex"
    assert is_indexable_ad_library_path("/public/chatgpt-ads/pais/uruguay")
    assert not is_indexable_ad_library_path("/public/chatgpt-ads")

    country_scope = dict(scope, path="/public/chatgpt-ads/pais/uruguay", raw_path=b"/public/chatgpt-ads/pais/uruguay")
    country = Response("ok")
    apply_security_headers(country, Request(country_scope), production=True)
    assert country.headers["x-robots-tag"] == "index, follow"

    missing_scope = dict(scope, path="/public/chatgpt-ads/pais/uruguay", raw_path=b"/public/chatgpt-ads/pais/uruguay")
    missing_country = Response("missing", status_code=404)
    apply_security_headers(missing_country, Request(missing_scope), production=True)
    assert missing_country.headers["x-robots-tag"] == "noindex, nofollow"

    other = Response("ok")
    other_scope = dict(scope, path="/auth/login", raw_path=b"/auth/login")
    apply_security_headers(other, Request(other_scope), production=True)
    assert other.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in other.headers["content-security-policy"]


def test_each_country_has_its_own_url_title_and_keywords(monkeypatch):
    response = _client(monkeypatch).get("/public/chatgpt-ads/pais/uruguay")
    assert response.status_code == 200
    assert response.headers["x-robots-tag"] == "index, follow"
    html = response.text
    assert "<title>Anuncios en ChatGPT Uruguay | CreceRank</title>" in html
    assert 'rel="canonical" href="https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais/uruguay/"' in html
    assert "anuncios en chatgpt uruguay" in html
    assert "chatgpt ads en uruguay" in html
    assert "biblioteca de anuncios de chatgpt" in html
    assert "publicidad chatgpt uruguay" in html
    assert "También cubre los ChatGPT Ads" not in html
    assert "<h1>Biblioteca de anuncios de ChatGPT en Uruguay</h1>" in html
    assert "¿Qué puedes ver de cada anuncio en Uruguay?" in html
    assert "podés" not in html
    assert "Booking.com" in html
    assert "FAQPage" in html
    assert 'data-seo="1"' in html
    assert 'data-country="UY"' in html

    mexico = _client(monkeypatch).get("/public/chatgpt-ads/pais/mexico")
    assert mexico.status_code == 200
    assert "<title>Anuncios en ChatGPT México | CreceRank</title>" in mexico.text
    assert mexico.text != html

    united_states = _client(monkeypatch).get("/public/chatgpt-ads/pais/estados-unidos")
    assert "Anuncios en ChatGPT Estados Unidos | CreceRank" in united_states.text
    assert "anuncios en chatgpt estados unidos" in united_states.text
    assert "publicidad chatgpt estados unidos" in united_states.text
    brasil = _client(monkeypatch).get("/public/chatgpt-ads/pais/brasil")
    assert "Anuncios en ChatGPT Brasil | CreceRank" in brasil.text
    assert "Anúncios" not in brasil.text

    missing = _client(monkeypatch).get("/public/chatgpt-ads/pais/narnia")
    assert missing.status_code == 404


def test_country_index_and_sitemap_list_every_country(monkeypatch):
    index = _client(monkeypatch).get("/public/chatgpt-ads/paises")
    assert index.status_code == 200
    assert index.headers["x-robots-tag"] == "index, follow"
    assert "Biblioteca de anuncios de ChatGPT | CreceRank" in index.text
    assert 'href="https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais/uruguay/"' in index.text
    assert "4 anuncios · 2 marcas" in index.text
    assert "biblioteca de anuncios de chatgpt" in index.text

    sitemap = _client(monkeypatch).get("/public/chatgpt-ads/sitemap.xml")
    assert sitemap.status_code == 200
    assert "https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais/uruguay/" in sitemap.text
    assert "https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais/espana/" in sitemap.text
    assert "https://crecerank.com/biblioteca-de-anuncios-de-chatgpt/pais/" in sitemap.text
