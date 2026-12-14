"""Índices para scans/scan_results/raw_responses/analysis_prompts

Las tablas solo tenían la PK: cada filtro por brand_id/scan_id hacía un
seq scan sobre decenas de MB de JSONB (scans = 81 MB) y la DB (0.1 CPU
en basic_256mb) se saturaba → panel/brands de 7-27 s en producción.

Revision ID: 041_scan_indexes
Revises: 040_deleted_prompts
"""

from alembic import op


revision = "041_scan_indexes"
down_revision = "040_deleted_prompts"
branch_labels = None
depends_on = None

_INDEXES = [
    ("ix_scans_brand_id_started_at", "scans", "(brand_id, started_at DESC)"),
    ("ix_scans_brand_id_finished_at", "scans", "(brand_id, finished_at)"),
    ("ix_scan_results_scan_id", "scan_results", "(scan_id)"),
    ("ix_scan_results_prompt_id", "scan_results", "(prompt_id)"),
    ("ix_raw_responses_scan_result_id", "raw_responses", "(scan_result_id)"),
    ("ix_analysis_prompts_brand_id", "analysis_prompts", "(brand_id)"),
    ("ix_brand_variations_brand_id", "brand_variations", "(brand_id)"),
]


def upgrade() -> None:
    for name, table, cols in _INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} {cols}")


def downgrade() -> None:
    for name, _table, _cols in _INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
