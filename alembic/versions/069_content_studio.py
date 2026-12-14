"""content_studio_runs / content_studio_keywords — admin content studio.

Revision ID: 069_content_studio
Revises: 068_exp789_citas
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "069_content_studio"
down_revision = "068_exp789_citas"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_studio_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("admin_user_id", sa.String(length=36), nullable=True),
        sa.Column("country_iso", sa.String(length=2), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("cost_summary", JSONB, nullable=True),
        sa.Column("progress", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["admin_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_content_studio_runs_brand_id", "content_studio_runs", ["brand_id"])
    op.create_index("ix_content_studio_runs_admin_user_id", "content_studio_runs", ["admin_user_id"])
    op.create_index("ix_content_studio_runs_status", "content_studio_runs", ["status"])
    op.create_index("ix_content_studio_runs_created_at", "content_studio_runs", ["created_at"])

    op.create_table(
        "content_studio_keywords",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("keyword", sa.String(length=255), nullable=False),
        sa.Column("keyword_norm", sa.String(length=255), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("volume", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("analysis", JSONB, nullable=True),
        sa.Column("article", JSONB, nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["content_studio_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "keyword_norm", name="uq_content_studio_keywords_run_norm"),
    )
    op.create_index("ix_content_studio_keywords_run_id", "content_studio_keywords", ["run_id"])
    op.create_index("ix_content_studio_keywords_status", "content_studio_keywords", ["status"])


def downgrade() -> None:
    op.drop_index("ix_content_studio_keywords_status", table_name="content_studio_keywords")
    op.drop_index("ix_content_studio_keywords_run_id", table_name="content_studio_keywords")
    op.drop_table("content_studio_keywords")
    op.drop_index("ix_content_studio_runs_created_at", table_name="content_studio_runs")
    op.drop_index("ix_content_studio_runs_status", table_name="content_studio_runs")
    op.drop_index("ix_content_studio_runs_admin_user_id", table_name="content_studio_runs")
    op.drop_index("ix_content_studio_runs_brand_id", table_name="content_studio_runs")
    op.drop_table("content_studio_runs")
