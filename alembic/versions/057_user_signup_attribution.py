"""users: utm medium/campaign/content + referrer de registro

Revision ID: 057_user_signup_attribution
Revises: 056_content_gap
"""

from alembic import op
import sqlalchemy as sa


revision = "057_user_signup_attribution"
down_revision = "056_content_gap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("signup_utm_medium", sa.String(length=120), nullable=True))
    op.add_column("users", sa.Column("signup_utm_campaign", sa.String(length=120), nullable=True))
    op.add_column("users", sa.Column("signup_utm_content", sa.String(length=120), nullable=True))
    op.add_column("users", sa.Column("signup_referrer", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "signup_referrer")
    op.drop_column("users", "signup_utm_content")
    op.drop_column("users", "signup_utm_campaign")
    op.drop_column("users", "signup_utm_medium")
