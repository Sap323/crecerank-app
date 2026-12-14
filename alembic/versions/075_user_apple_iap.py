"""users: suscripción App Store (StoreKit 2)

Revision ID: 075_user_apple_iap
Revises: 074_prompt_sets
"""

from alembic import op
import sqlalchemy as sa


revision = "075_user_apple_iap"
down_revision = "074_prompt_sets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("billing_provider", sa.String(length=16), nullable=True))
    op.add_column("users", sa.Column("apple_original_transaction_id", sa.String(length=128), nullable=True))
    op.add_column("users", sa.Column("apple_product_id", sa.String(length=128), nullable=True))
    op.add_column("users", sa.Column("apple_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_users_apple_original_transaction_id",
        "users",
        ["apple_original_transaction_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_users_apple_original_transaction_id", table_name="users")
    op.drop_column("users", "apple_expires_at")
    op.drop_column("users", "apple_product_id")
    op.drop_column("users", "apple_original_transaction_id")
    op.drop_column("users", "billing_provider")
