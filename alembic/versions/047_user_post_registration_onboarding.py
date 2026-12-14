"""users.post_registration_onboarding_completed_at

Revision ID: 047_user_post_reg_onboarding
Revises: 046_user_phone
"""

from alembic import op
import sqlalchemy as sa


revision = "047_user_post_reg_onboarding"
down_revision = "046_user_phone"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("post_registration_onboarding_completed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "post_registration_onboarding_completed_at")
