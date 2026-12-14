"""Search Console se pide en una segunda pantalla, después del permiso ya aprobado de GA4."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.auth.jwt_access import create_access_token
from app.dashboard.ga4_access import clear_ga4_for_brand
from app.dashboard.ga4_routes import router
from app.dashboard.ga4_service import GA4_SCOPE
from app.dashboard.gsc_service import GSC_SCOPE, gsc_scope_granted, pick_gsc_site
from app.database import get_db


def _entry(site: str, level: str = "siteOwner") -> dict:
    return {"siteUrl": site, "permissionLevel": level}


def test_legacy_write_scope_still_counts_as_granted() -> None:
    from app.dashboard.gsc_service import GSC_SCOPE_LEGACY

    assert gsc_scope_granted(GSC_SCOPE)
    assert gsc_scope_granted(GSC_SCOPE_LEGACY)
    assert not gsc_scope_granted(GA4_SCOPE)


def test_search_totals_read_the_web_row(monkeypatch) -> None:
    from app.dashboard.gsc_service import fetch_gsc_search_totals

    seen = {}

    class _Response:
        status_code = 200

        def json(self):
            return {"rows": [{"clicks": 12, "impressions": 3400, "ctr": 0.02, "position": 8.25}]}

    class _Client:
        def __init__(self, timeout):
            seen["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            seen["url"] = url
            seen["body"] = json
            return _Response()

    monkeypatch.setattr("app.dashboard.gsc_service.httpx.Client", _Client)
    totals = fetch_gsc_search_totals("token", "sc-domain:marca.com", "2026-10-21", "2026-11-20")
    assert totals == {"clicks": 12, "impressions": 3400, "ctr": 0.02, "position": 8.25}
    assert "sc-domain%3Amarca.com" in seen["url"]
    assert seen["body"]["type"] == "web"
    assert seen["body"]["startDate"] == "2026-10-21"


def test_search_totals_are_zero_when_search_console_has_no_rows(monkeypatch) -> None:
    from app.dashboard.gsc_service import fetch_gsc_search_totals

    class _Response:
        status_code = 200

        def json(self):
            return {}

    class _Client:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            return _Response()

    monkeypatch.setattr("app.dashboard.gsc_service.httpx.Client", _Client)
    assert fetch_gsc_search_totals("token", "sc-domain:marca.com", "2026-10-21", "2026-11-20")["impressions"] == 0


def test_scope_granted_needs_the_exact_scope() -> None:
    assert gsc_scope_granted(f"openid {GA4_SCOPE} {GSC_SCOPE}") is True
    assert gsc_scope_granted(f"{GA4_SCOPE} {GSC_SCOPE}.readonly") is False
    assert gsc_scope_granted(GA4_SCOPE) is False
    assert gsc_scope_granted(None) is False


def test_pick_prefers_domain_property_over_url_prefix() -> None:
    entries = [
        _entry("https://www.crm-demo.com/"),
        _entry("sc-domain:crm-demo.com"),
        _entry("sc-domain:otramarca.com"),
    ]
    assert pick_gsc_site(entries, "https://crm-demo.com") == "sc-domain:crm-demo.com"


def test_pick_domain_property_covers_subdomain_but_not_lookalike() -> None:
    assert pick_gsc_site([_entry("sc-domain:marca.com")], "https://blog.marca.com/") == "sc-domain:marca.com"
    assert pick_gsc_site([_entry("sc-domain:marca.com")], "https://otramarca.com") is None


def test_pick_url_prefix_prefers_https_and_ignores_www() -> None:
    entries = [_entry("http://marca.com/"), _entry("https://www.marca.com/")]
    assert pick_gsc_site(entries, "marca.com") == "https://www.marca.com/"


def test_pick_skips_unverified_and_other_sites() -> None:
    entries = [_entry("sc-domain:marca.com", "siteUnverifiedUser"), _entry("https://otra.com/")]
    assert pick_gsc_site(entries, "https://marca.com") is None
    assert pick_gsc_site(None, "https://marca.com") is None


def test_disconnect_clears_search_console_site() -> None:
    brand = SimpleNamespace(
        ga4_refresh_token_enc="enc",
        ga4_account_id="1",
        ga4_property_id="2",
        ga4_property_id_target="2",
        gsc_site_url="sc-domain:marca.com",
    )
    clear_ga4_for_brand(MagicMock(), brand)
    assert brand.gsc_site_url is None


def _connect(token_scope: str, gsc_site):
    """Recorre start + callback y devuelve (marca, location final, scope pedido a Google)."""
    user = SimpleNamespace(id="u1", email="owner@example.com", plan="admin")
    brand = SimpleNamespace(
        id="brand-1",
        user_id="u1",
        url="https://marca.com",
        official_name=None,
        ga4_property_id=None,
        ga4_property_id_target=None,
        ga4_account_id=None,
        gsc_site_url="sc-domain:vieja.com",
    )
    db = MagicMock()
    db.query.return_value.filter.return_value.first.side_effect = [brand, user, brand, user]
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret-key-for-sessions-32b")
    app.include_router(router, prefix="/dashboard")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    tokens = [
        {"access_token": "at-ga4", "refresh_token": "rt-ga4", "scope": GA4_SCOPE},
        {"access_token": "at-gsc", "refresh_token": "rt-gsc", "scope": token_scope},
    ]
    with patch("app.auth.routes.get_user_by_id", return_value=user), patch(
        "app.dashboard.ga4_routes.get_active_brand", return_value=brand
    ), patch("app.dashboard.ga4_routes.ga4_oauth_configured", return_value=True), patch(
        "app.dashboard.ga4_routes.exchange_code_for_tokens", side_effect=tokens
    ), patch("app.dashboard.ga4_routes.resolve_ga4_property_on_connect", return_value=("123", "9")), patch(
        "app.dashboard.ga4_routes.store_ga4_refresh_token"
    ), patch("app.dashboard.ga4_routes.resolve_gsc_site_on_connect", return_value=gsc_site) as lookup:
        start = client.post(
            "/dashboard/ga4/oauth/start",
            data={"access_token": create_access_token("u1")},
            follow_redirects=False,
        )
        asked = parse_qs(urlparse(start.headers["location"]).query)
        mid = client.get(
            "/dashboard/ga4/oauth/callback",
            params={"code": "c1", "state": asked["state"][0]},
            follow_redirects=False,
        )
        gsc_asked = parse_qs(urlparse(mid.headers["location"]).query)
        done = client.get(
            "/dashboard/ga4/oauth/callback",
            params={"code": "c2", "state": gsc_asked["state"][0]},
            follow_redirects=False,
        )
    return brand, done.headers.get("location", ""), asked["scope"][0], gsc_asked["scope"][0], lookup


def test_connect_asks_approved_scope_first_then_search_console() -> None:
    brand, location, ga4_scope, gsc_scope, _ = _connect(GSC_SCOPE, "sc-domain:marca.com")
    assert ga4_scope == GA4_SCOPE
    assert gsc_scope == GSC_SCOPE
    assert brand.gsc_site_url == "sc-domain:marca.com"
    assert brand.ga4_property_id == "123"
    assert "ga4=connected" in location and "gsc=connected" in location


def test_connect_without_verified_site_reports_no_site() -> None:
    brand, location, _, _, _ = _connect(GSC_SCOPE, None)
    assert brand.gsc_site_url is None
    assert "gsc=no_site" in location


def test_co_owner_connects_a_brand_owned_by_someone_else() -> None:
    user = SimpleNamespace(id="u1", email="guest@example.com", plan="inicial")
    brand = SimpleNamespace(
        id="brand-1",
        user_id="owner-2",
        url="https://marca.com",
        official_name=None,
        ga4_property_id=None,
        ga4_property_id_target=None,
        ga4_account_id=None,
        gsc_site_url=None,
    )
    db = MagicMock()
    db.query.return_value.filter.return_value.first.side_effect = [brand, user, brand, user]
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret-key-for-sessions-32b")
    app.include_router(router, prefix="/dashboard")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    tokens = [
        {"access_token": "at-ga4", "refresh_token": "rt-ga4", "scope": GA4_SCOPE},
        {"access_token": "at-gsc", "refresh_token": "rt-gsc", "scope": f"{GA4_SCOPE} {GSC_SCOPE}"},
    ]
    with patch("app.auth.routes.get_user_by_id", return_value=user), patch(
        "app.dashboard.ga4_routes.get_active_brand", return_value=brand
    ), patch("app.dashboard.ga4_routes.ga4_oauth_configured", return_value=True), patch(
        "app.dashboard.ga4_routes.exchange_code_for_tokens", side_effect=tokens
    ), patch("app.dashboard.ga4_routes.resolve_ga4_property_on_connect", return_value=("123", "9")), patch(
        "app.dashboard.ga4_routes.store_ga4_refresh_token"
    ), patch("app.dashboard.ga4_routes.resolve_gsc_site_on_connect", return_value="sc-domain:marca.com"), patch(
        "app.dashboard.ga4_access.brand_role_for_user", return_value="co_owner"
    ):
        start = client.post(
            "/dashboard/ga4/oauth/start",
            data={"access_token": create_access_token("u1")},
            follow_redirects=False,
        )
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        mid = client.get(
            "/dashboard/ga4/oauth/callback",
            params={"code": "c1", "state": state},
            follow_redirects=False,
        )
        gsc_state = parse_qs(urlparse(mid.headers["location"]).query)["state"][0]
        done = client.get(
            "/dashboard/ga4/oauth/callback",
            params={"code": "c2", "state": gsc_state},
            follow_redirects=False,
        )
    assert brand.gsc_site_url == "sc-domain:marca.com"
    assert "ga4_error=forbidden" not in done.headers.get("location", "")


def test_connect_with_search_console_unchecked_skips_lookup() -> None:
    brand, location, _, _, lookup = _connect(GA4_SCOPE, "sc-domain:marca.com")
    assert brand.gsc_site_url is None
    assert "gsc=no_scope" in location
    lookup.assert_not_called()
