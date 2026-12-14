"""drop users.trial_day13_feedback_email_sent_at (feedback día 13 vía MailerLite)

Revision ID: 032_drop_trial_day13
Revises: 031_trial_day13_email
"""

from alembic import op
import sqlalchemy as sa


revision = "032_drop_trial_day13"
down_revision = "031_trial_day13_email"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column("users", "trial_day13_feedback_email_sent_at")


def downgrade():
    op.add_column(
        "users",
        sa.Column("trial_day13_feedback_email_sent_at", sa.DateTime(timezone=True), nullable=True),
    )
