"""users.trial_expired_notice_sent_at — un solo email post-prueba (Resend + cron)

Revision ID: 023_trial_notice
Revises: 022_brand_dfs_panel
"""
from alembic import op
import sqlalchemy as sa

revision = "023_trial_notice"
down_revision = "022_brand_dfs_panel"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("trial_expired_notice_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "trial_expired_notice_sent_at")
