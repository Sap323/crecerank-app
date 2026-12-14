"""JSON-RPC MCP Streamable HTTP (stateless) for Claude connectors and other clients."""
from __future__ import annotations

import json
import logging
import secrets
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy.orm import Session

from app.auth.service import get_user_by_id
from app.database import SessionLocal
from app.mcp.catalog import TOOLS_BY_NAME, mcp_tool_list_payload, render_all_tools_markdown, render_tool_markdown
from app.mcp.install import llms_txt, mcp_discovery_document
from app.mcp.metadata import www_authenticate_value
from app.mcp.models import McpToolCall, McpUserGrant
from app.mcp.oauth_tokens import decode_mcp_access_token, scopes_from_payload
from app.mcp.resources import PROMPTS, get_prompt, list_resources, read_resource
from app.mcp.tools import McpCallContext, McpToolError, dispatch_tool, fake_request
from app.mcp.urls import hostname_of, mcp_resource_url
from app.audit.sanitize import sanitize_detail
from app.audit.service import record_audit_event

logger = logging.getLogger(__name__)

PROTOCOL_VERSIONS = ("2025-03-26", "2025-11-25", "2026-07-28", "2024-11-05")
PREFERRED_PROTOCOL = "2025-03-26"

router = APIRouter()


def _jsonrpc_error(id_, code: int, message: str, data: Any = None) -> dict:
    err: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": id_, "error": err}


def _jsonrpc_result(id_, result: Any) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _unauthorized() -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={"error": "invalid_token", "error_description": "MCP OAuth Bearer token required"},
        headers={
            "WWW-Authenticate": www_authenticate_value(),
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, MCP-Protocol-Version, Mcp-Session-Id",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS, DELETE",
        },
    )


def _bearer(request: Request) -> Optional[str]:
    auth = (request.headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def _handle_method(method: str, params: Any, ctx: Optional[McpCallContext]) -> Any:
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        client_ver = str((params or {}).get("protocolVersion") or PREFERRED_PROTOCOL)
        version = client_ver if client_ver in PROTOCOL_VERSIONS else PREFERRED_PROTOCOL
        return {
            "protocolVersion": version,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"listChanged": False, "subscribe": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {"name": "CreceRank", "version": "1.0.0"},
            "instructions": (
                "CreceRank GEO MCP. Use crecerank_whoami first. Start scans then poll "
                "crecerank_get_scan_status. Destructive tools need mcp.destructive. "
                f"Docs: crecerank://docs/index. MCP URL: {mcp_resource_url()}"
            ),
        }
    if method == "notifications/initialized" or method == "initialized":
        return None
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": mcp_tool_list_payload()}
    if method == "tools/call":
        if not ctx:
            raise McpToolError("UNAUTHENTICATED", "Not authenticated", 401)
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        t0 = time.monotonic()
        ok = True
        err_code = None
        try:
            result = dispatch_tool(name, arguments, ctx)
            payload = json.dumps(result, ensure_ascii=False, default=str)
            if len(payload) > 120_000:
                payload = payload[:120_000] + "…"
            return {"content": [{"type": "text", "text": payload}], "structuredContent": result, "isError": False}
        except McpToolError as e:
            ok = False
            err_code = e.code
            text = json.dumps({"error": e.code, "message": e.message}, ensure_ascii=False)
            return {"content": [{"type": "text", "text": text}], "isError": True}
        finally:
            ms = int((time.monotonic() - t0) * 1000)
            _log_call(ctx, name, ok, err_code, ms)
    if method == "resources/list":
        return {"resources": list_resources()}
    if method == "resources/read":
        uri = str(params.get("uri") or "")
        try:
            doc = read_resource(uri)
        except KeyError:
            raise McpToolError("NOT_FOUND", f"Unknown resource {uri}", 404)
        return {"contents": [{"uri": uri, **doc}]}
    if method == "prompts/list":
        return {"prompts": PROMPTS}
    if method == "prompts/get":
        name = str(params.get("name") or "")
        try:
            return get_prompt(name, params.get("arguments") or {})
        except KeyError:
            raise McpToolError("NOT_FOUND", f"Unknown prompt {name}", 404)
    raise McpToolError("METHOD_NOT_FOUND", f"Unknown method {method}", 404)


def _log_call(ctx: Optional[McpCallContext], name: str, ok: bool, err_code: Optional[str], ms: int) -> None:
    if not ctx:
        return
    db: Session = ctx.db
    try:
        db.add(
            McpToolCall(
                user_id=ctx.user.id,
                client_id=ctx.client_id[:512],
                tool_name=(name or "")[:96],
                ok=ok,
                error_code=(err_code or None),
                latency_ms=ms,
                detail=sanitize_detail({"ok": ok}),
            )
        )
        grant = (
            db.query(McpUserGrant)
            .filter(McpUserGrant.user_id == ctx.user.id, McpUserGrant.client_id == ctx.client_id)
            .first()
        )
        if grant:
            from datetime import datetime, timezone

            grant.last_used_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        logger.exception("mcp tool log failed")
        try:
            db.rollback()
        except Exception:
            pass
    if not ok:
        record_audit_event(
            category="mcp",
            action=f"mcp.tool.{name or 'unknown'}",
            actor_user_id=ctx.user.id,
            detail={"ok": False, "code": err_code, "ms": ms},
        )


def _ctx_from_request(request: Request, db: Session) -> Optional[McpCallContext]:
    token = _bearer(request)
    if not token:
        return None
    payload = decode_mcp_access_token(token)
    if not payload:
        return None
    user = get_user_by_id(db, str(payload.get("sub")))
    if not user:
        return None
    host = hostname_of(str(request.base_url)) or "app.crecerank.com"
    return McpCallContext(
        db=db,
        user=user,
        request=fake_request(host),
        scopes=scopes_from_payload(payload),
        client_id=str(payload.get("client_id") or ""),
    )


@router.options("/mcp")
@router.options("/mcp/")
def mcp_options():
    return Response(
        status_code=204,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, MCP-Protocol-Version, Mcp-Session-Id",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS, DELETE",
        },
    )


@router.get("/mcp")
@router.get("/mcp/")
def mcp_get(request: Request):
    if not _bearer(request):
        return _unauthorized()
    # Stateless Streamable HTTP: no SSE GET stream. Spec allows 405.
    return Response(status_code=405, headers={"Allow": "POST, OPTIONS, DELETE", "MCP-Protocol-Version": PREFERRED_PROTOCOL})


@router.delete("/mcp")
@router.delete("/mcp/")
def mcp_delete():
    return Response(status_code=204)


@router.post("/mcp")
@router.post("/mcp/")
async def mcp_post(request: Request):
    token = _bearer(request)
    if not token:
        return _unauthorized()
    payload = decode_mcp_access_token(token)
    if not payload:
        return _unauthorized()

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "invalid_json"})

    db = SessionLocal()
    try:
        ctx = _ctx_from_request(request, db)
        if ctx is None:
            return _unauthorized()

        async def one(msg: dict) -> Optional[dict]:
            if not isinstance(msg, dict):
                return _jsonrpc_error(None, -32600, "Invalid Request")
            mid = msg.get("id")
            method = str(msg.get("method") or "")
            params = msg.get("params")
            if mid is None and method.startswith("notifications/"):
                _handle_method(method, params, ctx)
                return None
            try:
                result = _handle_method(method, params, ctx)
                if mid is None:
                    return None
                return _jsonrpc_result(mid, result if result is not None else {})
            except McpToolError as e:
                if e.code == "UNAUTHENTICATED":
                    return None
                if e.code == "METHOD_NOT_FOUND":
                    return _jsonrpc_error(mid, -32601, e.message)
                return _jsonrpc_error(mid, -32000, e.message, {"code": e.code})

        mcp_headers = {
            "MCP-Protocol-Version": PREFERRED_PROTOCOL,
            "Access-Control-Allow-Origin": "*",
        }
        if isinstance(body, dict) and str(body.get("method") or "") == "initialize":
            mcp_headers["Mcp-Session-Id"] = secrets.token_urlsafe(18)
        if isinstance(body, list):
            out = []
            for item in body:
                r = await one(item)
                if r is not None:
                    out.append(r)
            return JSONResponse(out, headers=mcp_headers)
        resp = await one(body)
        if resp is None:
            return Response(status_code=202, headers=mcp_headers)
        return JSONResponse(resp, headers=mcp_headers)
    finally:
        db.close()


@router.get("/llms.txt")
def serve_llms_txt():
    return PlainTextResponse(llms_txt(), media_type="text/plain; charset=utf-8")


@router.get("/robots.txt")
def serve_robots_txt():
    from app.public_chatgpt_ad_seo import render_robots_txt

    return PlainTextResponse(render_robots_txt(), media_type="text/plain; charset=utf-8")


@router.get("/mcp/openapi-tools.json")
def openapi_tools_public():
    return {"mcp_url": mcp_resource_url(), "discovery": mcp_discovery_document(), "tools": mcp_tool_list_payload()}


@router.get("/mcp/docs.md")
def docs_markdown():
    return PlainTextResponse(render_all_tools_markdown(), media_type="text/markdown; charset=utf-8")


@router.get("/mcp/docs/{tool_name}.md")
def docs_one_markdown(tool_name: str):
    t = TOOLS_BY_NAME.get(tool_name)
    if not t:
        return PlainTextResponse("Unknown tool", status_code=404)
    return PlainTextResponse(render_tool_markdown(t), media_type="text/markdown; charset=utf-8")
