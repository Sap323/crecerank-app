"""medición de sitios de los experimentos 7/8/9, sin LLM

Revision ID: 067_exp789_medicion
Revises: 066_exp789_runs
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "067_exp789_medicion"
down_revision = "066_exp789_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exp789_medicion_jobs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("measurement_round", sa.Integer(), nullable=False),
        sa.Column("censo_sha256", sa.String(length=64), nullable=False),
        sa.Column("progress", JSONB, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["celda_id"], ["exp789_celdas.celda_id"]),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index("ix_exp789_medicion_jobs_celda_id", "exp789_medicion_jobs", ["celda_id"])
    op.create_index("ix_exp789_medicion_jobs_status", "exp789_medicion_jobs", ["status"])
    op.create_table(
        "exp789_sitio_mediciones",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("company_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("measurement_round", sa.Integer(), nullable=False),
        sa.Column("tiene_web", sa.Boolean(), nullable=False),
        sa.Column("origen", sa.Text(), nullable=False),
        sa.Column("cohorte", sa.String(length=1), nullable=True),
        sa.Column("cohorte_motivo", sa.Text(), nullable=False),
        sa.Column("sitemap_urls", sa.Integer(), nullable=True),
        sa.Column("sitemap_truncado", sa.Boolean(), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["exp789_medicion_jobs.job_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "measurement_round", name="uq_exp789_sitio_company_round"),
    )
    op.create_index("ix_exp789_sitio_mediciones_job_id", "exp789_sitio_mediciones", ["job_id"])
    op.create_index("ix_exp789_sitio_mediciones_company_id", "exp789_sitio_mediciones", ["company_id"])
    op.create_index("ix_exp789_sitio_mediciones_celda_id", "exp789_sitio_mediciones", ["celda_id"])
    op.create_table(
        "exp789_accesos",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("company_id", sa.String(length=36), nullable=False),
        sa.Column("celda_id", sa.String(length=64), nullable=False),
        sa.Column("measurement_round", sa.Integer(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("user_agent", sa.String(length=32), nullable=False),
        sa.Column("ip_bucket", sa.String(length=32), nullable=False),
        sa.Column("intento", sa.Integer(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("body_bytes", sa.Integer(), nullable=True),
        sa.Column("response_ms", sa.Integer(), nullable=True),
        sa.Column("server", sa.Text(), nullable=True),
        sa.Column("cf_ray", sa.Text(), nullable=True),
        sa.Column("x_robots_tag", sa.Text(), nullable=True),
        sa.Column("vary", sa.Text(), nullable=True),
        sa.Column("body_hash", sa.String(length=64), nullable=True),
        sa.Column("clasificacion", sa.String(length=16), nullable=False),
        sa.Column("timeout_alcanzado", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["job_id"], ["exp789_medicion_jobs.job_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exp789_accesos_job_id", "exp789_accesos", ["job_id"])
    op.create_index("ix_exp789_accesos_company_id", "exp789_accesos", ["company_id"])


def downgrade() -> None:
    op.drop_index("ix_exp789_accesos_company_id", table_name="exp789_accesos")
    op.drop_index("ix_exp789_accesos_job_id", table_name="exp789_accesos")
    op.drop_table("exp789_accesos")
    op.drop_index("ix_exp789_sitio_mediciones_celda_id", table_name="exp789_sitio_mediciones")
    op.drop_index("ix_exp789_sitio_mediciones_company_id", table_name="exp789_sitio_mediciones")
    op.drop_index("ix_exp789_sitio_mediciones_job_id", table_name="exp789_sitio_mediciones")
    op.drop_table("exp789_sitio_mediciones")
    op.drop_index("ix_exp789_medicion_jobs_status", table_name="exp789_medicion_jobs")
    op.drop_index("ix_exp789_medicion_jobs_celda_id", table_name="exp789_medicion_jobs")
    op.drop_table("exp789_medicion_jobs")
