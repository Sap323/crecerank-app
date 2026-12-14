"""brands.dataforseo_panel_cache — citaciones panel (TTL, compartido entre workers)

Revision ID: 022_brand_dfs_panel
Revises: 021_brand_geo_actionables_notes
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "022_brand_dfs_panel"
down_revision = "021_brand_geo_actionables_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "brands",
        sa.Column("dataforseo_panel_cache", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("brands", "dataforseo_panel_cache")
