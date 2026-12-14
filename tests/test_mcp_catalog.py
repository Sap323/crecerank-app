"""MCP tool catalog completeness and store-review annotations."""
from __future__ import annotations

from app.mcp.catalog import TOOLS, TOOLS_BY_NAME, mcp_tool_list_payload, render_tool_markdown
from app.mcp.tools import HANDLERS


def test_handlers_match_catalog():
    assert set(HANDLERS) == set(TOOLS_BY_NAME)


def test_every_tool_has_store_fields():
    payload = mcp_tool_list_payload()
    assert len(payload) == len(TOOLS)
    assert len(payload) >= 40
    for item in payload:
        assert item["name"].startswith("crecerank_")
        assert item["title"]
        assert len(item["title"]) <= 60
        assert item["description"]
        schema = item["inputSchema"]
        assert schema.get("type") == "object"
        assert schema.get("additionalProperties") is False
        ann = item["annotations"]
        for key in ("readOnlyHint", "destructiveHint", "openWorldHint", "idempotentHint"):
            assert isinstance(ann[key], bool), item["name"]
        assert ann["title"]


def test_every_tool_has_doc_block_and_justifications():
    for t in TOOLS:
        md = render_tool_markdown(t)
        assert f"`{t['name']}`" in md
        assert "## When to use" in md
        assert "## Auth scope" in md
        assert "## Equivalent API" in md
        just = t["annotations"]["justifications"]
        for key in ("readOnlyHint", "destructiveHint", "openWorldHint", "idempotentHint"):
            assert just.get(key), t["name"]


def test_no_excluded_capabilities():
    names = set(TOOLS_BY_NAME)
    forbidden = {
        "crecerank_admin_users",
        "crecerank_impersonate",
        "crecerank_polar_checkout",
        "crecerank_delete_account",
        "crecerank_ga4_oauth_start",
        "crecerank_run_cron",
    }
    assert not (names & forbidden)
    joined = " ".join(names)
    assert "polar" not in joined
    assert "cron" not in joined
    assert "impersonat" not in joined
    assert "checkout" not in joined


def test_destructive_tools_need_scope():
    irreversible = {
        "crecerank_delete_brand",
        "crecerank_delete_scan",
        "crecerank_revoke_brand_member",
    }
    dest = {t["name"] for t in TOOLS if t["annotations"]["destructiveHint"]}
    assert irreversible <= dest
    for t in TOOLS:
        if t["name"] in irreversible:
            assert t["scope"] == "mcp.destructive"
        elif t["annotations"]["destructiveHint"]:
            assert t["scope"] == "mcp.write"


def test_open_world_matches_external_reach():
    start = TOOLS_BY_NAME["crecerank_start_scan"]
    assert start["annotations"]["openWorldHint"] is True
    assert start["annotations"]["readOnlyHint"] is False
    assert start["annotations"]["destructiveHint"] is False
    closed = TOOLS_BY_NAME["crecerank_get_panel"]
    assert closed["annotations"]["openWorldHint"] is False
    hinted = TOOLS_BY_NAME["crecerank_url_brand_hints"]
    assert hinted["annotations"]["readOnlyHint"] is True
    assert hinted["annotations"]["openWorldHint"] is True
    disconnect = TOOLS_BY_NAME["crecerank_disconnect_ga4"]
    assert disconnect["annotations"]["destructiveHint"] is True
    assert disconnect["annotations"]["openWorldHint"] is True
