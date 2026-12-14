"""App Store: mapeo de productos y activación de plan sin llamar a Apple."""

from datetime import datetime, timedelta, timezone

from app.billing.apple_iap import (
    DecodedAppleTransaction,
    apple_billing_is_current,
    apple_product_id,
    choose_entitlement,
    plan_from_apple_product_id,
    sync_apple_transactions,
)
from app.billing.polar_checkout import _downgrade_user_after_polar_revoke


def _user(**kwargs):
    class User:
        pass

    user = User()
    user.id = kwargs.get("id", "11111111-1111-1111-1111-111111111111")
    user.email = kwargs.get("email", "buyer@example.com")
    user.plan = kwargs.get("plan", "prueba")
    user.trial_ends_at = kwargs.get("trial_ends_at", datetime.now(timezone.utc))
    user.payment_method_external_id = None
    user.payment_method_summary = None
    user.billing_provider = kwargs.get("billing_provider")
    user.apple_original_transaction_id = kwargs.get("apple_original_transaction_id")
    user.apple_product_id = kwargs.get("apple_product_id")
    user.apple_expires_at = kwargs.get("apple_expires_at")
    return user


class _Query:
    def __init__(self, row):
        self._row = row

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self._row


class _DB:
    def __init__(self, row=None):
        self.row = row
        self.commits = 0

    def query(self, model):
        return _Query(self.row)

    def commit(self):
        self.commits += 1

    def refresh(self, obj):
        return None


def _tx(**kwargs):
    now = datetime.now(timezone.utc)
    data = dict(
        product_id="com.crecerank.app.profesional.year",
        plan="profesional",
        interval="year",
        original_transaction_id="ot-1",
        transaction_id="tx-1",
        expires_at=now + timedelta(days=30),
        revoked=False,
        app_account_token=None,
    )
    data.update(kwargs)
    return DecodedAppleTransaction(**data)


def test_apple_product_ids_roundtrip():
    assert apple_product_id("inicial", "month") == "com.crecerank.app.inicial.month"
    assert apple_product_id("inicial", "year") == "com.crecerank.app.inicial.year"
    assert apple_product_id("profesional", "year") == "com.crecerank.app.profesional.year"
    assert apple_product_id("agencia", "month") == "com.crecerank.app.agencia.month"
    assert plan_from_apple_product_id("com.crecerank.app.agencia.year") == ("agencia", "year")
    assert plan_from_apple_product_id("com.other.app") is None
    assert apple_product_id("admin", "month") is None


def test_choose_entitlement_prefers_higher_active_plan():
    chosen = choose_entitlement(
        [
            _tx(plan="inicial", product_id="com.crecerank.app.inicial.month", original_transaction_id="a"),
            _tx(plan="agencia", product_id="com.crecerank.app.agencia.year", original_transaction_id="b"),
            _tx(plan="profesional", revoked=True, original_transaction_id="c"),
            _tx(plan="profesional", expires_at=datetime.now(timezone.utc) - timedelta(days=1)),
        ]
    )
    assert chosen is not None
    assert chosen.plan == "agencia"


def test_sync_grants_plan(monkeypatch):
    monkeypatch.setattr("app.billing.apple_iap.record_audit_event", lambda **kwargs: None)
    monkeypatch.setattr("app.billing.apple_iap._schedule_mailerlite", lambda user: None)
    user = _user()
    db = _DB()
    applied, detail = sync_apple_transactions(db, user, [_tx()])
    assert applied is True
    assert detail == "granted"
    assert user.plan == "profesional"
    assert user.billing_provider == "apple"
    assert user.trial_ends_at is None
    assert user.apple_original_transaction_id == "ot-1"
    assert db.commits == 1


def test_sync_is_idempotent_when_already_active(monkeypatch):
    monkeypatch.setattr("app.billing.apple_iap.record_audit_event", lambda **kwargs: None)
    expires = datetime.now(timezone.utc) + timedelta(days=30)
    user = _user(
        plan="profesional",
        trial_ends_at=None,
        billing_provider="apple",
        apple_product_id="com.crecerank.app.profesional.year",
        apple_original_transaction_id="ot-1",
        apple_expires_at=expires,
    )
    applied, detail = sync_apple_transactions(_DB(), user, [_tx(expires_at=expires)])
    assert applied is False
    assert detail == "unchanged"


def test_sync_refuses_transaction_linked_to_another_account(monkeypatch):
    monkeypatch.setattr("app.billing.apple_iap.record_audit_event", lambda **kwargs: None)
    owner = _user(id="22222222-2222-2222-2222-222222222222", apple_original_transaction_id="ot-1")
    user = _user()
    applied, detail = sync_apple_transactions(_DB(owner), user, [_tx()])
    assert applied is False
    assert detail == "linked_elsewhere"
    assert user.plan == "prueba"


def test_expired_apple_subscription_returns_to_trial(monkeypatch):
    monkeypatch.setattr("app.billing.apple_iap.record_audit_event", lambda **kwargs: None)
    monkeypatch.setattr("app.billing.apple_iap._schedule_mailerlite", lambda user: None)
    user = _user(
        plan="inicial",
        trial_ends_at=None,
        billing_provider="apple",
        apple_original_transaction_id="ot-1",
        apple_product_id="com.crecerank.app.inicial.month",
        apple_expires_at=datetime.now(timezone.utc) + timedelta(days=2),
    )
    expired = _tx(
        plan="inicial",
        product_id="com.crecerank.app.inicial.month",
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    applied, detail = sync_apple_transactions(_DB(), user, [expired])
    assert applied is True
    assert detail == "revoked"
    assert user.plan == "prueba"
    assert user.billing_provider is None


def _unsigned_xcode_jws():
    """Lo que puede fabricar cualquiera: un JWS sin la cadena de certificados de Apple."""
    import jwt

    expires = datetime.now(timezone.utc) + timedelta(days=365)
    payload = {
        "bundleId": "com.crecerank.app",
        "environment": "Xcode",
        "productId": "com.crecerank.app.agencia.year",
        "originalTransactionId": "forged-1",
        "transactionId": "forged-1",
        "expiresDate": int(expires.timestamp() * 1000),
    }
    return jwt.encode(payload, "x" * 32, algorithm="HS256")


def test_unsigned_xcode_transaction_does_not_unlock_a_plan(monkeypatch):
    import pytest
    from appstoreserverlibrary.signed_data_verifier import VerificationException

    from app.billing.apple_iap import verify_signed_transaction

    monkeypatch.setenv("APPLE_IAP_ONLINE_CHECKS", "0")
    monkeypatch.delenv("APPLE_IAP_ALLOW_XCODE", raising=False)
    with pytest.raises(VerificationException):
        verify_signed_transaction(_unsigned_xcode_jws())

    monkeypatch.setenv("APPLE_APP_APPLE_ID", "6771900069")
    with pytest.raises(VerificationException):
        verify_signed_transaction(_unsigned_xcode_jws())


def test_xcode_transactions_need_an_explicit_local_opt_in(monkeypatch):
    from app.billing.apple_iap import verify_signed_transaction

    monkeypatch.setenv("APPLE_IAP_ONLINE_CHECKS", "0")
    monkeypatch.setenv("APPLE_IAP_ALLOW_XCODE", "1")
    tx = verify_signed_transaction(_unsigned_xcode_jws())
    assert tx.plan == "agencia"
    assert tx.original_transaction_id == "forged-1"


def test_polar_revoke_does_not_drop_an_active_apple_plan():
    user = _user(
        plan="profesional",
        billing_provider="apple",
        apple_expires_at=datetime.now(timezone.utc) + timedelta(days=10),
    )
    ok, detail = _downgrade_user_after_polar_revoke(None, user, audit_action="polar_test")
    assert ok is False
    assert detail == "suscripción Apple activa"
    assert user.plan == "profesional"
    assert apple_billing_is_current(user) is True
