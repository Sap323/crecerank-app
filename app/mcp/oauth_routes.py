"""OAuth 2.1 authorization server for remote MCP clients (Claude, ChatGPT, Cursor)."""
from __future__ import annotations

import hashlib
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode, urlparse, urlunparse

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.routes import get_current_user_id
from app.auth.service import get_user_by_id
from app.audit.service import record_audit_event
from app.database import get_db
from app.mcp.metadata import (
    authorization_server_metadata,
    openai_apps_challenge_token,
    protected_resource_metadata,
    www_authenticate_value,
)
from app.mcp.models import (
    McpOAuthClient,
    McpOAuthCode,
    McpOAuthPending,
    McpRefreshToken,
    McpUserGrant,
)
from app.mcp.oauth_tokens import (
    ACCESS_TOKEN_EXPIRE_SECONDS,
    REFRESH_TOKEN_EXPIRE_SECONDS,
    create_mcp_access_token,
    decode_mcp_access_token,
    scopes_from_payload,
)
from app.mcp.pkce import verify_s256
from app.mcp.redirects import is_loopback_redirect, redirect_uri_allowed
from app.mcp.urls import mcp_issuer, mcp_resource_url, mcp_spa_origin
from app.plans import has_active_subscription_access, is_platform_admin

logger = logging.getLogger(__name__)

router = APIRouter()

DEFAULT_SCOPES = ["openid", "email", "offline_access", "mcp.read", "mcp.write"]
ALLOWED_SCOPES = set(DEFAULT_SCOPES + ["mcp.destructive"])
_REGISTER_HITS: Dict[str, List[float]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parse_scopes(raw: Optional[str]) -> List[str]:
    parts = [p for p in (raw or "").split() if p]
    out = [p for p in parts if p in ALLOWED_SCOPES]
    if "mcp.read" not in out and "mcp.write" not in out:
        out.extend(["mcp.read", "mcp.write"])
    if "openid" not in out:
        out.append("openid")
    if "email" not in out:
        out.append("email")
    if "offline_access" not in out:
        out.append("offline_access")
    # unique preserve order
    seen = set()
    uniq = []
    for s in out:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def _rate_limit_register(ip: str) -> None:
    now = time.time()
    hits = [t for t in _REGISTER_HITS.get(ip, []) if now - t < 60]
    if len(hits) >= 20:
        raise HTTPException(status_code=429, detail="Too many registrations")
    hits.append(now)
    _REGISTER_HITS[ip] = hits


async def _load_cimd(client_id: str) -> Optional[dict]:
    if not client_id.lower().startswith("https://"):
        return None
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False) as client:
            r = await client.get(client_id, headers={"Accept": "application/json"})
        if r.status_code != 200:
            return None
        data = r.json()
        if not isinstance(data, dict):
            return None
        doc_id = str(data.get("client_id") or "").strip()
        if doc_id.rstrip("/") != client_id.rstrip("/"):
            logger.warning("CIMD client_id mismatch for %s", client_id[:120])
            return None
        return data
    except Exception:
        logger.exception("CIMD fetch failed")
        return None


def _upsert_client_from_metadata(db: Session, client_id: str, meta: dict, *, is_cimd: bool) -> McpOAuthClient:
    uris = meta.get("redirect_uris") or []
    if not isinstance(uris, list):
        uris = []
    uris = [str(u) for u in uris if str(u).strip()]
    row = db.query(McpOAuthClient).filter(McpOAuthClient.client_id == client_id).first()
    if not row:
        row = McpOAuthClient(client_id=client_id, redirect_uris=uris)
        db.add(row)
    row.client_name = (str(meta.get("client_name") or "")[:255] or None)
    row.token_endpoint_auth_method = str(meta.get("token_endpoint_auth_method") or "none")[:64]
    row.redirect_uris = uris
    row.grant_types = meta.get("grant_types")
    row.client_uri = (str(meta.get("client_uri") or "")[:512] or None)
    row.is_cimd = is_cimd
    db.commit()
    db.refresh(row)
    return row


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/openid-configuration")
def well_known_as():
    return authorization_server_metadata()


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
def well_known_prm():
    return protected_resource_metadata()


@router.get("/.well-known/openai-apps-challenge")
def openai_apps_challenge():
    token = openai_apps_challenge_token()
    if not token:
        raise HTTPException(status_code=404, detail="Not configured")
    return PlainTextResponse(token, media_type="text/plain")


@router.get("/.well-known/mcp.json")
def well_known_mcp_json():
    from app.mcp.install import mcp_discovery_document

    return mcp_discovery_document()


class DcrBody(BaseModel):
    client_name: Optional[str] = None
    redirect_uris: List[str] = Field(default_factory=list)
    grant_types: Optional[List[str]] = None
    response_types: Optional[List[str]] = None
    token_endpoint_auth_method: Optional[str] = "none"
    client_uri: Optional[str] = None
    application_type: Optional[str] = None


@router.post("/mcp/oauth/register")
def dcr_register(body: DcrBody, request: Request, db: Session = Depends(get_db)):
    ip = (request.client.host if request.client else "unknown")
    _rate_limit_register(ip)
    uris = [u.strip() for u in (body.redirect_uris or []) if u and u.strip()]
    if not uris:
        raise HTTPException(status_code=400, detail={"error": "invalid_redirect_uri"})
    client_id = "dcr_" + secrets.token_urlsafe(24)
    meta = {
        "client_name": body.client_name,
        "redirect_uris": uris,
        "grant_types": body.grant_types or ["authorization_code", "refresh_token"],
        "token_endpoint_auth_method": body.token_endpoint_auth_method or "none",
        "client_uri": body.client_uri,
    }
    row = _upsert_client_from_metadata(db, client_id, meta, is_cimd=False)
    return JSONResponse(
        status_code=201,
        content={
            "client_id": row.client_id,
            "client_name": row.client_name,
            "redirect_uris": row.redirect_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "client_id_issued_at": int(row.created_at.timestamp()) if row.created_at else int(time.time()),
            "client_secret_expires_at": 0,
        },
    )


async def _resolve_client(db: Session, client_id: str) -> McpOAuthClient:
    cid = (client_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail={"error": "invalid_client"})
    row = db.query(McpOAuthClient).filter(McpOAuthClient.client_id == cid).first()
    if row:
        return row
    meta = await _load_cimd(cid)
    if not meta:
        raise HTTPException(status_code=400, detail={"error": "invalid_client"})
    return _upsert_client_from_metadata(db, cid, meta, is_cimd=True)


@router.get("/mcp/oauth/authorize")
async def authorize(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Query(...),
    redirect_uri: str = Query(...),
    response_type: str = Query("code"),
    code_challenge: str = Query(...),
    code_challenge_method: str = Query("S256"),
    state: Optional[str] = Query(None),
    scope: Optional[str] = Query(None),
    resource: Optional[str] = Query(None),
):
    if response_type != "code":
        raise HTTPException(status_code=400, detail={"error": "unsupported_response_type"})
    if (code_challenge_method or "").upper() != "S256":
        raise HTTPException(status_code=400, detail={"error": "invalid_request", "error_description": "PKCE S256 required"})
    client = await _resolve_client(db, client_id)
    if not redirect_uri_allowed(redirect_uri, client.redirect_uris or []):
        raise HTTPException(status_code=400, detail={"error": "invalid_redirect_uri"})
    expected_resource = mcp_resource_url()
    res = (resource or expected_resource).rstrip("/")
    if res != expected_resource.rstrip("/"):
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_target", "error_description": f"resource must be {expected_resource}"},
        )
    pending = McpOAuthPending(
        client_id=client.client_id,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=code_challenge.strip(),
        code_challenge_method="S256",
        resource=res,
        scope=" ".join(_parse_scopes(scope)),
        expires_at=_now() + timedelta(minutes=15),
    )
    db.add(pending)
    db.commit()
    spa = mcp_spa_origin()
    dest = f"{spa}/integrations/mcp/oauth/consent?rid={pending.id}"
    return RedirectResponse(url=dest, status_code=302)


class ConsentBody(BaseModel):
    rid: str
    allow: bool
    include_destructive: bool = False


@router.get("/mcp/oauth/pending/{rid}")
def pending_info(rid: str, request: Request, db: Session = Depends(get_db)):
    row = db.query(McpOAuthPending).filter(McpOAuthPending.id == rid).first()
    if not row or _aware(row.expires_at) < _now():
        raise HTTPException(status_code=404, detail="Authorization request expired")
    client = db.query(McpOAuthClient).filter(McpOAuthClient.client_id == row.client_id).first()
    uid = get_current_user_id(request)
    user = get_user_by_id(db, uid) if uid else None
    return {
        "rid": row.id,
        "client_id": row.client_id,
        "client_name": (client.client_name if client else None) or row.client_id[:80],
        "redirect_uri": row.redirect_uri,
        "redirect_host": urlparse(row.redirect_uri).hostname,
        "loopback": is_loopback_redirect(row.redirect_uri),
        "scope": row.scope.split(),
        "resource": row.resource,
        "authenticated": bool(user),
        "email": user.email if user else None,
        "needs_subscription": bool(user) and not has_active_subscription_access(user) and not is_platform_admin(user),
    }


@router.post("/mcp/oauth/consent")
def consent(body: ConsentBody, request: Request, db: Session = Depends(get_db)):
    uid = get_current_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = get_user_by_id(db, uid)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    row = db.query(McpOAuthPending).filter(McpOAuthPending.id == body.rid).first()
    if not row or _aware(row.expires_at) < _now():
        raise HTTPException(status_code=400, detail="Authorization request expired")
    client = db.query(McpOAuthClient).filter(McpOAuthClient.client_id == row.client_id).first()

    def _redirect(params: dict) -> dict:
        parsed = urlparse(row.redirect_uri)
        q = urlencode(params)
        url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, q, parsed.fragment))
        db.delete(row)
        db.commit()
        return {"redirect_to": url}

    if not body.allow:
        params = {"error": "access_denied"}
        if row.state:
            params["state"] = row.state
        return _redirect(params)

    if not has_active_subscription_access(user) and not is_platform_admin(user):
        raise HTTPException(status_code=402, detail="Trial expired. Subscribe to connect MCP.")

    scopes = _parse_scopes(row.scope)
    if body.include_destructive and "mcp.destructive" not in scopes:
        scopes.append("mcp.destructive")
    if not body.include_destructive:
        scopes = [s for s in scopes if s != "mcp.destructive"]

    code = secrets.token_urlsafe(32)
    db.add(
        McpOAuthCode(
            code=code,
            user_id=user.id,
            client_id=row.client_id,
            redirect_uri=row.redirect_uri,
            code_challenge=row.code_challenge,
            resource=row.resource,
            scope=" ".join(scopes),
            expires_at=_now() + timedelta(minutes=10),
        )
    )
    grant = (
        db.query(McpUserGrant)
        .filter(McpUserGrant.user_id == user.id, McpUserGrant.client_id == row.client_id)
        .first()
    )
    if not grant:
        grant = McpUserGrant(user_id=user.id, client_id=row.client_id, scope=" ".join(scopes))
        db.add(grant)
    grant.client_name = (client.client_name if client else None)
    grant.scope = " ".join(scopes)
    grant.last_used_at = _now()
    record_audit_event(
        category="mcp",
        action="mcp.oauth.consent",
        actor_user_id=user.id,
        resource_type="mcp_client",
        resource_id=None,
        detail={"client_id": row.client_id[:120], "scopes": scopes, "allowed": True},
    )
    params = {"code": code, "iss": mcp_issuer()}
    if row.state:
        params["state"] = row.state
    return _redirect(params)


def _issue_tokens(db: Session, *, user_id: str, client_id: str, resource: str, scope: str) -> dict:
    scopes = scope.split()
    access = create_mcp_access_token(user_id=user_id, client_id=client_id, scopes=scopes, resource=resource)
    raw_refresh = secrets.token_urlsafe(48)
    family = str(secrets.token_hex(16))
    db.add(
        McpRefreshToken(
            token_hash=_hash_token(raw_refresh),
            family_id=family,
            user_id=user_id,
            client_id=client_id,
            resource=resource,
            scope=scope,
            expires_at=_now() + timedelta(seconds=REFRESH_TOKEN_EXPIRE_SECONDS),
        )
    )
    db.commit()
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_SECONDS,
        "refresh_token": raw_refresh,
        "scope": scope,
        "resource": resource,
    }


@router.post("/mcp/oauth/token")
async def token(
    request: Request,
    db: Session = Depends(get_db),
    grant_type: str = Form(...),
    code: Optional[str] = Form(None),
    redirect_uri: Optional[str] = Form(None),
    client_id: Optional[str] = Form(None),
    code_verifier: Optional[str] = Form(None),
    refresh_token: Optional[str] = Form(None),
    resource: Optional[str] = Form(None),
):
    expected_resource = mcp_resource_url().rstrip("/")
    content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type == "application/json":
        raise HTTPException(
            status_code=415,
            detail={
                "error": "invalid_request",
                "error_description": "token endpoint requires application/x-www-form-urlencoded",
            },
        )
    if grant_type == "authorization_code":
        if not code or not code_verifier or not client_id or not redirect_uri:
            raise HTTPException(status_code=400, detail={"error": "invalid_request"})
        row = db.query(McpOAuthCode).filter(McpOAuthCode.code == code).first()
        if not row or row.consumed_at or _aware(row.expires_at) < _now():
            raise HTTPException(status_code=400, detail={"error": "invalid_grant"})
        if row.client_id != client_id or row.redirect_uri != redirect_uri:
            raise HTTPException(status_code=400, detail={"error": "invalid_grant"})
        if not verify_s256(code_verifier, row.code_challenge):
            raise HTTPException(status_code=400, detail={"error": "invalid_grant"})
        res = (resource or row.resource).rstrip("/")
        if res != expected_resource:
            raise HTTPException(status_code=400, detail={"error": "invalid_target"})
        row.consumed_at = _now()
        db.add(row)
        db.commit()
        return _issue_tokens(db, user_id=row.user_id, client_id=row.client_id, resource=res, scope=row.scope)

    if grant_type == "refresh_token":
        if not refresh_token:
            raise HTTPException(status_code=400, detail={"error": "invalid_request"})
        th = _hash_token(refresh_token)
        old = db.query(McpRefreshToken).filter(McpRefreshToken.token_hash == th).first()
        if not old or _aware(old.expires_at) < _now():
            raise HTTPException(status_code=400, detail={"error": "invalid_grant"})
        if old.revoked_at:
            family_rows = db.query(McpRefreshToken).filter(McpRefreshToken.family_id == old.family_id).all()
            now = _now()
            for tok in family_rows:
                if not tok.revoked_at:
                    tok.revoked_at = now
            db.commit()
            raise HTTPException(status_code=400, detail={"error": "invalid_grant"})
        old.revoked_at = _now()
        family = old.family_id
        # rotate
        raw = secrets.token_urlsafe(48)
        db.add(
            McpRefreshToken(
                token_hash=_hash_token(raw),
                family_id=family,
                user_id=old.user_id,
                client_id=old.client_id,
                resource=old.resource,
                scope=old.scope,
                expires_at=_now() + timedelta(seconds=REFRESH_TOKEN_EXPIRE_SECONDS),
            )
        )
        db.commit()
        access = create_mcp_access_token(
            user_id=old.user_id,
            client_id=old.client_id,
            scopes=old.scope.split(),
            resource=old.resource,
        )
        return {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_EXPIRE_SECONDS,
            "refresh_token": raw,
            "scope": old.scope,
            "resource": old.resource,
        }

    raise HTTPException(status_code=400, detail={"error": "unsupported_grant_type"})


@router.post("/mcp/oauth/revoke")
def revoke(token: str = Form(...), db: Session = Depends(get_db)):
    th = _hash_token(token)
    row = db.query(McpRefreshToken).filter(McpRefreshToken.token_hash == th).first()
    if row and not row.revoked_at:
        row.revoked_at = _now()
        db.commit()
    return JSONResponse(status_code=200, content={})


@router.get("/mcp/oauth/userinfo")
def userinfo(request: Request, db: Session = Depends(get_db)):
    auth = (request.headers.get("Authorization") or "").strip()
    if not auth.lower().startswith("bearer "):
        return JSONResponse(
            status_code=401,
            content={"error": "invalid_token"},
            headers={"WWW-Authenticate": www_authenticate_value()},
        )
    payload = decode_mcp_access_token(auth[7:].strip())
    if not payload:
        return JSONResponse(
            status_code=401,
            content={"error": "invalid_token"},
            headers={"WWW-Authenticate": www_authenticate_value()},
        )
    user = get_user_by_id(db, str(payload.get("sub")))
    if not user:
        raise HTTPException(status_code=401, detail="invalid_token")
    return {
        "sub": user.id,
        "email": user.email,
        "email_verified": True,
        "name": user.name,
    }
