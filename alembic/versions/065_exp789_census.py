"""exp789 censo, altas, prompts y congelado sha256

Revision ID: 065_exp789_census
Revises: 064_trial_winback
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "065_exp789_census"
down_revision = "064_trial_winback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exp789_celdas",
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("ciudad", sa.String(length=64), nullable=False),
        sa.Column("pais", sa.String(length=2), nullable=False),
        sa.Column("sector", sa.String(length=64), nullable=False),
        sa.Column("sector_label", sa.String(length=128), nullable=False),
        sa.Column("geojson", JSONB, nullable=False),
        sa.Column("terminos", JSONB, nullable=False),
        sa.Column("es_piloto", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("segunda_fuente_id", sa.String(length=64), nullable=False),
        sa.Column("segunda_fuente_label", sa.String(length=256), nullable=False),
        sa.PrimaryKeyConstraint("celda_id"),
    )
    op.create_table(
        "exp789_censo_empresas",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("place_id", sa.String(length=256), nullable=True),
        sa.Column("place_ids", JSONB, nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("nombre_normalizado", sa.Text(), nullable=False),
        sa.Column("telefono", sa.Text(), nullable=False),
        sa.Column("telefono_normalizado", sa.Text(), nullable=False),
        sa.Column("direccion", sa.Text(), nullable=False),
        sa.Column("direccion_normalizada", sa.Text(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("website", sa.Text(), nullable=False),
        sa.Column("tiene_web", sa.Boolean(), nullable=False),
        sa.Column("business_status", sa.String(length=32), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=True),
        sa.Column("cerrado", sa.Boolean(), nullable=True),
        sa.Column("direccion_dentro_poligono", sa.Boolean(), nullable=True),
        sa.Column("atencion_al_publico", sa.Boolean(), nullable=True),
        sa.Column("fuentes", JSONB, nullable=False),
        sa.Column("dedupe_key", sa.String(length=900), nullable=False),
        sa.Column("inclusion_motivo", sa.Text(), nullable=False),
        sa.Column("places_raw", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["celda_id"], ["exp789_celdas.celda_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exp789_censo_empresas_celda_id", "exp789_censo_empresas", ["celda_id"])
    op.create_index("ix_exp789_censo_empresas_celda_place", "exp789_censo_empresas", ["celda_id", "place_id"])
    op.create_index("ix_exp789_censo_empresas_dedupe", "exp789_censo_empresas", ["celda_id", "dedupe_key"])
    op.create_table(
        "exp789_censo_altas",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("place_id", sa.String(length=256), nullable=True),
        sa.Column("place_ids", JSONB, nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("nombre_normalizado", sa.Text(), nullable=False),
        sa.Column("telefono", sa.Text(), nullable=False),
        sa.Column("telefono_normalizado", sa.Text(), nullable=False),
        sa.Column("direccion", sa.Text(), nullable=False),
        sa.Column("direccion_normalizada", sa.Text(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("website", sa.Text(), nullable=False),
        sa.Column("tiene_web", sa.Boolean(), nullable=False),
        sa.Column("business_status", sa.String(length=32), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=True),
        sa.Column("cerrado", sa.Boolean(), nullable=True),
        sa.Column("direccion_dentro_poligono", sa.Boolean(), nullable=True),
        sa.Column("atencion_al_publico", sa.Boolean(), nullable=True),
        sa.Column("fuentes", JSONB, nullable=False),
        sa.Column("dedupe_key", sa.String(length=900), nullable=False),
        sa.Column("inclusion_motivo", sa.Text(), nullable=False),
        sa.Column("places_raw", JSONB, nullable=True),
        sa.Column("motivo_alta", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["celda_id"], ["exp789_celdas.celda_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exp789_censo_altas_celda_id", "exp789_censo_altas", ["celda_id"])
    op.create_index("ix_exp789_censo_altas_celda_place", "exp789_censo_altas", ["celda_id", "place_id"])
    op.create_table(
        "exp789_prompts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("prompt_id", sa.String(length=64), nullable=False),
        sa.Column("tipo", sa.String(length=32), nullable=False),
        sa.Column("persona", sa.Text(), nullable=False),
        sa.Column("prompt_es", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["celda_id"], ["exp789_celdas.celda_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("celda_id", "prompt_id", name="uq_exp789_prompts_celda_prompt"),
    )
    op.create_index("ix_exp789_prompts_celda_id", "exp789_prompts", ["celda_id"])
    op.create_table(
        "exp789_congelados",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("frozen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kind", "celda_id", name="uq_exp789_congelados_kind_celda"),
    )
    op.create_table(
        "exp789_censo_jobs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("progress", JSONB, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["celda_id"], ["exp789_celdas.celda_id"]),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_exp789_censo_jobs_celda_id", "exp789_censo_jobs", ["celda_id"])
    op.create_index("ix_exp789_censo_jobs_status", "exp789_censo_jobs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_exp789_censo_jobs_status", table_name="exp789_censo_jobs")
    op.drop_index("ix_exp789_censo_jobs_celda_id", table_name="exp789_censo_jobs")
    op.drop_table("exp789_censo_jobs")
    op.drop_table("exp789_congelados")
    op.drop_index("ix_exp789_prompts_celda_id", table_name="exp789_prompts")
    op.drop_table("exp789_prompts")
    op.drop_index("ix_exp789_censo_altas_celda_place", table_name="exp789_censo_altas")
    op.drop_index("ix_exp789_censo_altas_celda_id", table_name="exp789_censo_altas")
    op.drop_table("exp789_censo_altas")
    op.drop_index("ix_exp789_censo_empresas_dedupe", table_name="exp789_censo_empresas")
    op.drop_index("ix_exp789_censo_empresas_celda_place", table_name="exp789_censo_empresas")
    op.drop_index("ix_exp789_censo_empresas_celda_id", table_name="exp789_censo_empresas")
    op.drop_table("exp789_censo_empresas")
    op.drop_table("exp789_celdas")
