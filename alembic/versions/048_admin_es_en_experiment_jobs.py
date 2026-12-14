"""admin_es_en_experiment_jobs — experimento ES vs EN (admin testing)

Revision ID: 048_admin_es_en_jobs
Revises: 047_user_post_reg_onboarding
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "048_admin_es_en_jobs"
down_revision = "047_user_post_reg_onboarding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_es_en_experiment_jobs",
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
    op.create_index("ix_admin_es_en_experiment_jobs_status", "admin_es_en_experiment_jobs", ["status"])
    op.create_index("ix_admin_es_en_experiment_jobs_created_at", "admin_es_en_experiment_jobs", ["created_at"])
    op.create_index("ix_admin_es_en_experiment_jobs_finished_at", "admin_es_en_experiment_jobs", ["finished_at"])


def downgrade() -> None:
    op.drop_index("ix_admin_es_en_experiment_jobs_finished_at", table_name="admin_es_en_experiment_jobs")
    op.drop_index("ix_admin_es_en_experiment_jobs_created_at", table_name="admin_es_en_experiment_jobs")
    op.drop_index("ix_admin_es_en_experiment_jobs_status", table_name="admin_es_en_experiment_jobs")
    op.drop_table("admin_es_en_experiment_jobs")
