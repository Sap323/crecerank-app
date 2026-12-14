"""Tabla piloto_mail_sends para control de mails del piloto.

Revision ID: 082_piloto_mail_sends
Revises: 081_referral_signup_plan
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "082_piloto_mail_sends"
down_revision = "081_referral_signup_plan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "piloto_mail_sends",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("brand_id", sa.String(length=36), sa.ForeignKey("brands.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mail_key", sa.String(length=40), nullable=False),
        sa.Column("to_email", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=300), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="sent"),
        sa.Column("provider_id", sa.String(length=120), nullable=True),
        sa.Column("admin_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payload_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
    )
    op.create_index("ix_piloto_mail_sends_brand_id", "piloto_mail_sends", ["brand_id"])
    op.create_index("ix_piloto_mail_sends_mail_key", "piloto_mail_sends", ["mail_key"])
    op.create_index("ix_piloto_mail_sends_status", "piloto_mail_sends", ["status"])
    op.create_index("ix_piloto_mail_sends_provider_id", "piloto_mail_sends", ["provider_id"])
    op.create_index("ix_piloto_mail_sends_admin_user_id", "piloto_mail_sends", ["admin_user_id"])
    op.create_index("ix_piloto_mail_sends_sent_at", "piloto_mail_sends", ["sent_at"])
    op.create_index("ix_piloto_mail_sends_created_at", "piloto_mail_sends", ["created_at"])
    op.create_unique_constraint(
        "uq_piloto_mail_sends_brand_key_provider",
        "piloto_mail_sends",
        ["brand_id", "mail_key", "provider_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_piloto_mail_sends_brand_key_provider", "piloto_mail_sends", type_="unique")
    op.drop_index("ix_piloto_mail_sends_created_at", table_name="piloto_mail_sends")
    op.drop_index("ix_piloto_mail_sends_sent_at", table_name="piloto_mail_sends")
    op.drop_index("ix_piloto_mail_sends_admin_user_id", table_name="piloto_mail_sends")
    op.drop_index("ix_piloto_mail_sends_provider_id", table_name="piloto_mail_sends")
    op.drop_index("ix_piloto_mail_sends_status", table_name="piloto_mail_sends")
    op.drop_index("ix_piloto_mail_sends_mail_key", table_name="piloto_mail_sends")
    op.drop_index("ix_piloto_mail_sends_brand_id", table_name="piloto_mail_sends")
    op.drop_table("piloto_mail_sends")
