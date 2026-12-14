"""users.trial_*_nudge_sent_at — mails al vencer la prueba

Revision ID: 064_trial_winback
Revises: 063_no_brand_nudge
"""
from alembic import op
import sqlalchemy as sa

revision = "064_trial_winback"
down_revision = "063_no_brand_nudge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("trial_ending_nudge_sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("trial_expired_d2_nudge_sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("trial_expired_d14_nudge_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "trial_expired_d14_nudge_sent_at")
    op.drop_column("users", "trial_expired_d2_nudge_sent_at")
    op.drop_column("users", "trial_ending_nudge_sent_at")
