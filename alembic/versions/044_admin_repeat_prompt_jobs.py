"""admin_repeat_prompt_jobs — historial repeat-prompt admin en Postgres

Revision ID: 044_admin_repeat_jobs
Revises: 043_brand_geo_playbook_state
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "044_admin_repeat_jobs"
down_revision = "043_brand_geo_playbook_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_repeat_prompt_jobs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("country_iso", sa.String(length=2), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=True),
        sa.Column("run_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_admin_repeat_prompt_jobs_status", "admin_repeat_prompt_jobs", ["status"])
    op.create_index("ix_admin_repeat_prompt_jobs_created_at", "admin_repeat_prompt_jobs", ["created_at"])
    op.create_index("ix_admin_repeat_prompt_jobs_finished_at", "admin_repeat_prompt_jobs", ["finished_at"])


def downgrade() -> None:
    op.drop_index("ix_admin_repeat_prompt_jobs_finished_at", table_name="admin_repeat_prompt_jobs")
    op.drop_index("ix_admin_repeat_prompt_jobs_created_at", table_name="admin_repeat_prompt_jobs")
    op.drop_index("ix_admin_repeat_prompt_jobs_status", table_name="admin_repeat_prompt_jobs")
    op.drop_table("admin_repeat_prompt_jobs")
