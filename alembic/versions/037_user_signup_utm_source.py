"""users.signup_utm_source para atribución de registro

Revision ID: 037_user_signup_utm
Revises: 036_cloro_task_id
"""

from alembic import op
import sqlalchemy as sa


revision = "037_user_signup_utm"
down_revision = "036_cloro_task_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("signup_utm_source", sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "signup_utm_source")
