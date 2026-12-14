"""users.analysis_provider_by_brand — preferencia LLM por usuario y marca

Revision ID: 045_user_analysis_provider
Revises: 044_admin_repeat_jobs
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "045_user_analysis_provider"
down_revision = "044_admin_repeat_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("analysis_provider_by_brand", JSONB, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "analysis_provider_by_brand")
