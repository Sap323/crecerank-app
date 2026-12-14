"""Authenticated JSON-RPC initialize / tools/list / resources."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.mcp.catalog import TOOLS
from app.mcp.http import router


def _auth_client(monkeypatch) -> TestClient:
    monkeypatch.setattr(
        "app.mcp.http.decode_mcp_access_token",
        lambda token, **kwargs: {
            "sub": "user-1",
            "typ": "crecerank_mcp",
            "client_id": "dcr_test",
            "scope": "mcp.read mcp.write",
        },
    )
    monkeypatch.setattr(
        "app.mcp.http.get_user_by_id",
        lambda db, uid: SimpleNamespace(id=uid, email="demo@crecerank.com"),
    )
    monkeypatch.setattr("app.mcp.http.SessionLocal", lambda: MagicMock())
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _rpc(client: TestClient, method: str, params=None, id_=1):
    return client.post(
        "/mcp",
        headers={"Authorization": "Bearer fake"},
        json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}},
    )


def test_initialize_and_tools_list(monkeypatch):
    client = _auth_client(monkeypatch)
    r = _rpc(client, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test"}})
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["protocolVersion"] in ("2025-03-26", "2025-11-25", "2026-07-28", "2024-11-05")
    assert "tools" in result["capabilities"]
    assert r.headers.get("mcp-session-id") or r.headers.get("Mcp-Session-Id")

    r2 = _rpc(client, "tools/list")
    assert r2.status_code == 200
    tools = r2.json()["result"]["tools"]
    assert len(tools) == len(TOOLS)
    for tool in tools:
        assert tool["title"]
        ann = tool["annotations"]
        assert isinstance(ann["readOnlyHint"], bool)
        assert isinstance(ann["destructiveHint"], bool)
        assert isinstance(ann["openWorldHint"], bool)
        assert isinstance(ann["idempotentHint"], bool)


def test_resources_and_prompts_list(monkeypatch):
    client = _auth_client(monkeypatch)
    res = _rpc(client, "resources/list").json()["result"]["resources"]
    uris = {r["uri"] for r in res}
    assert "crecerank://docs/index" in uris
    assert "crecerank://install/cursor" in uris
    prompts = _rpc(client, "prompts/list").json()["result"]["prompts"]
    names = {p["name"] for p in prompts}
    assert {"check_ai_visibility", "setup_new_brand", "run_and_wait_scan"} <= names


def test_ping(monkeypatch):
    client = _auth_client(monkeypatch)
    r = _rpc(client, "ping")
    assert r.status_code == 200
    assert r.json()["result"] == {}
