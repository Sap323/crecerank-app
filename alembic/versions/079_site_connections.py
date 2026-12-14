"""site_connections for WordPress / CMS Autopilot

Revision ID: 079_site_connections
Revises: 078_autopilot_pipeline
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "079_site_connections"
down_revision = "078_autopilot_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "site_connections",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("brand_id", sa.String(length=36), sa.ForeignKey("brands.id", ondelete="CASCADE"), nullable=False),
        sa.Column("platform", sa.String(length=24), nullable=False, server_default="wordpress"),
        sa.Column("site_url", sa.String(length=512), nullable=False),
        sa.Column("username", sa.String(length=190), nullable=False),
        sa.Column("secret_enc", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="connected"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("meta", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("brand_id", "platform", name="uq_site_connections_brand_platform"),
    )
    op.create_index("ix_site_connections_brand_id", "site_connections", ["brand_id"])
    op.create_index("ix_site_connections_platform", "site_connections", ["platform"])
    op.create_index("ix_site_connections_status", "site_connections", ["status"])
    op.create_index("ix_site_connections_created_at", "site_connections", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_site_connections_created_at", table_name="site_connections")
    op.drop_index("ix_site_connections_status", table_name="site_connections")
    op.drop_index("ix_site_connections_platform", table_name="site_connections")
    op.drop_index("ix_site_connections_brand_id", table_name="site_connections")
    op.drop_table("site_connections")
