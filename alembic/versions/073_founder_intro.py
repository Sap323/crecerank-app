"""users.founder_intro_* — mail del fundador 1 h después del alta y reserva en Cal.com

Revision ID: 073_founder_intro
Revises: 072_competitor_intel
"""
from alembic import op
import sqlalchemy as sa

revision = "073_founder_intro"
down_revision = "072_competitor_intel"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("founder_intro_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("founder_intro_booked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("founder_intro_booking_uid", sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "founder_intro_booking_uid")
    op.drop_column("users", "founder_intro_booked_at")
    op.drop_column("users", "founder_intro_sent_at")
