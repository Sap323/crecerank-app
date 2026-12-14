"""scans.analysis_prompt_text_at_scan — snapshot de prompt(s) al iniciar análisis

Revision ID: 008_prompt_snap
Revises: 007_geo_cache
"""
from alembic import op
import sqlalchemy as sa

revision = "008_prompt_snap"
down_revision = "007_geo_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scans",
        sa.Column("analysis_prompt_text_at_scan", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scans", "analysis_prompt_text_at_scan")
