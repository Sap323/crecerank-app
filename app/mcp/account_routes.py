"""User-facing MCP grants and call logs (Perfil)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.routes import get_current_user
from app.auth.models import User
from app.audit.service import record_audit_event
from app.database import get_db
from app.mcp.install import mcp_discovery_document
from app.mcp.models import McpRefreshToken, McpToolCall, McpUserGrant

router = APIRouter()


@router.get("/mcp/account/discovery")
def account_discovery():
    return mcp_discovery_document()


@router.get("/mcp/account/grants")
def list_grants(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (
        db.query(McpUserGrant)
        .filter(McpUserGrant.user_id == user.id)
        .order_by(McpUserGrant.created_at.desc())
        .all()
    )
    return {
        "grants": [
            {
                "id": r.id,
                "client_id": r.client_id,
                "client_name": r.client_name or r.client_id[:80],
                "scope": (r.scope or "").split(),
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "last_used_at": r.last_used_at.isoformat() if r.last_used_at else None,
            }
            for r in rows
        ]
    }


@router.delete("/mcp/account/grants/{grant_id}")
def revoke_grant(grant_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(McpUserGrant).filter(McpUserGrant.id == grant_id, McpUserGrant.user_id == user.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="No encontrado")
    now = datetime.now(timezone.utc)
    tokens = (
        db.query(McpRefreshToken)
        .filter(McpRefreshToken.user_id == user.id, McpRefreshToken.client_id == row.client_id)
        .all()
    )
    for t in tokens:
        if not t.revoked_at:
            t.revoked_at = now
    db.delete(row)
    db.commit()
    record_audit_event(
        category="mcp",
        action="mcp.oauth.revoke",
        actor_user_id=user.id,
        detail={"client_id": row.client_id[:120]},
    )
    return {"ok": True}


@router.get("/mcp/account/calls")
def list_calls(db: Session = Depends(get_db), user: User = Depends(get_current_user), limit: int = 50):
    lim = max(1, min(int(limit or 50), 200))
    rows = (
        db.query(McpToolCall)
        .filter(McpToolCall.user_id == user.id)
        .order_by(McpToolCall.created_at.desc())
        .limit(lim)
        .all()
    )
    return {
        "calls": [
            {
                "id": r.id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "tool_name": r.tool_name,
                "ok": r.ok,
                "error_code": r.error_code,
                "latency_ms": r.latency_ms,
                "client_id": r.client_id,
            }
            for r in rows
        ]
    }
