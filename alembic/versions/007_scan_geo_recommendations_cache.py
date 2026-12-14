"""scans.geo_recommendations_cache — snapshot GEO al iniciar análisis

Revision ID: 007_geo_cache
Revises: 006_brand_url_scan
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "007_geo_cache"
down_revision = "006_brand_url_scan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scans",
        sa.Column("geo_recommendations_cache", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scans", "geo_recommendations_cache")
