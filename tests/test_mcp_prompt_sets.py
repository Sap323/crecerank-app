"""MCP exposes the primary and secondary analysis sets."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.mcp.catalog import TOOLS_BY_NAME
from app.mcp.resources import get_prompt
from app.mcp.tools import McpCallContext, McpToolError, fake_request


def _ctx():
    return McpCallContext(
        db=MagicMock(),
        user=SimpleNamespace(id="user-1", email="demo@crecerank.com", name="Demo", plan="admin"),
        request=fake_request(),
        scopes=["mcp.read", "mcp.write"],
        client_id="dcr_test",
    )


_SET_TOOLS = (
    "crecerank_list_scans",
    "crecerank_start_scan",
    "crecerank_append_prompts",
    "crecerank_get_panel",
    "crecerank_get_simple_summary",
    "crecerank_get_prompts",
    "crecerank_get_prompt_extras",
    "crecerank_get_evolution",
    "crecerank_get_sources",
    "crecerank_get_domain_relevance_history",
)


def test_catalog_accepts_prompt_set():
    for name in _SET_TOOLS:
        schema = TOOLS_BY_NAME[name]["inputSchema"]
        assert schema["additionalProperties"] is False
        assert schema["properties"]["prompt_set"]["enum"] == ["primary", "secondary"]
    item = TOOLS_BY_NAME["crecerank_update_prompts"]["inputSchema"]["properties"]["prompts"]["items"]
    assert item["properties"]["prompt_set"]["enum"] == ["primary", "secondary"]
    assert "id" in item["properties"]


def test_secondary_prompt_is_documented():
    text = get_prompt("review_secondary_prompts")["messages"][0]["content"]["text"]
    assert "can_use_secondary_prompts" in text
    assert "prompt_set secondary" in text


def test_invalid_prompt_set_is_rejected():
    from app.mcp.tools import _h_list_scans

    with pytest.raises(McpToolError) as exc:
        _h_list_scans(_ctx(), {"prompt_set": "tertiary"})
    assert exc.value.code == "VALIDATION"


def test_start_scan_forwards_secondary(monkeypatch):
    captured = {}

    def fake_execute(**kwargs):
        captured.update(kwargs)
        return {"scan_id": "s1", "secondary_scan_id": None}

    monkeypatch.setattr("app.dashboard.routes.execute_analysis", fake_execute)
    from app.mcp.tools import _h_start_scan

    _h_start_scan(_ctx(), {"brand_id": "b1", "prompt_set": "secondary"})
    assert captured["body"].brand_id == "b1"
    assert captured["body"].prompt_set == "secondary"


def test_start_scan_omits_set(monkeypatch):
    captured = {}

    def fake_execute(**kwargs):
        captured.update(kwargs)
        return {"scan_id": "s1"}

    monkeypatch.setattr("app.dashboard.routes.execute_analysis", fake_execute)
    from app.mcp.tools import _h_start_scan

    _h_start_scan(_ctx(), {"brand_id": "b1"})
    assert captured["body"].prompt_set is None


def test_update_prompts_keeps_set_and_id(monkeypatch):
    captured = {}

    def fake_update(**kwargs):
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr("app.setup.routes.update_prompts", fake_update)
    from app.mcp.tools import _h_update_prompts

    _h_update_prompts(
        _ctx(),
        {
            "brand_id": "b1",
            "prompts": [
                {
                    "id": "p1",
                    "text": "pregunta secundaria de la marca",
                    "prompt_set": "secondary",
                    "included_in_scan": True,
                },
                "pregunta primaria de la marca",
            ],
        },
    )
    lines = captured["body"].prompts
    assert lines[0].id == "p1"
    assert lines[0].prompt_set == "secondary"
    assert lines[1].prompt_set == "primary"
    assert lines[1].id is None


def test_panel_query_uses_secondary(monkeypatch):
    captured = {}

    def fake_panel(**kwargs):
        captured.update(kwargs)
        return {"scan_id": None, "prompt_set": "secondary"}

    monkeypatch.setattr("app.dashboard.routes.get_panel", fake_panel)
    from app.mcp.tools import _h_panel

    ctx = _ctx()
    _h_panel(ctx, {"prompt_set": "Secondary"})
    assert captured["request"].query_params.get("prompt_set") == "secondary"

    _h_panel(ctx, {})
    assert captured["request"] is ctx.request


def test_append_forwards_prompt_set(monkeypatch):
    captured = {}

    def fake_append(**kwargs):
        captured.update(kwargs)
        return {"status": "started"}

    monkeypatch.setattr("app.dashboard.routes.post_append_prompts", fake_append)
    from app.mcp.tools import _h_append_prompts

    _h_append_prompts(
        _ctx(),
        {"prompts": ["primera pregunta larga", "segunda pregunta larga"], "prompt_set": "secondary"},
    )
    assert captured["body"].prompt_set == "secondary"
    assert captured["body"].texts == ["primera pregunta larga", "segunda pregunta larga"]


def test_whoami_reports_secondary_gate(monkeypatch):
    monkeypatch.setattr("app.mcp.tools.effective_plan", lambda u: u.plan)
    monkeypatch.setattr("app.mcp.tools.stored_plan", lambda u: u.plan)
    monkeypatch.setattr("app.mcp.tools.plan_display_name", lambda p: p)
    monkeypatch.setattr("app.mcp.tools.max_brands_for_context", lambda r, u: 1)
    monkeypatch.setattr("app.mcp.tools.max_prompt_slots_for_context", lambda r, u: 50)
    monkeypatch.setattr("app.mcp.tools.monthly_price_usd", lambda p: 0)
    monkeypatch.setattr("app.mcp.tools.is_platform_admin", lambda u: False)
    monkeypatch.setattr("app.mcp.tools.user_has_any_completed_scan", lambda db, uid: False)
    monkeypatch.setattr("app.mcp.tools.user_has_visible_scan", lambda db, uid: False)
    monkeypatch.setattr("app.mcp.tools.user_has_shared_brand_access", lambda db, uid: False)
    monkeypatch.setattr("app.mcp.tools.trial_end_utc", lambda u: None)
    monkeypatch.setattr("app.mcp.tools.is_trial_period_expired", lambda u: False)
    monkeypatch.setattr("app.mcp.tools.has_payment_method_linked", lambda u: False)
    monkeypatch.setattr("app.mcp.tools.user_requires_subscription_paywall", lambda u, actor: False)
    from app.mcp.tools import _whoami

    admin = _ctx()
    assert _whoami(admin, {})["can_use_secondary_prompts"] is True
    admin.user.plan = "profesional"
    assert _whoami(admin, {})["can_use_secondary_prompts"] is False
