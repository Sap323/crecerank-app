"""MCP OAuth clients, grants, and tool-call logs.

Revision ID: 054_mcp_oauth
Revises: 053_chatgpt_ad_creative_category
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "054_mcp_oauth"
down_revision = "053_chatgpt_ad_creative_category"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_oauth_clients",
        sa.Column("client_id", sa.String(length=512), nullable=False),
        sa.Column("client_name", sa.String(length=255), nullable=True),
        sa.Column("token_endpoint_auth_method", sa.String(length=64), nullable=False, server_default="none"),
        sa.Column("redirect_uris", JSONB(), nullable=False),
        sa.Column("grant_types", JSONB(), nullable=True),
        sa.Column("client_uri", sa.String(length=512), nullable=True),
        sa.Column("is_cimd", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("client_id"),
    )
    op.create_table(
        "mcp_oauth_pending",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("client_id", sa.String(length=512), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=True),
        sa.Column("code_challenge", sa.String(length=128), nullable=False),
        sa.Column("code_challenge_method", sa.String(length=16), nullable=False, server_default="S256"),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mcp_oauth_pending_client_id", "mcp_oauth_pending", ["client_id"])
    op.create_index("ix_mcp_oauth_pending_expires_at", "mcp_oauth_pending", ["expires_at"])
    op.create_table(
        "mcp_oauth_codes",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("client_id", sa.String(length=512), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("code_challenge", sa.String(length=128), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_index("ix_mcp_oauth_codes_user_id", "mcp_oauth_codes", ["user_id"])
    op.create_index("ix_mcp_oauth_codes_expires_at", "mcp_oauth_codes", ["expires_at"])
    op.create_table(
        "mcp_refresh_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("client_id", sa.String(length=512), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_mcp_refresh_tokens_user_id", "mcp_refresh_tokens", ["user_id"])
    op.create_index("ix_mcp_refresh_tokens_family_id", "mcp_refresh_tokens", ["family_id"])
    op.create_index("ix_mcp_refresh_tokens_expires_at", "mcp_refresh_tokens", ["expires_at"])
    op.create_table(
        "mcp_user_grants",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("client_id", sa.String(length=512), nullable=False),
        sa.Column("client_name", sa.String(length=255), nullable=True),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mcp_user_grants_user_id", "mcp_user_grants", ["user_id"])
    op.create_index("ix_mcp_user_grants_client_id", "mcp_user_grants", ["client_id"])
    op.create_table(
        "mcp_tool_calls",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("client_id", sa.String(length=512), nullable=True),
        sa.Column("tool_name", sa.String(length=96), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("detail", JSONB(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mcp_tool_calls_created_at", "mcp_tool_calls", ["created_at"])
    op.create_index("ix_mcp_tool_calls_user_id", "mcp_tool_calls", ["user_id"])
    op.create_index("ix_mcp_tool_calls_tool_name", "mcp_tool_calls", ["tool_name"])


def downgrade() -> None:
    op.drop_index("ix_mcp_tool_calls_tool_name", table_name="mcp_tool_calls")
    op.drop_index("ix_mcp_tool_calls_user_id", table_name="mcp_tool_calls")
    op.drop_index("ix_mcp_tool_calls_created_at", table_name="mcp_tool_calls")
    op.drop_table("mcp_tool_calls")
    op.drop_index("ix_mcp_user_grants_client_id", table_name="mcp_user_grants")
    op.drop_index("ix_mcp_user_grants_user_id", table_name="mcp_user_grants")
    op.drop_table("mcp_user_grants")
    op.drop_index("ix_mcp_refresh_tokens_expires_at", table_name="mcp_refresh_tokens")
    op.drop_index("ix_mcp_refresh_tokens_family_id", table_name="mcp_refresh_tokens")
    op.drop_index("ix_mcp_refresh_tokens_user_id", table_name="mcp_refresh_tokens")
    op.drop_table("mcp_refresh_tokens")
    op.drop_index("ix_mcp_oauth_codes_expires_at", table_name="mcp_oauth_codes")
    op.drop_index("ix_mcp_oauth_codes_user_id", table_name="mcp_oauth_codes")
    op.drop_table("mcp_oauth_codes")
    op.drop_index("ix_mcp_oauth_pending_expires_at", table_name="mcp_oauth_pending")
    op.drop_index("ix_mcp_oauth_pending_client_id", table_name="mcp_oauth_pending")
    op.drop_table("mcp_oauth_pending")
    op.drop_table("mcp_oauth_clients")
