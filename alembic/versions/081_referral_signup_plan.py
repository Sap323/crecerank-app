"""Referido: plan de alta (cortesía PACS).

Revision ID: 081_referral_signup_plan
Revises: 080_referrals
"""

from alembic import op
import sqlalchemy as sa


revision = "081_referral_signup_plan"
down_revision = "080_referrals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "referral_partners",
        sa.Column("signup_plan", sa.String(length=16), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("referral_partners", "signup_plan")
