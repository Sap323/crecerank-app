"""Cola global de ejecución de análisis (execution_status, queue_ready_at, run_started_at).

Revision ID: 017_scan_execution_queue
Revises: 016_scan_source
"""
from alembic import op
import sqlalchemy as sa

revision = "017_scan_execution_queue"
down_revision = "016_scan_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("scans")}
    if "execution_status" not in existing:
        op.add_column("scans", sa.Column("execution_status", sa.String(16), nullable=True))
    if "queue_ready_at" not in existing:
        op.add_column(
            "scans",
            sa.Column("queue_ready_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "run_started_at" not in existing:
        op.add_column(
            "scans",
            sa.Column("run_started_at", sa.DateTime(timezone=True), nullable=True),
        )

    dialect = conn.dialect.name
    if dialect == "postgresql":
        op.execute(
            """
            UPDATE scans SET execution_status = CASE
              WHEN finished_at IS NULL THEN 'queued'
              WHEN summary IS NOT NULL AND summary::jsonb ? 'error' THEN 'failed'
              ELSE 'completed'
            END
            WHERE execution_status IS NULL
            """
        )
    else:
        op.execute(
            "UPDATE scans SET execution_status = 'completed' "
            "WHERE finished_at IS NOT NULL AND execution_status IS NULL"
        )
        op.execute(
            "UPDATE scans SET execution_status = 'queued' "
            "WHERE finished_at IS NULL AND execution_status IS NULL"
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("scans")}
    for col in ("run_started_at", "queue_ready_at", "execution_status"):
        if col in existing:
            op.drop_column("scans", col)
