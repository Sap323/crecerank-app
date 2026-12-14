"""Cliente app nativa: detección y límites gratis (macOS / iOS)."""

from unittest.mock import MagicMock

from app.auth.native_client import (
    CLIENT_IOS,
    CLIENT_MACOS,
    NATIVE_FREE_MAX_BRANDS,
    NATIVE_FREE_MAX_PROMPT_SLOTS,
    NATIVE_IOS_MAX_BRANDS,
    NATIVE_IOS_MAX_PROMPT_SLOTS,
    ios_supports_iap,
    is_ios_client,
    is_native_free_client,
    limit_brands_for_ios_companion,
    max_brands_for_context,
    max_prompt_slots_for_context,
    native_client_id,
)


def _request(*, header: str = "", ua: str = "", iap: str = ""):
    req = MagicMock()
    headers = {"X-Crece-Client": header, "user-agent": ua}
    if iap:
        headers["X-Crece-IAP"] = iap
    req.headers = headers
    return req


def test_native_client_id_from_header():
    assert native_client_id(_request(header="macos-app")) == CLIENT_MACOS
    assert native_client_id(_request(header="ios-app")) == CLIENT_IOS
    assert native_client_id(_request(header="MACOS-APP")) == CLIENT_MACOS


def test_native_client_id_from_user_agent():
    assert native_client_id(_request(ua="CreceRankNative/1.0")) == CLIENT_MACOS
    assert native_client_id(_request(ua="CreceRankNative-iOS/1.0")) == CLIENT_IOS
    assert native_client_id(_request(ua="CreceRankNative/1.0 (iPhone)")) == CLIENT_IOS
    ipad_desktop = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) CreceRankNative-iOS/1.0"
    )
    assert native_client_id(_request(ua=ipad_desktop)) == CLIENT_IOS
    ipad_mobile = "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) CreceRankNative/1.0"
    assert native_client_id(_request(ua=ipad_mobile)) == CLIENT_IOS
    assert is_ios_client(_request(ua=ipad_desktop)) is True


def test_ios_companion_limits_are_stricter_than_web_pro():
    user = MagicMock()
    req = _request(header="ios-app")
    assert ios_supports_iap(req) is False
    assert max_prompt_slots_for_context(req, user) == NATIVE_IOS_MAX_PROMPT_SLOTS
    assert max_brands_for_context(req, user) == NATIVE_IOS_MAX_BRANDS
    assert NATIVE_IOS_MAX_PROMPT_SLOTS < NATIVE_FREE_MAX_PROMPT_SLOTS


def test_ios_iap_uses_the_paid_plan():
    class User:
        plan = "profesional"
        email = "buyer@example.com"

    user = User()
    req = _request(header="ios-app", iap="1")
    assert ios_supports_iap(req) is True
    assert is_native_free_client(req) is False
    assert max_brands_for_context(req, user) == 2
    assert max_prompt_slots_for_context(req, user) == 20


def test_limit_brands_for_ios_companion_keeps_active_owned():
    class Brand:
        def __init__(self, brand_id):
            self.id = brand_id

    class Access:
        def __init__(self, brand_id, role):
            self.brand = Brand(brand_id)
            self.role = role

    brands = [Access("a", "owner"), Access("b", "owner"), Access("c", "viewer")]
    out = limit_brands_for_ios_companion(brands, "b")
    assert len(out) == 1
    assert out[0].brand.id == "b"


def test_native_client_id_web_returns_none():
    assert native_client_id(_request(ua="Mozilla/5.0")) is None
    assert native_client_id(None) is None


def test_is_native_free_client():
    assert is_native_free_client(_request(header="macos-app")) is True
    assert is_native_free_client(_request(ua="Mozilla/5.0")) is False


def test_native_free_limits():
    user = MagicMock()
    req = _request(header="macos-app")
    assert max_prompt_slots_for_context(req, user) == NATIVE_FREE_MAX_PROMPT_SLOTS
    assert max_brands_for_context(req, user) == NATIVE_FREE_MAX_BRANDS
