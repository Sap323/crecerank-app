"""raw_responses.cloro_task_id + cloro_request_id — soporte Cloro async (Fase 3)

Revision ID: 036_cloro_task_id
Revises: 035_brand_share
"""

from alembic import op
import sqlalchemy as sa


revision = "036_cloro_task_id"
down_revision = "035_brand_share"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("raw_responses", sa.Column("cloro_task_id", sa.String(64), nullable=True))
    op.add_column("raw_responses", sa.Column("cloro_request_id", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("raw_responses", "cloro_request_id")
    op.drop_column("raw_responses", "cloro_task_id")
