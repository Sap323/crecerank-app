"""Registra la prueba manual para que cualquier proceso vea que está en curso.

Revision ID: 002_manual_runs
Revises: 001_corpus_initial
"""

from alembic import op

revision = "002_manual_runs"
down_revision = "001_corpus_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.corpus.database import CorpusBase
    import app.corpus.models  # noqa: F401

    CorpusBase.metadata.create_all(op.get_bind())


def downgrade() -> None:
    op.drop_table("corpus_manual_runs")
