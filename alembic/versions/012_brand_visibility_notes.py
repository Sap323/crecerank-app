"""visibility_notes JSON en brands (anotaciones por scan_id en gráfica)

Revision ID: 012
Revises: 011
Create Date: 2026-03-11

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "012_brand_visibility_notes"
down_revision = "011_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "brands",
        sa.Column("visibility_notes", JSONB, nullable=True, server_default=sa.text("'{}'::jsonb")),
    )


def downgrade() -> None:
    op.drop_column("brands", "visibility_notes")
