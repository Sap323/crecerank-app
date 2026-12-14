"""ugc_mention_items.source_published_at — fecha del hilo/post, no del análisis.

Revision ID: 059_ugc_source_published_at
Revises: 058_ugc_mentions
"""
from alembic import op
import sqlalchemy as sa


revision = "059_ugc_source_published_at"
down_revision = "058_ugc_mentions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ugc_mention_items",
        sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_ugc_mention_items_source_published_at",
        "ugc_mention_items",
        ["source_published_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_ugc_mention_items_source_published_at", table_name="ugc_mention_items")
    op.drop_column("ugc_mention_items", "source_published_at")
