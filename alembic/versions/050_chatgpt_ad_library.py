"""ChatGPT ad library: advertisers, creatives, impressions, assets and runs.

Revision ID: 050_chatgpt_ad_library
Revises: 049_admin_gco_jobs
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB


revision = "050_chatgpt_ad_library"
down_revision = "049_admin_gco_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chatgpt_ad_assets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("mime", sa.String(length=128), nullable=False),
        sa.Column("bytes", sa.LargeBinary(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sha256"),
    )
    op.create_index("ix_chatgpt_ad_assets_sha256", "chatgpt_ad_assets", ["sha256"])

    op.create_table(
        "chatgpt_ad_advertisers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("domain", sa.String(length=253), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("favicon_asset_id", sa.String(length=36), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ads_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("countries", ARRAY(sa.String(length=2)), server_default="{}", nullable=False),
        sa.ForeignKeyConstraint(["favicon_asset_id"], ["chatgpt_ad_assets.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("domain"),
    )
    op.create_index("ix_chatgpt_ad_advertisers_domain", "chatgpt_ad_advertisers", ["domain"])
    op.create_index("ix_chatgpt_ad_advertisers_last_seen_at", "chatgpt_ad_advertisers", ["last_seen_at"])

    op.create_table(
        "chatgpt_ad_library_runs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("country_iso", sa.String(length=2), nullable=False),
        sa.Column("prompt_count", sa.Integer(), nullable=True),
        sa.Column("repetitions", sa.Integer(), nullable=True),
        sa.Column("estimated_credits", sa.Integer(), nullable=True),
        sa.Column("actual_credits", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_chatgpt_ad_library_runs_status", "chatgpt_ad_library_runs", ["status"])
    op.create_index("ix_chatgpt_ad_library_runs_created_at", "chatgpt_ad_library_runs", ["created_at"])
    op.create_index("ix_chatgpt_ad_library_runs_finished_at", "chatgpt_ad_library_runs", ["finished_at"])

    op.create_table(
        "chatgpt_ads",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("advertiser_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("dest_url_normalized", sa.Text(), nullable=False),
        sa.Column("dest_url_raw_sample", sa.Text(), nullable=False),
        sa.Column("image_asset_id", sa.String(length=36), nullable=True),
        sa.Column("image_sha256", sa.String(length=64), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("impressions_total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("impressions_rendered", sa.Integer(), server_default="0", nullable=False),
        sa.Column("prompts_seen_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.ForeignKeyConstraint(["advertiser_id"], ["chatgpt_ad_advertisers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["image_asset_id"], ["chatgpt_ad_assets.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fingerprint"),
    )
    op.create_index("ix_chatgpt_ads_fingerprint", "chatgpt_ads", ["fingerprint"])
    op.create_index("ix_chatgpt_ads_advertiser_id", "chatgpt_ads", ["advertiser_id"])
    op.create_index("ix_chatgpt_ads_image_sha256", "chatgpt_ads", ["image_sha256"])
    op.create_index("ix_chatgpt_ads_country", "chatgpt_ads", ["country"])
    op.create_index("ix_chatgpt_ads_first_seen_at", "chatgpt_ads", ["first_seen_at"])
    op.create_index("ix_chatgpt_ads_last_seen_at", "chatgpt_ads", ["last_seen_at"])
    op.create_index("ix_chatgpt_ads_status", "chatgpt_ads", ["status"])

    op.create_table(
        "chatgpt_ad_impressions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("ad_id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("prompt_id", sa.String(length=36), nullable=True),
        sa.Column("prompt_key", sa.String(length=64), nullable=False),
        sa.Column("dedupe_key", sa.String(length=64), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ads_response_index", sa.Integer(), nullable=True),
        sa.Column("rendered", sa.Boolean(), nullable=True),
        sa.Column("visibility", sa.String(length=24), nullable=True),
        sa.Column("dest_url_raw", sa.Text(), nullable=False),
        sa.Column("raw_json", JSONB, nullable=False),
        sa.ForeignKeyConstraint(["ad_id"], ["chatgpt_ads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedupe_key"),
    )
    for column in (
        "ad_id",
        "run_id",
        "prompt_id",
        "prompt_key",
        "dedupe_key",
        "country",
        "captured_at",
        "rendered",
        "visibility",
    ):
        op.create_index(f"ix_chatgpt_ad_impressions_{column}", "chatgpt_ad_impressions", [column])


def downgrade() -> None:
    op.drop_table("chatgpt_ad_impressions")
    op.drop_table("chatgpt_ads")
    op.drop_table("chatgpt_ad_library_runs")
    op.drop_table("chatgpt_ad_advertisers")
    op.drop_table("chatgpt_ad_assets")
