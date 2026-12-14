"""Tablas del corpus de cosecha Cloro.

Revision ID: 001_corpus_initial
Revises:
"""

from alembic import op

revision = "001_corpus_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.corpus.database import CorpusBase
    import app.corpus.models  # noqa: F401

    CorpusBase.metadata.create_all(op.get_bind())


def downgrade() -> None:
    from app.corpus.database import CorpusBase
    import app.corpus.models  # noqa: F401

    CorpusBase.metadata.drop_all(op.get_bind())
