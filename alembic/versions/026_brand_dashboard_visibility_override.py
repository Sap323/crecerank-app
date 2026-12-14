"""brands.dashboard_visibility_override_pct — visibilidad manual (solo Admin) en dashboard.

Revision ID: 026_brand_dash_vis_override
Revises: 025_scan_fast
"""
from alembic import op
import sqlalchemy as sa

revision = "026_brand_dash_vis_override"
down_revision = "025_scan_fast"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "dashboard_visibility_override_pct" not in existing:
        op.add_column(
            "brands",
            sa.Column("dashboard_visibility_override_pct", sa.Float(), nullable=True),
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "dashboard_visibility_override_pct" in existing:
        op.drop_column("brands", "dashboard_visibility_override_pct")
