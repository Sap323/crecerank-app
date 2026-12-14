"""users.trial_day13_feedback_email_sent_at — email día 13 del trial (Resend + cron diario)

Revision ID: 031_trial_day13_email
Revises: 030_brand_ga4_property_target
"""

from alembic import op
import sqlalchemy as sa


revision = "031_trial_day13_email"
down_revision = "030_brand_ga4_property_target"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("trial_day13_feedback_email_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column("users", "trial_day13_feedback_email_sent_at")
