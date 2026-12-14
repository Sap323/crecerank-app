"""brands.gmb_profile_cache — último análisis de Google Maps por marca

Revision ID: 070_brand_gmb_profile_cache
Revises: 069_exp789_velocidad
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "070_brand_gmb_profile_cache"
down_revision = "069_exp789_velocidad"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "brands",
        sa.Column("gmb_profile_cache", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("brands", "gmb_profile_cache")
