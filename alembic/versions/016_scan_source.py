"""Origen del análisis (manual vs cron diario) para idempotencia del job 6am UY.

Revision ID: 016_scan_source
Revises: 015_brand_ahrefs_cache
"""
from alembic import op
import sqlalchemy as sa

revision = "016_scan_source"
down_revision = "015_brand_ahrefs_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("scans")}
    if "source" not in existing:
        op.add_column(
            "scans",
            sa.Column("source", sa.String(32), nullable=True),
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("scans")}
    if "source" in existing:
        op.drop_column("scans", "source")
