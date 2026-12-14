"""email_deliveries — envíos Resend + eventos (entregado / abierto / clic / rebote / queja).

Revision ID: 062_email_deliveries
Revises: 061_geo_digest_email_log
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "062_email_deliveries"
down_revision = "061_geo_digest_email_log"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_deliveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider", sa.String(24), nullable=False, server_default="resend"),
        sa.Column("provider_id", sa.String(120), nullable=False),
        sa.Column("template", sa.String(64), nullable=True),
        sa.Column("topic", sa.String(64), nullable=True),
        sa.Column("brand_id", sa.String(36), nullable=True),
        sa.Column("to_email", sa.String(255), nullable=True),
        sa.Column("subject", sa.String(300), nullable=True),
        sa.Column("is_test", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("last_event", sa.String(32), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("clicked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bounced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("complained_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("open_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("click_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("events", JSONB, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_email_deliveries_provider_id", "email_deliveries", ["provider_id"], unique=True)
    for col in ("template", "topic", "brand_id", "to_email", "last_event", "sent_at"):
        op.create_index(f"ix_email_deliveries_{col}", "email_deliveries", [col])


def downgrade() -> None:
    op.drop_table("email_deliveries")
