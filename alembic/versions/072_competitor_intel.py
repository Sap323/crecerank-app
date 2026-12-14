"""competitor_intel_runs — admin testing de competidores.

Revision ID: 072_competitor_intel
Revises: 071_user_white_label
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "072_competitor_intel"
down_revision = "071_user_white_label"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "competitor_intel_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("admin_user_id", sa.String(length=36), nullable=True),
        sa.Column("country_iso", sa.String(length=2), nullable=False),
        sa.Column("category", sa.String(length=160), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("progress", JSONB, nullable=True),
        sa.Column("result", JSONB, nullable=True),
        sa.Column("cost_summary", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["admin_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_competitor_intel_runs_brand_id", "competitor_intel_runs", ["brand_id"])
    op.create_index("ix_competitor_intel_runs_admin_user_id", "competitor_intel_runs", ["admin_user_id"])
    op.create_index("ix_competitor_intel_runs_status", "competitor_intel_runs", ["status"])
    op.create_index("ix_competitor_intel_runs_created_at", "competitor_intel_runs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_competitor_intel_runs_created_at", table_name="competitor_intel_runs")
    op.drop_index("ix_competitor_intel_runs_status", table_name="competitor_intel_runs")
    op.drop_index("ix_competitor_intel_runs_admin_user_id", table_name="competitor_intel_runs")
    op.drop_index("ix_competitor_intel_runs_brand_id", table_name="competitor_intel_runs")
    op.drop_table("competitor_intel_runs")
