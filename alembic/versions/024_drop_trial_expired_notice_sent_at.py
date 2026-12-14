"""drop users.trial_expired_notice_sent_at (email post-prueba retirado)

Revision ID: 024_drop_trial_notice_col
Revises: 023_trial_notice
"""
from alembic import op
import sqlalchemy as sa

revision = "024_drop_trial_notice_col"
down_revision = "023_trial_notice"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("users", "trial_expired_notice_sent_at")


def downgrade() -> None:
    op.add_column(
        "users",
        sa.Column("trial_expired_notice_sent_at", sa.DateTime(timezone=True), nullable=True),
    )
