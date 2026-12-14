"""brands.official_name — nombre mostrado en dashboard / competidores.

Revision ID: 027_brand_official_name
Revises: 026_brand_dash_vis_override
"""
from alembic import op
import sqlalchemy as sa

revision = "027_brand_official_name"
down_revision = "026_brand_dash_vis_override"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "official_name" not in existing:
        op.add_column(
            "brands",
            sa.Column("official_name", sa.String(length=200), nullable=True),
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "official_name" in existing:
        op.drop_column("brands", "official_name")
