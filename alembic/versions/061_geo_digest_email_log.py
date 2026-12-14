"""geo_digest_runs.email_log — envíos por tema (técnico / UGC / contenido / directorios).

Revision ID: 061_geo_digest_email_log
Revises: 060_geo_digest
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "061_geo_digest_email_log"
down_revision = "060_geo_digest"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("geo_digest_runs", sa.Column("email_log", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("geo_digest_runs", "email_log")
