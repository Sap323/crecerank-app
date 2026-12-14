"""oauth_state_cache for Google OAuth without session cookie on callback

Revision ID: 014_oauth_cache
Revises: 013_scan_sources_analysis_cache
"""
from alembic import op
import sqlalchemy as sa

revision = "014_oauth_cache"
down_revision = "013_scan_sources_analysis_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "oauth_state_cache",
        sa.Column("cache_key", sa.String(384), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("cache_key"),
    )
    op.create_index("ix_oauth_state_cache_expires_at", "oauth_state_cache", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_oauth_state_cache_expires_at", table_name="oauth_state_cache")
    op.drop_table("oauth_state_cache")
