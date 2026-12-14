from types import SimpleNamespace

from app.auth.phone import (
    normalize_local_phone_input,
    normalize_phone_e164,
    whatsapp_url_for_e164,
)
from app.setup.routes import _phone_required_for_new_registration


def test_normalize_phone_uses_explicit_country():
    e164, err = normalize_phone_e164("UY", "99123456")
    assert err is None
    assert e164 == "+59899123456"


def test_normalize_phone_argentina():
    e164, err = normalize_phone_e164("AR", "91112345678")
    assert err is None
    assert e164 == "+5491112345678"


def test_normalize_phone_strips_leading_zero():
    e164, err = normalize_phone_e164("UY", "099123456")
    assert err is None
    assert e164 == "+59899123456"


def test_normalize_phone_rejects_empty():
    e164, err = normalize_phone_e164("AR", "   ")
    assert e164 is None
    assert err == "Ingresa tu número de celular."


def test_normalize_local_phone_input():
    assert normalize_local_phone_input("09 11-1234") == "9111234"


def test_whatsapp_url():
    assert whatsapp_url_for_e164("+5491112345678") == "https://wa.me/5491112345678"


def test_phone_required_for_new_registration_without_phone(monkeypatch):
    monkeypatch.setattr(
        "app.setup.routes.user_has_any_completed_scan", lambda db, uid: False
    )
    monkeypatch.setattr(
        "app.setup.routes.user_has_shared_brand_access", lambda db, uid: False
    )
    user = SimpleNamespace(id="u1", phone="")
    assert _phone_required_for_new_registration(None, user) is True


def test_phone_not_required_when_user_already_has_one():
    user = SimpleNamespace(id="u1", phone="+59899111222")
    assert _phone_required_for_new_registration(None, user) is False


def test_phone_not_required_after_first_scan_or_shared_access(monkeypatch):
    user = SimpleNamespace(id="u1", phone=None)
    monkeypatch.setattr(
        "app.setup.routes.user_has_any_completed_scan", lambda db, uid: True
    )
    monkeypatch.setattr(
        "app.setup.routes.user_has_shared_brand_access", lambda db, uid: False
    )
    assert _phone_required_for_new_registration(None, user) is False

    monkeypatch.setattr(
        "app.setup.routes.user_has_any_completed_scan", lambda db, uid: False
    )
    monkeypatch.setattr(
        "app.setup.routes.user_has_shared_brand_access", lambda db, uid: True
    )
    assert _phone_required_for_new_registration(None, user) is False
