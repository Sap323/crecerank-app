"""brands.geo_business_opportunities_cache — oportunidades de negocio por marca

Revision ID: 085_brand_geo_biz_opp_cache
Revises: 084_piloto_batch_admin_actions
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "085_brand_geo_biz_opp_cache"
down_revision = "084_piloto_batch_admin_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "brands",
        sa.Column("geo_business_opportunities_cache", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("brands", "geo_business_opportunities_cache")
