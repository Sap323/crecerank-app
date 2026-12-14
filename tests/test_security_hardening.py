"""Guard de facturación simulada y admin emails en producción."""
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.billing.mock_guard import mock_billing_allowed, require_mock_billing_allowed


def test_mock_billing_blocked_in_production():
    with patch("app.billing.mock_guard.is_production_https", return_value=True):
        assert mock_billing_allowed() is False
        with pytest.raises(HTTPException) as exc:
            require_mock_billing_allowed()
        assert exc.value.status_code == 403


def test_mock_billing_blocked_when_polar_configured():
    with patch("app.billing.mock_guard.is_production_https", return_value=False):
        with patch("app.billing.polar_checkout.polar_checkout_configured", return_value=True):
            assert mock_billing_allowed() is False


def test_mock_billing_allowed_local_without_polar():
    with patch("app.billing.mock_guard.is_production_https", return_value=False):
        with patch("app.billing.polar_checkout.polar_checkout_configured", return_value=False):
            assert mock_billing_allowed() is True


def test_mock_billing_override_even_with_polar_not_in_production():
    with patch.dict("os.environ", {"ALLOW_MOCK_BILLING": "1"}, clear=False):
        with patch("app.billing.mock_guard.is_production_https", return_value=False):
            with patch("app.billing.polar_checkout.polar_checkout_configured", return_value=True):
                assert mock_billing_allowed() is True


def test_admin_emails_no_hardcoded_fallback_in_production():
    with patch.dict("os.environ", {}, clear=True):
        with patch("app.plans.is_production_https", return_value=True):
            from app.plans import _admin_emails

            assert _admin_emails() == frozenset()


def test_admin_emails_uses_env_in_production():
    with patch.dict("os.environ", {"ADMIN_EMAILS": "ops@example.com, Admin@Example.com"}, clear=False):
        with patch("app.plans.is_production_https", return_value=True):
            from app.plans import _admin_emails

            assert _admin_emails() == frozenset({"ops@example.com", "admin@example.com"})


def test_admin_emails_local_fallback_when_unset():
    with patch.dict("os.environ", {}, clear=True):
        with patch("app.plans.is_production_https", return_value=False):
            from app.plans import _admin_emails

            assert "admin@example.com" in _admin_emails()


def test_is_platform_admin_via_plan_when_no_email_allowlist():
    with patch.dict("os.environ", {"ADMIN_EMAILS": ""}, clear=False):
        with patch("app.plans.is_production_https", return_value=True):
            from app.plans import is_platform_admin

            user = MagicMock(email="someone@example.com", plan="admin")
            assert is_platform_admin(user) is True
