"""Cache JSON del panel Fuentes por scan (evita re-OpenAI al reentrar)

Revision ID: 013
Revises: 012_brand_visibility_notes
Create Date: 2026-03-11

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "013_scan_sources_analysis_cache"
down_revision = "012_brand_visibility_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scans",
        sa.Column("sources_analysis_cache", JSONB, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scans", "sources_analysis_cache")
