"""brand_members + brand_invites — acceso multiusuario por marca

Revision ID: 035_brand_share
Revises: 034_raw_cloro_extracts
"""

from alembic import op
import sqlalchemy as sa


revision = "035_brand_share"
down_revision = "034_raw_cloro_extracts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "brand_invites",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brands.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notify_email", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_brand_invites_brand_id", "brand_invites", ["brand_id"])
    op.create_index("ix_brand_invites_token", "brand_invites", ["token"], unique=True)

    op.create_table(
        "brand_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("brand_id", sa.String(36), sa.ForeignKey("brands.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("invited_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_brand_members_brand_id", "brand_members", ["brand_id"])
    op.create_index("ix_brand_members_user_id", "brand_members", ["user_id"])
    op.create_index("uq_brand_members_brand_user", "brand_members", ["brand_id", "user_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_brand_members_brand_user", table_name="brand_members")
    op.drop_index("ix_brand_members_user_id", table_name="brand_members")
    op.drop_index("ix_brand_members_brand_id", table_name="brand_members")
    op.drop_table("brand_members")
    op.drop_index("ix_brand_invites_token", table_name="brand_invites")
    op.drop_index("ix_brand_invites_brand_id", table_name="brand_invites")
    op.drop_table("brand_invites")
