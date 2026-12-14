"""analysis_prompts.included_in_scan default false (nuevas filas; admin desmarca por defecto).

Revision ID: 020_prompt_included_default (≤32 chars: alembic_version.version_num)
Revises: 019_brand_geo_actionables_done
Create Date: 2026-03-30

"""
from alembic import op
import sqlalchemy as sa

revision = "020_prompt_included_default"
down_revision = "019_brand_geo_actionables_done"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "analysis_prompts",
        "included_in_scan",
        server_default=sa.text("false"),
        existing_type=sa.Boolean(),
        existing_nullable=False,
    )


def downgrade():
    op.alter_column(
        "analysis_prompts",
        "included_in_scan",
        server_default=sa.text("true"),
        existing_type=sa.Boolean(),
        existing_nullable=False,
    )
