"""Errores de cliente: auditoría sí, correo al operador no si el origen es admin."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.auth.routes import (
    ClientErrorReportBody,
    _CLIENT_ERROR_EMAIL_COOLDOWN,
    report_client_error,
)


def _user(*, uid="u1", email="user@example.com", plan="profesional", name="User"):
    return SimpleNamespace(id=uid, email=email, plan=plan, name=name)


def _request(*, impersonating=False):
    req = MagicMock()
    req.session = {"impersonate_user_id": "u-target"} if impersonating else {}
    return req


def _body(**kwargs):
    data = {
        "kind": "client_error",
        "message": "boom",
        "url": "https://app.crecerank.com/dashboard",
        "route": "/dashboard",
    }
    data.update(kwargs)
    return ClientErrorReportBody(**data)


def _call(user, real, *, impersonating=False, body=None):
    _CLIENT_ERROR_EMAIL_COOLDOWN.clear()
    with patch("app.auth.routes.get_real_actor_user", return_value=real):
        with patch("app.auth.routes.record_audit_event") as audit:
            with patch("app.auth.routes.notify_operator_user_bug_report") as notify:
                result = report_client_error(
                    body or _body(),
                    _request(impersonating=impersonating),
                    db=MagicMock(),
                    user=user,
                )
    return result, audit, notify


def test_regular_user_sends_error_email():
    user = _user()
    result, audit, notify = _call(user, user)
    assert result["email_sent"] is True
    audit.assert_called_once()
    notify.assert_called_once()


def test_admin_plan_user_does_not_send_error_email():
    admin = _user(plan="admin", email="ops@example.com")
    result, audit, notify = _call(admin, admin)
    assert result["email_sent"] is False
    audit.assert_called_once()
    notify.assert_not_called()


def test_admin_allowlist_email_does_not_send_error_email():
    admin = _user(plan="profesional", email="admin@example.com")
    with patch("app.plans._admin_emails", return_value=frozenset({"admin@example.com"})):
        result, audit, notify = _call(admin, admin)
    assert result["email_sent"] is False
    audit.assert_called_once()
    notify.assert_not_called()


def test_admin_impersonating_regular_user_does_not_send_error_email():
    target = _user(uid="u-target", email="cliente@example.com")
    admin = _user(uid="u-admin", plan="admin", email="ops@example.com")
    result, audit, notify = _call(target, admin, impersonating=True)
    assert result["email_sent"] is False
    audit.assert_called_once()
    notify.assert_not_called()
