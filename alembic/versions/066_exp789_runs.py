"""exp789 corridas de ChatGPT, Gemini y AI Overview

Revision ID: 066_exp789_runs
Revises: 065_exp789_census
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "066_exp789_runs"
down_revision = "065_exp789_census"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exp789_runs",
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("censo_sha256", sa.String(length=64), nullable=False),
        sa.Column("prompts_sha256", sa.String(length=64), nullable=False),
        sa.Column("progress", JSONB, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["celda_id"], ["exp789_celdas.celda_id"]),
        sa.PrimaryKeyConstraint("run_id"),
    )
    op.create_index("ix_exp789_runs_celda_id", "exp789_runs", ["celda_id"])
    op.create_index("ix_exp789_runs_status", "exp789_runs", ["status"])
    op.create_table(
        "exp789_run_results",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("prompt_id", sa.String(length=64), nullable=False),
        sa.Column("experiment", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("menciones", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["exp789_runs.run_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "prompt_id", "experiment", name="uq_exp789_run_prompt_experiment"),
    )
    op.create_index("ix_exp789_run_results_run_id", "exp789_run_results", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_exp789_run_results_run_id", table_name="exp789_run_results")
    op.drop_table("exp789_run_results")
    op.drop_index("ix_exp789_runs_status", table_name="exp789_runs")
    op.drop_index("ix_exp789_runs_celda_id", table_name="exp789_runs")
    op.drop_table("exp789_runs")
