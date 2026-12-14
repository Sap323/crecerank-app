"""admin_bulk_prompt_jobs — historial bulk prompts admin en Postgres

Revision ID: 039_admin_bulk_jobs
Revises: 038_query_fanout_cache
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "039_admin_bulk_jobs"
down_revision = "038_query_fanout_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_bulk_prompt_jobs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("country_iso", sa.String(length=2), nullable=False),
        sa.Column("prompt_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_admin_bulk_prompt_jobs_status", "admin_bulk_prompt_jobs", ["status"])
    op.create_index("ix_admin_bulk_prompt_jobs_created_at", "admin_bulk_prompt_jobs", ["created_at"])
    op.create_index("ix_admin_bulk_prompt_jobs_finished_at", "admin_bulk_prompt_jobs", ["finished_at"])


def downgrade() -> None:
    op.drop_index("ix_admin_bulk_prompt_jobs_finished_at", table_name="admin_bulk_prompt_jobs")
    op.drop_index("ix_admin_bulk_prompt_jobs_created_at", table_name="admin_bulk_prompt_jobs")
    op.drop_index("ix_admin_bulk_prompt_jobs_status", table_name="admin_bulk_prompt_jobs")
    op.drop_table("admin_bulk_prompt_jobs")
