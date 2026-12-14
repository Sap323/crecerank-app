"""Admin actions on piloto batches + audience tag.

Revision ID: 084_piloto_batch_admin_actions
Revises: 083_piloto_action_batches
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "084_piloto_batch_admin_actions"
down_revision = "083_piloto_action_batches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "piloto_action_batches",
        sa.Column("audience", sa.String(length=24), nullable=True),
    )
    op.add_column(
        "piloto_action_batches",
        sa.Column("admin_actions", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("piloto_action_batches", "admin_actions")
    op.drop_column("piloto_action_batches", "audience")
