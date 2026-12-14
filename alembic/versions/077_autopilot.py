"""autopilot_projects / artifacts / memory / runs / llm_usage

Revision ID: 077_autopilot
Revises: 076_brand_gsc_site
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "077_autopilot"
down_revision = "076_brand_gsc_site"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "autopilot_projects",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("type", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("title", sa.String(length=280), nullable=False),
        sa.Column("brief", sa.Text(), nullable=True),
        sa.Column("why_now", sa.Text(), nullable=True),
        sa.Column("expected_outcome", sa.Text(), nullable=True),
        sa.Column("evidence", JSONB, nullable=True),
        sa.Column("already_checked", JSONB, nullable=True),
        sa.Column("steps", JSONB, nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("score_breakdown", JSONB, nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("source_check_id", sa.String(length=120), nullable=True),
        sa.Column("content_studio_keyword_id", sa.String(length=36), nullable=True),
        sa.Column("listado_url", sa.String(length=1024), nullable=True),
        sa.Column("playbook_task_id", sa.String(length=120), nullable=True),
        sa.Column("discard_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("brand_id", "code", name="uq_autopilot_projects_brand_code"),
        sa.UniqueConstraint("brand_id", "fingerprint", name="uq_autopilot_projects_brand_fp"),
    )
    op.create_index("ix_autopilot_projects_brand_id", "autopilot_projects", ["brand_id"])
    op.create_index("ix_autopilot_projects_type", "autopilot_projects", ["type"])
    op.create_index("ix_autopilot_projects_status", "autopilot_projects", ["status"])
    op.create_index("ix_autopilot_projects_score", "autopilot_projects", ["score"])
    op.create_index("ix_autopilot_projects_fingerprint", "autopilot_projects", ["fingerprint"])
    op.create_index("ix_autopilot_projects_created_at", "autopilot_projects", ["created_at"])

    op.create_table(
        "autopilot_artifacts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("payload", JSONB, nullable=True),
        sa.Column("target_url", sa.String(length=1024), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("payload_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["autopilot_projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_autopilot_artifacts_project_id", "autopilot_artifacts", ["project_id"])
    op.create_index("ix_autopilot_artifacts_kind", "autopilot_artifacts", ["kind"])
    op.create_index("ix_autopilot_artifacts_payload_hash", "autopilot_artifacts", ["payload_hash"])
    op.create_index("ix_autopilot_artifacts_created_at", "autopilot_artifacts", ["created_at"])

    op.create_table(
        "autopilot_memory",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("content", JSONB, nullable=False),
        sa.Column("source_project_id", sa.String(length=36), nullable=True),
        sa.Column("editable", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_project_id"], ["autopilot_projects.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_autopilot_memory_brand_id", "autopilot_memory", ["brand_id"])
    op.create_index("ix_autopilot_memory_kind", "autopilot_memory", ["kind"])
    op.create_index("ix_autopilot_memory_created_at", "autopilot_memory", ["created_at"])

    op.create_table(
        "autopilot_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("candidates_considered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("suggested_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_reasons", JSONB, nullable=True),
        sa.Column("tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_autopilot_runs_brand_id", "autopilot_runs", ["brand_id"])
    op.create_index("ix_autopilot_runs_kind", "autopilot_runs", ["kind"])
    op.create_index("ix_autopilot_runs_status", "autopilot_runs", ["status"])
    op.create_index("ix_autopilot_runs_started_at", "autopilot_runs", ["started_at"])

    op.create_table(
        "autopilot_llm_usage",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        sa.Column("step", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["autopilot_projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["autopilot_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_autopilot_llm_usage_brand_id", "autopilot_llm_usage", ["brand_id"])
    op.create_index("ix_autopilot_llm_usage_project_id", "autopilot_llm_usage", ["project_id"])
    op.create_index("ix_autopilot_llm_usage_run_id", "autopilot_llm_usage", ["run_id"])
    op.create_index("ix_autopilot_llm_usage_created_at", "autopilot_llm_usage", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_autopilot_llm_usage_created_at", table_name="autopilot_llm_usage")
    op.drop_index("ix_autopilot_llm_usage_run_id", table_name="autopilot_llm_usage")
    op.drop_index("ix_autopilot_llm_usage_project_id", table_name="autopilot_llm_usage")
    op.drop_index("ix_autopilot_llm_usage_brand_id", table_name="autopilot_llm_usage")
    op.drop_table("autopilot_llm_usage")

    op.drop_index("ix_autopilot_runs_started_at", table_name="autopilot_runs")
    op.drop_index("ix_autopilot_runs_status", table_name="autopilot_runs")
    op.drop_index("ix_autopilot_runs_kind", table_name="autopilot_runs")
    op.drop_index("ix_autopilot_runs_brand_id", table_name="autopilot_runs")
    op.drop_table("autopilot_runs")

    op.drop_index("ix_autopilot_memory_created_at", table_name="autopilot_memory")
    op.drop_index("ix_autopilot_memory_kind", table_name="autopilot_memory")
    op.drop_index("ix_autopilot_memory_brand_id", table_name="autopilot_memory")
    op.drop_table("autopilot_memory")

    op.drop_index("ix_autopilot_artifacts_created_at", table_name="autopilot_artifacts")
    op.drop_index("ix_autopilot_artifacts_payload_hash", table_name="autopilot_artifacts")
    op.drop_index("ix_autopilot_artifacts_kind", table_name="autopilot_artifacts")
    op.drop_index("ix_autopilot_artifacts_project_id", table_name="autopilot_artifacts")
    op.drop_table("autopilot_artifacts")

    op.drop_index("ix_autopilot_projects_created_at", table_name="autopilot_projects")
    op.drop_index("ix_autopilot_projects_fingerprint", table_name="autopilot_projects")
    op.drop_index("ix_autopilot_projects_score", table_name="autopilot_projects")
    op.drop_index("ix_autopilot_projects_status", table_name="autopilot_projects")
    op.drop_index("ix_autopilot_projects_type", table_name="autopilot_projects")
    op.drop_index("ix_autopilot_projects_brand_id", table_name="autopilot_projects")
    op.drop_table("autopilot_projects")
