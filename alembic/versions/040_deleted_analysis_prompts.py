"""analysis_prompts.deleted_at — soft delete de prompts (pestaña «Borrados» e historial)

Revision ID: 040_deleted_prompts
Revises: 039_admin_bulk_jobs
"""

from alembic import op
import sqlalchemy as sa


revision = "040_deleted_prompts"
down_revision = "039_admin_bulk_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "analysis_prompts",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analysis_prompts", "deleted_at")
