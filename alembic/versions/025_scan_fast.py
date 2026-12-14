"""scans.fast_scan — análisis rápido (menos llamadas Cloro, GEO y fuentes livianos).

Revision ID: 025_scan_fast
Revises: 024_drop_trial_notice_col
"""
from alembic import op
import sqlalchemy as sa

revision = "025_scan_fast"
down_revision = "024_drop_trial_notice_col"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("scans")}
    if "fast_scan" not in existing:
        op.add_column(
            "scans",
            sa.Column(
                "fast_scan",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("scans")}
    if "fast_scan" in existing:
        op.drop_column("scans", "fast_scan")
