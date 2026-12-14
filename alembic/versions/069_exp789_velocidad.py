"""velocidad de sitios para el experimento 8

Revision ID: 069_exp789_velocidad
Revises: 069_content_studio
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "069_exp789_velocidad"
down_revision = "069_content_studio"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exp789_velocidad_jobs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("franja", sa.String(length=16), nullable=False),
        sa.Column("progress", JSONB, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["celda_id"], ["exp789_celdas.celda_id"]),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_exp789_velocidad_jobs_celda_id", "exp789_velocidad_jobs", ["celda_id"])
    op.create_index("ix_exp789_velocidad_jobs_status", "exp789_velocidad_jobs", ["status"])
    op.create_table(
        "exp789_velocidad",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("company_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("franja", sa.String(length=16), nullable=False),
        sa.Column("fecha", sa.String(length=10), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("psi_score", sa.Float(), nullable=True),
        sa.Column("psi_lcp_ms", sa.Float(), nullable=True),
        sa.Column("psi_tbt_ms", sa.Float(), nullable=True),
        sa.Column("psi_cls", sa.Float(), nullable=True),
        sa.Column("psi_motivo", sa.Text(), nullable=True),
        sa.Column("crux_disponible", sa.Boolean(), nullable=False),
        sa.Column("crux_lcp_p75", sa.Float(), nullable=True),
        sa.Column("crux_inp_p75", sa.Float(), nullable=True),
        sa.Column("crux_cls_p75", sa.Float(), nullable=True),
        sa.Column("crux_motivo", sa.Text(), nullable=True),
        sa.Column("html_bytes", sa.Integer(), nullable=True),
        sa.Column("html_truncado", sa.Boolean(), nullable=True),
        sa.Column("timeout_ms", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["exp789_velocidad_jobs.job_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "franja", "fecha", name="uq_exp789_velocidad_company_franja_fecha"),
    )
    op.create_index("ix_exp789_velocidad_company_id", "exp789_velocidad", ["company_id"])
    op.create_index("ix_exp789_velocidad_celda_id", "exp789_velocidad", ["celda_id"])
    op.create_table(
        "exp789_ttfb",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("company_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("franja", sa.String(length=16), nullable=False),
        sa.Column("intento", sa.Integer(), nullable=False),
        sa.Column("user_agent", sa.String(length=32), nullable=False),
        sa.Column("ttfb_ms", sa.Integer(), nullable=True),
        sa.Column("timeout_alcanzado", sa.Boolean(), nullable=False),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["exp789_velocidad_jobs.job_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exp789_ttfb_job_id", "exp789_ttfb", ["job_id"])
    op.create_index("ix_exp789_ttfb_company_id", "exp789_ttfb", ["company_id"])


def downgrade() -> None:
    op.drop_index("ix_exp789_ttfb_company_id", table_name="exp789_ttfb")
    op.drop_index("ix_exp789_ttfb_job_id", table_name="exp789_ttfb")
    op.drop_table("exp789_ttfb")
    op.drop_index("ix_exp789_velocidad_celda_id", table_name="exp789_velocidad")
    op.drop_index("ix_exp789_velocidad_company_id", table_name="exp789_velocidad")
    op.drop_table("exp789_velocidad")
    op.drop_index("ix_exp789_velocidad_jobs_status", table_name="exp789_velocidad_jobs")
    op.drop_index("ix_exp789_velocidad_jobs_celda_id", table_name="exp789_velocidad_jobs")
    op.drop_table("exp789_velocidad_jobs")
