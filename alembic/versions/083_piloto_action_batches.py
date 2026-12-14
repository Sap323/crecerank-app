"""Batches de aprobación del piloto (cliente elige piloto vs yo).

Revision ID: 083_piloto_action_batches
Revises: 082_piloto_mail_sends
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "083_piloto_action_batches"
down_revision = "082_piloto_mail_sends"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "piloto_action_batches",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "brand_id",
            sa.String(length=36),
            sa.ForeignKey("brands.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mail_kind", sa.String(length=40), nullable=False, server_default="auditoria"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("items", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("choices", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("audit_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("to_email", sa.String(length=255), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_piloto_action_batches_brand_id", "piloto_action_batches", ["brand_id"])
    op.create_index("ix_piloto_action_batches_status", "piloto_action_batches", ["status"])
    op.create_index("ix_piloto_action_batches_token_hash", "piloto_action_batches", ["token_hash"])


def downgrade() -> None:
    op.drop_index("ix_piloto_action_batches_token_hash", table_name="piloto_action_batches")
    op.drop_index("ix_piloto_action_batches_status", table_name="piloto_action_batches")
    op.drop_index("ix_piloto_action_batches_brand_id", table_name="piloto_action_batches")
    op.drop_table("piloto_action_batches")
