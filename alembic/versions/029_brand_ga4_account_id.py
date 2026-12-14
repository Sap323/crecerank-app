"""GA4: id numérico de cuenta (Admin API) para verificación en UI."""

from alembic import op
import sqlalchemy as sa


revision = "029_brand_ga4_account_id"
down_revision = "028_brand_ga4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("brands", sa.Column("ga4_account_id", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("brands", "ga4_account_id")
