"""scans.brand_url_at_scan — URL al momento del análisis

Revision ID: 006_brand_url_scan
Revises: 005_citation
"""
from alembic import op
import sqlalchemy as sa

revision = "006_brand_url_scan"
down_revision = "005_citation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scans", sa.Column("brand_url_at_scan", sa.String(length=512), nullable=True))
    # Rellenar desde summary.brand_url (scans ya guardados con ese campo)
    op.execute(
        """
        UPDATE scans
        SET brand_url_at_scan = NULLIF(BTRIM(summary->>'brand_url'), '')
        WHERE brand_url_at_scan IS NULL
          AND summary IS NOT NULL
          AND jsonb_typeof(summary) = 'object'
          AND (summary ? 'brand_url')
        """
    )


def downgrade() -> None:
    op.drop_column("scans", "brand_url_at_scan")
