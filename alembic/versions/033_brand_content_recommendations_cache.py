"""brands.content_recommendations_cache — plan de contenidos fuera de ahrefs_cache

Revision ID: 033_brand_content_rec_cache
Revises: 032_drop_trial_day13
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "033_brand_content_rec_cache"
down_revision = "032_drop_trial_day13"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("brands", sa.Column("content_recommendations_cache", JSONB, nullable=True))
    op.execute(
        """
        UPDATE brands
        SET content_recommendations_cache = ahrefs_cache->'content_plan_demo_cache'
        WHERE ahrefs_cache ? 'content_plan_demo_cache'
          AND jsonb_typeof(ahrefs_cache->'content_plan_demo_cache') = 'object'
        """
    )


def downgrade():
    op.drop_column("brands", "content_recommendations_cache")
