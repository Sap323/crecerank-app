"""users.white_label_name / logo — membrete de la agencia en el PDF.

Revision ID: 071_user_white_label
Revises: 070_brand_gmb_profile_cache
"""
from alembic import op
import sqlalchemy as sa

revision = "071_user_white_label"
down_revision = "070_brand_gmb_profile_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("white_label_name", sa.String(length=120), nullable=True))
    op.add_column("users", sa.Column("white_label_logo", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("white_label_logo_type", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "white_label_logo_type")
    op.drop_column("users", "white_label_logo")
    op.drop_column("users", "white_label_name")
