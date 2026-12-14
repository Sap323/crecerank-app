"""user plan, active_brand_id, prompt.included_in_scan, subscription_invoices

Revision ID: 009_plans
Revises: 008_prompt_snap
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "009_plans"
down_revision = "008_prompt_snap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("plan", sa.String(32), server_default="inicial", nullable=False))
    op.add_column("users", sa.Column("active_brand_id", sa.String(36), nullable=True))
    op.create_foreign_key(
        "fk_users_active_brand_id",
        "users",
        "brands",
        ["active_brand_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "analysis_prompts",
        sa.Column("included_in_scan", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.create_table(
        "subscription_invoices",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_number", sa.String(64), nullable=False, unique=True),
        sa.Column("plan_code", sa.String(32), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), server_default="paid", nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_subscription_invoices_user_id", "subscription_invoices", ["user_id"])

    op.execute(
        sa.text(
            "UPDATE users SET plan = 'admin' WHERE lower(trim(email)) = 'admin@example.com'"
        )
    )
    # Primera marca como activa si aún no hay
    op.execute(
        sa.text(
            """
            UPDATE users u
            SET active_brand_id = sub.bid
            FROM (
              SELECT DISTINCT ON (user_id) user_id AS uid, id AS bid
              FROM brands
              ORDER BY user_id, created_at ASC
            ) sub
            WHERE u.id = sub.uid AND u.active_brand_id IS NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_index("ix_subscription_invoices_user_id", table_name="subscription_invoices")
    op.drop_table("subscription_invoices")
    op.drop_column("analysis_prompts", "included_in_scan")
    op.drop_constraint("fk_users_active_brand_id", "users", type_="foreignkey")
    op.drop_column("users", "active_brand_id")
    op.drop_column("users", "plan")
