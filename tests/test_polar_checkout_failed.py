"""Polar checkout failed: notificación y dedupe por checkout_id."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from polar_sdk.models.checkoutstatus import CheckoutStatus

from app.billing.polar_checkout import (
    _checkout_failed_already_notified,
    apply_checkout_failed,
)


def _fake_checkout(*, status="failed", checkout_id="co-test-123", email="buyer@example.com"):
    return SimpleNamespace(
        id=checkout_id,
        status=CheckoutStatus.FAILED,
        metadata={"cr_plan": "inicial"},
        product_id=None,
        product=None,
        organization_id="org-uuid-123",
        url="https://buy.polar.sh/polar_c_test123",
        external_customer_id="user-abc",
        customer_email=email,
        customer_id="cust-1",
        payment_processor_metadata={"decline_code": "do_not_honor"},
    )


def test_apply_checkout_failed_skips_non_failed_status():
    co = _fake_checkout()
    co.status = CheckoutStatus.OPEN
    db = MagicMock()
    applied, msg = apply_checkout_failed(db, co)
    assert applied is False
    assert "no failed" in msg


@patch("app.auth.email_resend.notify_admin_payment_failed")
@patch("app.billing.polar_checkout.record_audit_event")
def test_apply_checkout_failed_notifies_once(mock_audit, mock_notify):
    co = _fake_checkout()
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    user = SimpleNamespace(id="user-abc", email="buyer@example.com")
    with patch("app.billing.polar_checkout._find_user_for_polar", return_value=user):
        ok1, _ = apply_checkout_failed(db, co, notify_source="test")
        assert ok1 is True
        mock_notify.assert_called_once()
        mock_audit.assert_called_once()

    db.query.return_value.filter.return_value.first.return_value = object()
    with patch("app.billing.polar_checkout._find_user_for_polar", return_value=user):
        ok2, msg2 = apply_checkout_failed(db, co, notify_source="test")
        assert ok2 is True
        assert "idempotente" in msg2
        mock_notify.assert_called_once()


def test_checkout_failed_already_notified_query():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = MagicMock()
    assert _checkout_failed_already_notified(db, "co-uuid") is True


def test_polar_cancel_leaves_expired_trial():
    from datetime import datetime, timezone

    from app.billing.polar_checkout import _downgrade_user_after_polar_revoke
    from app.plans import is_trial_period_expired

    user = SimpleNamespace(
        id="u1",
        email="diego@example.com",
        plan="inicial",
        trial_ends_at=None,
        payment_method_external_id="polar_cust_x",
        payment_method_summary="Polar (tarjeta)",
    )
    db = MagicMock()
    with patch("app.billing.polar_checkout.record_audit_event"), patch(
        "app.integrations.mailerlite.schedule_mailerlite_sync_for_user"
    ):
        ok, msg = _downgrade_user_after_polar_revoke(
            db,
            user,
            audit_action="billing.polar.subscription_canceled",
            expire_trial=True,
        )
    assert ok is True and msg == "ok"
    assert user.plan == "prueba"
    assert user.payment_method_summary is None
    assert is_trial_period_expired(user) is True
    assert user.trial_ends_at < datetime.now(timezone.utc)
