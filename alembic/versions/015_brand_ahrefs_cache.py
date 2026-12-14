"""Cache de respuesta Ahrefs por marca (actualizar solo tras análisis)

Revision ID: 015
Revises: 014_oauth_cache
Create Date: 2026-03-11

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "015_brand_ahrefs_cache"
down_revision = "014_oauth_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "ahrefs_cache" not in existing:
        op.add_column("brands", sa.Column("ahrefs_cache", JSONB, nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "ahrefs_cache" in existing:
        op.drop_column("brands", "ahrefs_cache")
