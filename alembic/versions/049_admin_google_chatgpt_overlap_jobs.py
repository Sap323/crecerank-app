"""admin_google_chatgpt_overlap_jobs — Experimento 5 Google vs ChatGPT (admin testing)

Revision ID: 049_admin_gco_jobs
Revises: 048_admin_es_en_jobs
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "049_admin_gco_jobs"
down_revision = "048_admin_es_en_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_google_chatgpt_overlap_jobs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("experiment_label", sa.String(length=128), nullable=True),
        sa.Column("pair_count", sa.Integer(), nullable=True),
        sa.Column("task_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index(
        "ix_admin_google_chatgpt_overlap_jobs_status",
        "admin_google_chatgpt_overlap_jobs",
        ["status"],
    )
    op.create_index(
        "ix_admin_google_chatgpt_overlap_jobs_created_at",
        "admin_google_chatgpt_overlap_jobs",
        ["created_at"],
    )
    op.create_index(
        "ix_admin_google_chatgpt_overlap_jobs_finished_at",
        "admin_google_chatgpt_overlap_jobs",
        ["finished_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_admin_google_chatgpt_overlap_jobs_finished_at",
        table_name="admin_google_chatgpt_overlap_jobs",
    )
    op.drop_index(
        "ix_admin_google_chatgpt_overlap_jobs_created_at",
        table_name="admin_google_chatgpt_overlap_jobs",
    )
    op.drop_index(
        "ix_admin_google_chatgpt_overlap_jobs_status",
        table_name="admin_google_chatgpt_overlap_jobs",
    )
    op.drop_table("admin_google_chatgpt_overlap_jobs")
