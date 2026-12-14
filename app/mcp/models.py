"""OAuth clients, pending authorizations, codes, refresh tokens, and MCP call logs."""
from __future__ import annotations

import uuid
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.database import Base


class McpOAuthClient(Base):
    __tablename__ = "mcp_oauth_clients"

    client_id = Column(String(512), primary_key=True)
    client_name = Column(String(255), nullable=True)
    token_endpoint_auth_method = Column(String(64), nullable=False, server_default="none")
    redirect_uris = Column(JSONB, nullable=False)
    grant_types = Column(JSONB, nullable=True)
    client_uri = Column(String(512), nullable=True)
    is_cimd = Column(Boolean, nullable=False, server_default="false")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class McpOAuthPending(Base):
    """Browser consent session between /authorize and Allow/Deny."""

    __tablename__ = "mcp_oauth_pending"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = Column(String(512), nullable=False, index=True)
    redirect_uri = Column(Text, nullable=False)
    state = Column(Text, nullable=True)
    code_challenge = Column(String(128), nullable=False)
    code_challenge_method = Column(String(16), nullable=False, server_default="S256")
    resource = Column(Text, nullable=False)
    scope = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)


class McpOAuthCode(Base):
    __tablename__ = "mcp_oauth_codes"

    code = Column(String(64), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id = Column(String(512), nullable=False)
    redirect_uri = Column(Text, nullable=False)
    code_challenge = Column(String(128), nullable=False)
    resource = Column(Text, nullable=False)
    scope = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    consumed_at = Column(DateTime(timezone=True), nullable=True)


class McpRefreshToken(Base):
    __tablename__ = "mcp_refresh_tokens"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    family_id = Column(String(36), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id = Column(String(512), nullable=False)
    resource = Column(Text, nullable=False)
    scope = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class McpUserGrant(Base):
    """Perfil: clients the user has authorized."""

    __tablename__ = "mcp_user_grants"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id = Column(String(512), nullable=False, index=True)
    client_name = Column(String(255), nullable=True)
    scope = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_used_at = Column(DateTime(timezone=True), nullable=True)


class McpToolCall(Base):
    __tablename__ = "mcp_tool_calls"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    client_id = Column(String(512), nullable=True)
    tool_name = Column(String(96), nullable=False, index=True)
    ok = Column(Boolean, nullable=False, server_default="true")
    error_code = Column(String(64), nullable=True)
    latency_ms = Column(Integer, nullable=True)
    detail = Column(JSONB, nullable=True)
