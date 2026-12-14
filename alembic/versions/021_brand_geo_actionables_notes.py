"""brands.geo_actionables_notes — notas por accionable GEO

Revision ID: 021_brand_geo_actionables_notes
Revises: 020_prompt_included_default
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "021_brand_geo_actionables_notes"
down_revision = "020_prompt_included_default"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "brands",
        sa.Column("geo_actionables_notes", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("brands", "geo_actionables_notes")
