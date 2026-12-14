"""brands.runs_per_llm — corridas por prompt×LLM (plan Admin).

Revision ID: 055_brand_runs_per_llm
Revises: 054_mcp_oauth
"""
from alembic import op
import sqlalchemy as sa

revision = "055_brand_runs_per_llm"
down_revision = "054_mcp_oauth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "runs_per_llm" not in existing:
        op.add_column("brands", sa.Column("runs_per_llm", sa.Integer(), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    existing = {c["name"] for c in insp.get_columns("brands")}
    if "runs_per_llm" in existing:
        op.drop_column("brands", "runs_per_llm")
