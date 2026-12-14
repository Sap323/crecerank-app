"""autopilot_projects: priority_rank, pipeline fields, status length

Revision ID: 078_autopilot_pipeline
Revises: 077_autopilot
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "078_autopilot_pipeline"
down_revision = "077_autopilot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "autopilot_projects",
        "status",
        existing_type=sa.String(length=24),
        type_=sa.String(length=32),
        existing_nullable=False,
    )
    op.add_column("autopilot_projects", sa.Column("priority_rank", sa.Integer(), nullable=True))
    op.add_column("autopilot_projects", sa.Column("selected_option", JSONB(), nullable=True))
    op.add_column("autopilot_projects", sa.Column("operator_notes", sa.Text(), nullable=True))
    op.add_column("autopilot_projects", sa.Column("measurement", JSONB(), nullable=True))
    op.add_column("autopilot_projects", sa.Column("client_token_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "autopilot_projects",
        sa.Column("client_token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_autopilot_projects_priority_rank", "autopilot_projects", ["priority_rank"])
    op.create_index("ix_autopilot_projects_client_token_hash", "autopilot_projects", ["client_token_hash"])


def downgrade() -> None:
    op.drop_index("ix_autopilot_projects_client_token_hash", table_name="autopilot_projects")
    op.drop_index("ix_autopilot_projects_priority_rank", table_name="autopilot_projects")
    op.drop_column("autopilot_projects", "client_token_expires_at")
    op.drop_column("autopilot_projects", "client_token_hash")
    op.drop_column("autopilot_projects", "measurement")
    op.drop_column("autopilot_projects", "operator_notes")
    op.drop_column("autopilot_projects", "selected_option")
    op.drop_column("autopilot_projects", "priority_rank")
    op.alter_column(
        "autopilot_projects",
        "status",
        existing_type=sa.String(length=32),
        type_=sa.String(length=24),
        existing_nullable=False,
    )
