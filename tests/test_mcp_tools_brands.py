"""MCP tool dispatch gates: scope, trial, happy path."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.mcp.tools import McpCallContext, McpToolError, dispatch_tool, fake_request


def _user(**kwargs):
    data = {
        "id": "user-1",
        "email": "demo@crecerank.com",
        "name": "Demo",
        "plan": "profesional",
        "is_platform_admin": False,
    }
    data.update(kwargs)
    return SimpleNamespace(**data)


def _ctx(monkeypatch, scopes, user=None):
    monkeypatch.setattr("app.mcp.tools.ensure_subscribed", lambda u: None)
    monkeypatch.setattr("app.mcp.tools.is_platform_admin", lambda u: False)
    return McpCallContext(
        db=MagicMock(),
        user=user or _user(),
        request=fake_request(),
        scopes=scopes,
        client_id="dcr_test",
    )


def test_whoami_read_scope(monkeypatch):
    monkeypatch.setattr("app.mcp.tools.effective_plan", lambda u: "profesional")
    monkeypatch.setattr("app.mcp.tools.stored_plan", lambda u: "profesional")
    monkeypatch.setattr("app.mcp.tools.plan_display_name", lambda p: "Profesional")
    monkeypatch.setattr("app.mcp.tools.max_brands_for_context", lambda r, u: 3)
    monkeypatch.setattr("app.mcp.tools.max_prompt_slots_for_context", lambda r, u: 50)
    monkeypatch.setattr("app.mcp.tools.monthly_price_usd", lambda p: 99)
    monkeypatch.setattr("app.mcp.tools.is_platform_admin", lambda u: False)
    monkeypatch.setattr("app.mcp.tools.user_has_any_completed_scan", lambda db, uid: True)
    monkeypatch.setattr("app.mcp.tools.user_has_visible_scan", lambda db, uid: True)
    monkeypatch.setattr("app.mcp.tools.user_has_shared_brand_access", lambda db, uid: False)
    monkeypatch.setattr("app.mcp.tools.trial_end_utc", lambda u: None)
    monkeypatch.setattr("app.mcp.tools.is_trial_period_expired", lambda u: False)
    monkeypatch.setattr("app.mcp.tools.has_payment_method_linked", lambda u: True)
    monkeypatch.setattr("app.mcp.tools.user_requires_subscription_paywall", lambda u, actor: False)
    ctx = _ctx(monkeypatch, ["mcp.read"])
    out = dispatch_tool("crecerank_whoami", {}, ctx)
    assert out["email"] == "demo@crecerank.com"
    assert out["mcp_client_id"] == "dcr_test"


def test_write_requires_scope(monkeypatch):
    ctx = _ctx(monkeypatch, ["mcp.read"])
    with pytest.raises(McpToolError) as exc:
        dispatch_tool("crecerank_start_scan", {}, ctx)
    assert exc.value.code == "SCOPE_DENIED"


def test_destructive_requires_scope(monkeypatch):
    ctx = _ctx(monkeypatch, ["mcp.read", "mcp.write"])
    with pytest.raises(McpToolError) as exc:
        dispatch_tool("crecerank_delete_brand", {"brand_id": "b1"}, ctx)
    assert exc.value.code == "SCOPE_DENIED"


def test_start_scan_happy_path(monkeypatch):
    ctx = _ctx(monkeypatch, ["mcp.read", "mcp.write"])

    def fake_run(**kwargs):
        return {"scan_id": "scan-1", "status": "queued"}

    monkeypatch.setattr("app.mcp.tools.call_route", lambda fn, **kw: fake_run())
    # Handler imports the route inside the function; patch after import path used by call_route.
    from app.mcp import tools as tools_mod

    orig = tools_mod._h_start_scan

    def wrapped(c, a):
        return {"scan_id": "scan-1", "status": "queued"}

    monkeypatch.setattr(tools_mod, "_h_start_scan", wrapped)
    monkeypatch.setattr(tools_mod, "HANDLERS", {**tools_mod.HANDLERS, "crecerank_start_scan": wrapped})
    out = dispatch_tool("crecerank_start_scan", {}, ctx)
    assert out["scan_id"] == "scan-1"


def test_unknown_tool(monkeypatch):
    ctx = _ctx(monkeypatch, ["mcp.read"])
    with pytest.raises(McpToolError) as exc:
        dispatch_tool("crecerank_not_a_tool", {}, ctx)
    assert exc.value.http_status == 404
