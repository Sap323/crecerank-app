"""User trial end + mock payment method fields

Revision ID: 018
Revises: 017
Create Date: 2026-03-27

"""
from alembic import op
import sqlalchemy as sa


revision = "018_user_trial_payment"
down_revision = "017_scan_execution_queue"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("payment_method_summary", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("payment_method_external_id", sa.String(128), nullable=True))


def downgrade():
    op.drop_column("users", "payment_method_external_id")
    op.drop_column("users", "payment_method_summary")
    op.drop_column("users", "trial_ends_at")
