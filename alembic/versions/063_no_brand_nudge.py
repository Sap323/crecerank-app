"""users.no_brand_nudge_sent_at / no_brand_nudge_kind — mails a cuentas sin marca

Revision ID: 063_no_brand_nudge
Revises: 062_email_deliveries
"""
from alembic import op
import sqlalchemy as sa

revision = "063_no_brand_nudge"
down_revision = "062_email_deliveries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("no_brand_nudge_sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("no_brand_nudge_kind", sa.String(32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "no_brand_nudge_kind")
    op.drop_column("users", "no_brand_nudge_sent_at")
