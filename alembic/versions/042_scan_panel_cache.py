"""scans.panel_cache — JSONB con núcleo precalculado de GET /dashboard/panel

Revision ID: 042_scan_panel_cache
Revises: 041_scan_indexes
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "042_scan_panel_cache"
down_revision = "041_scan_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scans", sa.Column("panel_cache", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("scans", "panel_cache")
