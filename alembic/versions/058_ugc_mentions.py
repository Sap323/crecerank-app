"""ugc_mention_jobs / ugc_mention_items — admin UGC comment opportunities.

Revision ID: 058_ugc_mentions
Revises: 057_user_signup_attribution
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "058_ugc_mentions"
down_revision = "057_user_signup_attribution"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ugc_mention_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("admin_user_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["admin_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ugc_mention_jobs_brand_id", "ugc_mention_jobs", ["brand_id"])
    op.create_index("ix_ugc_mention_jobs_status", "ugc_mention_jobs", ["status"])
    op.create_index("ix_ugc_mention_jobs_created_at", "ugc_mention_jobs", ["created_at"])

    op.create_table(
        "ugc_mention_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=True),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("url_norm", sa.String(length=512), nullable=False),
        sa.Column("title", sa.String(length=280), nullable=True),
        sa.Column("why_it_matters", sa.Text(), nullable=True),
        sa.Column("content_summary", sa.Text(), nullable=True),
        sa.Column("existing_comments", JSONB, nullable=True),
        sa.Column("suggested_comments", JSONB, nullable=True),
        sa.Column("relevance_score", sa.Float(), nullable=True),
        sa.Column("citation_count", sa.Integer(), nullable=True),
        sa.Column("providers", JSONB, nullable=True),
        sa.Column("commented", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("commented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["ugc_mention_jobs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("brand_id", "url_norm", name="uq_ugc_mention_items_brand_url"),
    )
    op.create_index("ix_ugc_mention_items_brand_id", "ugc_mention_items", ["brand_id"])
    op.create_index("ix_ugc_mention_items_channel", "ugc_mention_items", ["channel"])
    op.create_index("ix_ugc_mention_items_commented", "ugc_mention_items", ["commented"])
    op.create_index("ix_ugc_mention_items_created_at", "ugc_mention_items", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_ugc_mention_items_created_at", table_name="ugc_mention_items")
    op.drop_index("ix_ugc_mention_items_commented", table_name="ugc_mention_items")
    op.drop_index("ix_ugc_mention_items_channel", table_name="ugc_mention_items")
    op.drop_index("ix_ugc_mention_items_brand_id", table_name="ugc_mention_items")
    op.drop_table("ugc_mention_items")
    op.drop_index("ix_ugc_mention_jobs_created_at", table_name="ugc_mention_jobs")
    op.drop_index("ix_ugc_mention_jobs_status", table_name="ugc_mention_jobs")
    op.drop_index("ix_ugc_mention_jobs_brand_id", table_name="ugc_mention_jobs")
    op.drop_table("ugc_mention_jobs")
