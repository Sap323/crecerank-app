"""brands.query_fanout_cache — fan-out Cloro persistido por prompt

Revision ID: 038_query_fanout_cache
Revises: 037_user_signup_utm
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "038_query_fanout_cache"
down_revision = "037_user_signup_utm"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("brands", sa.Column("query_fanout_cache", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("brands", "query_fanout_cache")
