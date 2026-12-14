"""Creative-derived category for ChatGPT ads.

Revision ID: 053_chatgpt_ad_creative_category
Revises: 052_chatgpt_ad_seed_prompts
"""

from alembic import op
import sqlalchemy as sa


revision = "053_chatgpt_ad_creative_category"
down_revision = "052_chatgpt_ad_seed_prompts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chatgpt_ads",
        sa.Column(
            "category",
            sa.String(length=128),
            server_default="otros",
            nullable=False,
        ),
    )
    op.create_index("ix_chatgpt_ads_category", "chatgpt_ads", ["category"])


def downgrade() -> None:
    op.drop_index("ix_chatgpt_ads_category", table_name="chatgpt_ads")
    op.drop_column("chatgpt_ads", "category")
