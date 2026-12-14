"""brands.geo_actionables_done — checklist manual accionables GEO

Revision ID: 019_brand_geo_actionables_done
Revises: 018_user_trial_payment
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "019_brand_geo_actionables_done"
down_revision = "018_user_trial_payment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "brands",
        sa.Column("geo_actionables_done", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("brands", "geo_actionables_done")
