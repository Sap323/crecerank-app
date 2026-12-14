"""scans.citation_brand_map — cache análisis OpenAI fuentes citadas

Revision ID: 005_citation
Revises: 004_scan
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "005_citation"
down_revision = "004_scan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scans",
        sa.Column("citation_brand_map", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scans", "citation_brand_map")
