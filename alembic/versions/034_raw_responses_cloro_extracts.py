"""raw_responses.cloro_extracts — mapas, productos, videos/ads AI Overview, Perplexity travel/shopping

Revision ID: 034_raw_cloro_extracts
Revises: 033_brand_content_rec_cache
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "034_raw_cloro_extracts"
down_revision = "033_brand_content_rec_cache"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("raw_responses", sa.Column("cloro_extracts", JSONB, nullable=True))


def downgrade():
    op.drop_column("raw_responses", "cloro_extracts")
