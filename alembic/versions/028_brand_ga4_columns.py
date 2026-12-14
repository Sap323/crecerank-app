"""GA4 OAuth: refresh token cifrado y property id por marca."""

from alembic import op
import sqlalchemy as sa


revision = "028_brand_ga4"
down_revision = "027_brand_official_name"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("brands", sa.Column("ga4_refresh_token_enc", sa.Text(), nullable=True))
    op.add_column("brands", sa.Column("ga4_property_id", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("brands", "ga4_property_id")
    op.drop_column("brands", "ga4_refresh_token_enc")
