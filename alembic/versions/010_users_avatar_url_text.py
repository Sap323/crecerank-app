"""users.avatar_url → TEXT (URLs largas de Google OAuth)

Revision ID: 010_avatar_url_text
Revises: 009_plans
"""
from alembic import op
import sqlalchemy as sa

revision = "010_avatar_url_text"
down_revision = "009_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "avatar_url",
        existing_type=sa.String(512),
        type_=sa.Text(),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.execute(
        "UPDATE users SET avatar_url = left(avatar_url, 512) WHERE avatar_url IS NOT NULL AND length(avatar_url) > 512"
    )
    op.alter_column(
        "users",
        "avatar_url",
        existing_type=sa.Text(),
        type_=sa.String(512),
        existing_nullable=True,
    )
