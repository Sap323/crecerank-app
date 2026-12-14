"""Localized seed prompts for ChatGPT ad captures.

Revision ID: 052_chatgpt_ad_seed_prompts
Revises: 051_chatgpt_ads_countries
"""

from alembic import op
import sqlalchemy as sa


revision = "052_chatgpt_ad_seed_prompts"
down_revision = "051_chatgpt_ads_countries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chatgpt_ad_seed_prompts",
        sa.Column("prompt_id", sa.String(length=64), nullable=False),
        sa.Column("pair_id", sa.String(length=64), nullable=False),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("categoria", sa.String(length=128), nullable=False),
        sa.Column("intencion", sa.String(length=128), nullable=False),
        sa.Column("ticket", sa.String(length=64), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("cadencia_dias", sa.Integer(), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("idioma", sa.String(length=16), nullable=False),
        sa.Column("bloque", sa.String(length=16), nullable=False),
        sa.CheckConstraint("cadencia_dias >= 1", name="ck_chatgpt_ad_seed_prompts_cadencia"),
        sa.CheckConstraint("char_length(country) = 2", name="ck_chatgpt_ad_seed_prompts_country"),
        sa.PrimaryKeyConstraint("prompt_id"),
        sa.UniqueConstraint(
            "country",
            "pair_id",
            name="uq_chatgpt_ad_seed_prompts_country_pair",
        ),
    )
    for column in ("pair_id", "categoria", "intencion", "activo", "country", "idioma", "bloque"):
        op.create_index(
            f"ix_chatgpt_ad_seed_prompts_{column}",
            "chatgpt_ad_seed_prompts",
            [column],
        )


def downgrade() -> None:
    op.drop_table("chatgpt_ad_seed_prompts")
