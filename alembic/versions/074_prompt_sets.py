"""prompt_set en analysis_prompts y scans (primario / secundario)

Revision ID: 074_prompt_sets
Revises: 073_founder_intro
"""
from alembic import op
import sqlalchemy as sa


revision = "074_prompt_sets"
down_revision = "073_founder_intro"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "analysis_prompts",
        sa.Column(
            "prompt_set",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'primary'"),
        ),
    )
    op.add_column(
        "scans",
        sa.Column(
            "prompt_set",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'primary'"),
        ),
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_scans_brand_prompt_set_started_at "
        "ON scans (brand_id, prompt_set, started_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_scans_brand_prompt_set_started_at")
    op.drop_column("scans", "prompt_set")
    op.drop_column("analysis_prompts", "prompt_set")
