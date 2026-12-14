"""GA4: ID de propiedad deseado (manual) si la detección por URL de marca falla."""

from alembic import op
import sqlalchemy as sa


revision = "030_brand_ga4_property_target"
down_revision = "029_brand_ga4_account_id"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("brands", sa.Column("ga4_property_id_target", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("brands", "ga4_property_id_target")
