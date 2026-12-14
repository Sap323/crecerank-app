"""Referidos: partner por usuario, visitas/registros y comisiones Polar.

Revision ID: 080_referrals
Revises: 079_site_connections
"""

from alembic import op
import sqlalchemy as sa


revision = "080_referrals"
down_revision = "079_site_connections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "referral_partners",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("slug", sa.String(length=32), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("discount_type", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("discount_percent", sa.Integer(), nullable=True),
        sa.Column("discount_amount_cents", sa.Integer(), nullable=True),
        sa.Column("discount_duration", sa.String(length=16), nullable=False, server_default="once"),
        sa.Column("discount_duration_months", sa.Integer(), nullable=True),
        sa.Column("polar_discount_id", sa.String(length=64), nullable=True),
        sa.Column("polar_discount_code", sa.String(length=64), nullable=True),
        sa.Column("commission_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("commission_scope", sa.String(length=24), nullable=False, server_default="first_payment"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_referral_partners_user_id", "referral_partners", ["user_id"], unique=True)
    op.create_index("ix_referral_partners_slug", "referral_partners", ["slug"], unique=True)

    op.create_table(
        "referral_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "partner_id",
            sa.String(length=36),
            sa.ForeignKey("referral_partners.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("visitor_id", sa.String(length=64), nullable=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_referral_events_partner_id", "referral_events", ["partner_id"])
    op.create_index("ix_referral_events_user_id", "referral_events", ["user_id"])
    op.create_index(
        "uq_referral_events_click",
        "referral_events",
        ["partner_id", "visitor_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'click' AND visitor_id IS NOT NULL"),
    )
    op.create_index(
        "uq_referral_events_signup",
        "referral_events",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'signup'"),
    )
    op.create_index(
        "uq_referral_events_apple_sale",
        "referral_events",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'sale' AND source = 'apple'"),
    )

    op.create_table(
        "referral_commissions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "partner_id",
            sa.String(length=36),
            sa.ForeignKey("referral_partners.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("polar_order_id", sa.String(length=64), nullable=False),
        sa.Column("plan_code", sa.String(length=32), nullable=True),
        sa.Column("amount_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("commission_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_referral_commissions_partner_id", "referral_commissions", ["partner_id"])
    op.create_index("ix_referral_commissions_user_id", "referral_commissions", ["user_id"])
    op.create_index("ix_referral_commissions_polar_order_id", "referral_commissions", ["polar_order_id"], unique=True)

    op.add_column("users", sa.Column("referred_by_partner_id", sa.String(length=36), nullable=True))
    op.create_index("ix_users_referred_by_partner_id", "users", ["referred_by_partner_id"])
    op.create_foreign_key(
        "fk_users_referred_by_partner_id",
        "users",
        "referral_partners",
        ["referred_by_partner_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_users_referred_by_partner_id", "users", type_="foreignkey")
    op.drop_index("ix_users_referred_by_partner_id", table_name="users")
    op.drop_column("users", "referred_by_partner_id")
    op.drop_table("referral_commissions")
    op.drop_table("referral_events")
    op.drop_table("referral_partners")
