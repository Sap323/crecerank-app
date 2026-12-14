"""content_gap_runs / keywords / serp_analysis / ideas — admin pipeline.

Revision ID: 056_content_gap
Revises: 055_brand_runs_per_llm
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "056_content_gap"
down_revision = "055_brand_runs_per_llm"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_gap_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("admin_user_id", sa.String(length=36), nullable=True),
        sa.Column("country_iso", sa.String(length=2), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("current_step", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("extra_seed_keywords", JSONB, nullable=True),
        sa.Column("cost_summary", JSONB, nullable=True),
        sa.Column("step_progress", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["admin_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_content_gap_runs_brand_id", "content_gap_runs", ["brand_id"])
    op.create_index("ix_content_gap_runs_admin_user_id", "content_gap_runs", ["admin_user_id"])
    op.create_index("ix_content_gap_runs_status", "content_gap_runs", ["status"])
    op.create_index("ix_content_gap_runs_created_at", "content_gap_runs", ["created_at"])

    op.create_table(
        "content_gap_keywords",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("keyword", sa.String(length=255), nullable=False),
        sa.Column("keyword_norm", sa.String(length=255), nullable=False),
        sa.Column("origins", JSONB, nullable=False),
        sa.Column("origin_examples", JSONB, nullable=True),
        sa.Column("approved", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("selected_for_serp", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("selected_for_ideas", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("dfseo_volume", sa.Integer(), nullable=True),
        sa.Column("dfseo_cpc", sa.Float(), nullable=True),
        sa.Column("dfseo_competition", sa.Float(), nullable=True),
        sa.Column("dfseo_cost_usd", sa.Float(), nullable=True),
        sa.Column("ahrefs_volume", sa.Integer(), nullable=True),
        sa.Column("ahrefs_cpc", sa.Float(), nullable=True),
        sa.Column("ahrefs_units", sa.Float(), nullable=True),
        sa.Column("combined_volume", sa.Integer(), nullable=True),
        sa.Column("volume_delta_pct", sa.Float(), nullable=True),
        sa.Column("rank_in_volume", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["content_gap_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "keyword_norm", name="uq_content_gap_keywords_run_norm"),
    )
    op.create_index("ix_content_gap_keywords_run_id", "content_gap_keywords", ["run_id"])

    op.create_table(
        "content_gap_serp_analysis",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("keyword_id", sa.String(length=36), nullable=False),
        sa.Column("top_10_urls", JSONB, nullable=True),
        sa.Column("avg_dr", sa.Float(), nullable=True),
        sa.Column("min_dr", sa.Float(), nullable=True),
        sa.Column("weak_domains_count", sa.Integer(), nullable=True),
        sa.Column("easy_opportunity_flag", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("opportunity_status", sa.String(length=16), nullable=True),
        sa.Column("dfseo_serp_cost_usd", sa.Float(), nullable=True),
        sa.Column("ahrefs_units", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["content_gap_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["keyword_id"], ["content_gap_keywords.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("keyword_id"),
    )
    op.create_index("ix_content_gap_serp_analysis_run_id", "content_gap_serp_analysis", ["run_id"])

    op.create_table(
        "content_gap_ideas",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("keyword_id", sa.String(length=36), nullable=False),
        sa.Column("blog", JSONB, nullable=True),
        sa.Column("video", JSONB, nullable=True),
        sa.Column("carousel", JSONB, nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["content_gap_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["keyword_id"], ["content_gap_keywords.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("keyword_id"),
    )
    op.create_index("ix_content_gap_ideas_run_id", "content_gap_ideas", ["run_id"])


def downgrade() -> None:
    op.drop_table("content_gap_ideas")
    op.drop_table("content_gap_serp_analysis")
    op.drop_table("content_gap_keywords")
    op.drop_table("content_gap_runs")
