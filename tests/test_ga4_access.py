"""Tests GA4: OAuth independiente por marca para todos los usuarios."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.dashboard.ga4_access import (
    clear_ga4_on_disconnect,
    ga4_uses_per_brand_oauth,
    resolve_ga4_refresh_token,
    should_prompt_ga4_consent,
    store_ga4_refresh_token,
    user_can_connect_brand_google,
)


def _brand(brand_id: str = "b1", owner_id: str = "u1", token: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=brand_id,
        user_id=owner_id,
        ga4_refresh_token_enc=token,
        ga4_account_id=None,
        ga4_property_id=None,
        ga4_property_id_target=None,
    )


def _user(plan: str = "inicial", email: str = "user@example.com") -> SimpleNamespace:
    return SimpleNamespace(id="u1", plan=plan, email=email)


class TestGa4UsesPerBrandOauth:
    def test_admin_plan_enables_per_brand(self) -> None:
        assert ga4_uses_per_brand_oauth(_user(plan="admin")) is True

    def test_regular_user_also_uses_per_brand(self) -> None:
        assert ga4_uses_per_brand_oauth(_user(plan="profesional")) is True


class TestResolveGa4RefreshToken:
    @patch("app.dashboard.ga4_access.decrypt_ga4_refresh_token", return_value="rt-1")
    def test_admin_does_not_copy_sibling_token(self, _decrypt) -> None:
        brand = _brand(token="enc")
        sibling = _brand(brand_id="b2", token="enc-sib")
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=True):
            with patch("app.dashboard.ga4_access.list_owned_brands", return_value=[brand, sibling]):
                assert resolve_ga4_refresh_token(db, brand, user=_user(plan="admin")) == "rt-1"
        db.commit.assert_not_called()

    @patch("app.dashboard.ga4_access.decrypt_ga4_refresh_token")
    def test_regular_user_copies_sibling_token(self, decrypt) -> None:
        brand = _brand(token=None)
        sibling = _brand(brand_id="b2", token="enc-sib")

        def _side(enc):
            return "rt-sib" if enc == "enc-sib" else None

        decrypt.side_effect = _side
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=False):
            with patch("app.dashboard.ga4_access.list_owned_brands", return_value=[brand, sibling]):
                assert resolve_ga4_refresh_token(db, brand, user=_user()) == "rt-sib"
        assert brand.ga4_refresh_token_enc == "enc-sib"
        db.commit.assert_called_once()


class TestStoreGa4RefreshToken:
    @patch("app.dashboard.ga4_access.encrypt_ga4_refresh_token", return_value="enc-new")
    def test_admin_stores_only_on_active_brand(self, _enc) -> None:
        brand = _brand()
        sibling = _brand(brand_id="b2")
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=True):
            with patch("app.dashboard.ga4_access.list_owned_brands", return_value=[brand, sibling]):
                store_ga4_refresh_token(db, brand, "u1", "rt-new", user=_user(plan="admin"))
        assert brand.ga4_refresh_token_enc == "enc-new"
        assert sibling.ga4_refresh_token_enc is None

    @patch("app.dashboard.ga4_access.encrypt_ga4_refresh_token", return_value="enc-new")
    def test_regular_user_propagates_to_all_brands(self, _enc) -> None:
        brand = _brand()
        sibling = _brand(brand_id="b2")
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=False):
            with patch("app.dashboard.ga4_access.list_owned_brands", return_value=[brand, sibling]):
                store_ga4_refresh_token(db, brand, "u1", "rt-new", user=_user())
        assert brand.ga4_refresh_token_enc == "enc-new"
        assert sibling.ga4_refresh_token_enc == "enc-new"


class TestClearGa4OnDisconnect:
    def test_admin_clears_only_active_brand(self) -> None:
        brand = _brand(token="enc")
        sibling = _brand(brand_id="b2", token="enc-sib")
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=True):
            with patch("app.dashboard.ga4_access.list_owned_brands", return_value=[brand, sibling]):
                clear_ga4_on_disconnect(db, brand, user=_user(plan="admin"))
        assert brand.ga4_refresh_token_enc is None
        assert sibling.ga4_refresh_token_enc == "enc-sib"

    def test_regular_user_clears_all_owner_brands(self) -> None:
        brand = _brand(token="enc")
        sibling = _brand(brand_id="b2", token="enc-sib")
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=False):
            with patch("app.dashboard.ga4_access.list_owned_brands", return_value=[brand, sibling]):
                clear_ga4_on_disconnect(db, brand, user=_user())
        assert brand.ga4_refresh_token_enc is None
        assert sibling.ga4_refresh_token_enc is None


class TestShouldPromptGa4Consent:
    def test_admin_prompts_when_brand_has_no_token(self) -> None:
        brand = _brand(token=None)
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=True):
            assert should_prompt_ga4_consent(db, brand, _user(plan="admin")) is True

    def test_admin_skips_prompt_when_brand_already_connected(self) -> None:
        brand = _brand(token="enc")
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=True):
            assert should_prompt_ga4_consent(db, brand, _user(plan="admin")) is False

    def test_regular_user_skips_prompt_when_any_brand_connected(self) -> None:
        brand = _brand(token=None)
        sibling = _brand(brand_id="b2", token="enc")
        db = MagicMock()
        with patch("app.dashboard.ga4_access.ga4_uses_per_brand_oauth", return_value=False):
            with patch("app.dashboard.ga4_access.user_has_ga4_connected", return_value=True):
                assert should_prompt_ga4_consent(db, brand, _user()) is False


class TestUserCanConnectBrandGoogle:
    def test_co_owner_can_connect_a_brand_they_do_not_own(self) -> None:
        brand = _brand(owner_id="gonzalo")
        user = _user(plan="inicial", email="admin@example.com")
        with patch("app.dashboard.ga4_access.brand_role_for_user", return_value="co_owner"):
            assert user_can_connect_brand_google(MagicMock(), user, brand) is True

    def test_viewer_cannot_connect(self) -> None:
        with patch("app.dashboard.ga4_access.brand_role_for_user", return_value="viewer"):
            assert user_can_connect_brand_google(MagicMock(), _user(), _brand(owner_id="gonzalo")) is False

    def test_stranger_cannot_connect(self) -> None:
        with patch("app.dashboard.ga4_access.brand_role_for_user", return_value=None):
            assert user_can_connect_brand_google(MagicMock(), _user(), _brand(owner_id="gonzalo")) is False
