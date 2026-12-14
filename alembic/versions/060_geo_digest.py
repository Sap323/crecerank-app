"""geo_digest_runs / geo_digest_items — digest GEO semanal (admin testing → mail).

Revision ID: 060_geo_digest
Revises: 059_ugc_source_published_at
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "060_geo_digest"
down_revision = "059_ugc_source_published_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "geo_digest_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("admin_user_id", sa.String(length=36), nullable=True),
        sa.Column("scan_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("country_iso", sa.String(length=2), nullable=True),
        sa.Column("visibility_pct", sa.Float(), nullable=True),
        sa.Column("sections", JSONB, nullable=True),
        sa.Column("step_progress", JSONB, nullable=True),
        sa.Column("cost_summary", JSONB, nullable=True),
        sa.Column("email_subject", sa.String(length=200), nullable=True),
        sa.Column("email_to", sa.String(length=255), nullable=True),
        sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email_test_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email_provider_id", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["admin_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["scan_id"], ["scans.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_geo_digest_runs_brand_id", "geo_digest_runs", ["brand_id"])
    op.create_index("ix_geo_digest_runs_admin_user_id", "geo_digest_runs", ["admin_user_id"])
    op.create_index("ix_geo_digest_runs_status", "geo_digest_runs", ["status"])
    op.create_index("ix_geo_digest_runs_created_at", "geo_digest_runs", ["created_at"])

    op.create_table(
        "geo_digest_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("brand_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("item_key", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=280), nullable=True),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payload", JSONB, nullable=True),
        sa.Column("done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("include_in_email", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["geo_digest_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "item_key", name="uq_geo_digest_items_run_key"),
    )
    op.create_index("ix_geo_digest_items_run_id", "geo_digest_items", ["run_id"])
    op.create_index("ix_geo_digest_items_brand_id", "geo_digest_items", ["brand_id"])
    op.create_index("ix_geo_digest_items_kind", "geo_digest_items", ["kind"])
    op.create_index("ix_geo_digest_items_done", "geo_digest_items", ["done"])
    op.create_index("ix_geo_digest_items_created_at", "geo_digest_items", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_geo_digest_items_created_at", table_name="geo_digest_items")
    op.drop_index("ix_geo_digest_items_done", table_name="geo_digest_items")
    op.drop_index("ix_geo_digest_items_kind", table_name="geo_digest_items")
    op.drop_index("ix_geo_digest_items_brand_id", table_name="geo_digest_items")
    op.drop_index("ix_geo_digest_items_run_id", table_name="geo_digest_items")
    op.drop_table("geo_digest_items")
    op.drop_index("ix_geo_digest_runs_created_at", table_name="geo_digest_runs")
    op.drop_index("ix_geo_digest_runs_status", table_name="geo_digest_runs")
    op.drop_index("ix_geo_digest_runs_admin_user_id", table_name="geo_digest_runs")
    op.drop_index("ix_geo_digest_runs_brand_id", table_name="geo_digest_runs")
    op.drop_table("geo_digest_runs")
