"""MCP access tokens (JWT). Distinct from SPA `crecerank_access` tokens."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from jose import JWTError, jwt

from app.auth.jwt_access import _secret
from app.mcp.urls import mcp_issuer, mcp_resource_url

ALGORITHM = "HS256"
TOKEN_TYPE_CLAIM = "crecerank_mcp"
ACCESS_TOKEN_EXPIRE_SECONDS = 60 * 60  # 1 hour
REFRESH_TOKEN_EXPIRE_SECONDS = 30 * 24 * 60 * 60


def create_mcp_access_token(
    *,
    user_id: str,
    client_id: str,
    scopes: List[str],
    resource: Optional[str] = None,
) -> str:
    now = int(datetime.now(timezone.utc).timestamp())
    aud = (resource or mcp_resource_url()).rstrip("/")
    payload: Dict[str, Any] = {
        "sub": user_id,
        "iss": mcp_issuer(),
        "aud": aud,
        "exp": now + ACCESS_TOKEN_EXPIRE_SECONDS,
        "iat": now,
        "typ": TOKEN_TYPE_CLAIM,
        "client_id": client_id,
        "scope": " ".join(scopes),
    }
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


def decode_mcp_access_token(token: str, *, expected_resource: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if not token or not str(token).strip():
        return None
    aud = (expected_resource or mcp_resource_url()).rstrip("/")
    try:
        payload = jwt.decode(
            str(token).strip(),
            _secret(),
            algorithms=[ALGORITHM],
            audience=aud,
            issuer=mcp_issuer(),
        )
        if payload.get("typ") != TOKEN_TYPE_CLAIM:
            return None
        return payload
    except JWTError:
        return None


def scopes_from_payload(payload: Dict[str, Any]) -> List[str]:
    raw = payload.get("scope") or ""
    return [s for s in str(raw).split() if s]
