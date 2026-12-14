"""users.phone and users.phone_whatsapp_notify_sent_at

Revision ID: 046_user_phone
Revises: 045_user_analysis_provider
"""

from alembic import op
import sqlalchemy as sa


revision = "046_user_phone"
down_revision = "045_user_analysis_provider"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("phone", sa.String(32), nullable=True))
    op.add_column(
        "users",
        sa.Column("phone_whatsapp_notify_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "phone_whatsapp_notify_sent_at")
    op.drop_column("users", "phone")
