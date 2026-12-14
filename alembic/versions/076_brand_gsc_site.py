"""brands: propiedad de Google Search Console

Revision ID: 076_brand_gsc_site
Revises: 075_user_apple_iap
"""

from alembic import op
import sqlalchemy as sa


revision = "076_brand_gsc_site"
down_revision = "075_user_apple_iap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("brands", sa.Column("gsc_site_url", sa.String(length=512), nullable=True))


def downgrade() -> None:
    op.drop_column("brands", "gsc_site_url")
