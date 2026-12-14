"""Tablas del corpus. Viven en CorpusBase, fuera de las migraciones del web."""

from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.corpus.database import CorpusBase


def _json():
    return JSON().with_variant(JSONB(), "postgresql")


def _uuid() -> str:
    return str(uuid.uuid4())


class CorpusCity(CorpusBase):
    __tablename__ = "corpus_cities"

    slug = Column(String(64), primary_key=True)
    name = Column(String(128), nullable=False)
    country_iso = Column(String(2), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False)


class CorpusRubro(CorpusBase):
    __tablename__ = "corpus_rubros"

    slug = Column(String(80), primary_key=True)
    label = Column(String(160), nullable=False)
    group_name = Column(String(40), nullable=False)
    sort_order = Column(Integer, nullable=False, index=True)
    backlog = Column(Boolean, nullable=False, default=False)
    aliases = Column(_json(), nullable=False)


class CorpusTemplate(CorpusBase):
    __tablename__ = "corpus_templates"

    slug = Column(String(32), primary_key=True)
    text_template = Column(Text, nullable=False)
    sort_order = Column(Integer, nullable=False)


class CorpusPrompt(CorpusBase):
    __tablename__ = "corpus_prompts"
    __table_args__ = (
        UniqueConstraint(
            "city_slug", "rubro_slug", "template_slug", name="uq_corpus_prompt_cell"
        ),
    )

    id = Column(String(36), primary_key=True)
    city_slug = Column(String(64), ForeignKey("corpus_cities.slug"), nullable=False, index=True)
    rubro_slug = Column(String(80), ForeignKey("corpus_rubros.slug"), nullable=False, index=True)
    template_slug = Column(String(32), ForeignKey("corpus_templates.slug"), nullable=False)
    country_iso = Column(String(2), nullable=False, index=True)
    text = Column(Text, nullable=False)
    text_norm = Column(String(500), nullable=False, index=True)


class CorpusHarvest(CorpusBase):
    __tablename__ = "corpus_harvests"

    id = Column(String(36), primary_key=True, default=_uuid)
    periodo = Column(String(7), nullable=False, unique=True)
    status = Column(String(16), nullable=False, default="running", index=True)
    credits_spent = Column(Integer, nullable=False, default=0)
    priority_cells = Column(_json(), nullable=False)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)
    note = Column(Text, nullable=True)


class CorpusTask(CorpusBase):
    __tablename__ = "corpus_tasks"
    __table_args__ = (
        UniqueConstraint(
            "harvest_id",
            "prompt_id",
            "provider",
            "run_index",
            name="uq_corpus_task_run",
        ),
    )

    id = Column(String(36), primary_key=True)
    harvest_id = Column(String(36), ForeignKey("corpus_harvests.id"), nullable=False, index=True)
    prompt_id = Column(String(36), ForeignKey("corpus_prompts.id"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    run_index = Column(Integer, nullable=False)
    status = Column(String(16), nullable=False, default="pending", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    cloro_task_id = Column(String(64), nullable=True)
    credits_charged = Column(Integer, nullable=True)
    success = Column(Boolean, nullable=True)
    error = Column(Text, nullable=True)
    response_text = Column(Text, nullable=True)
    sources = Column(_json(), nullable=True)
    cloro_extracts = Column(_json(), nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class CorpusEmpresa(CorpusBase):
    __tablename__ = "corpus_empresas"
    __table_args__ = (
        UniqueConstraint(
            "country_iso",
            "city_slug",
            "nombre_norm",
            "dominio",
            name="uq_corpus_empresa",
        ),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    country_iso = Column(String(2), nullable=False, index=True)
    city_slug = Column(String(64), nullable=False)
    nombre = Column(Text, nullable=False)
    nombre_norm = Column(String(300), nullable=False)
    dominio = Column(String(255), nullable=False, default="")


class CorpusAparicion(CorpusBase):
    __tablename__ = "corpus_apariciones"

    id = Column(String(36), primary_key=True, default=_uuid)
    harvest_id = Column(String(36), ForeignKey("corpus_harvests.id"), nullable=False, index=True)
    task_id = Column(String(36), ForeignKey("corpus_tasks.id"), nullable=False, index=True)
    empresa_id = Column(String(36), ForeignKey("corpus_empresas.id"), nullable=False, index=True)
    rubro_slug = Column(String(80), nullable=False, index=True)
    city_slug = Column(String(64), nullable=False)
    provider = Column(String(32), nullable=False)
    run_index = Column(Integer, nullable=False)
    posicion = Column(Integer, nullable=False)
    periodo = Column(String(7), nullable=False, index=True)


class CorpusRanking(CorpusBase):
    """Una fila por plantilla y mes. La lectura de prueba usa is_latest."""

    __tablename__ = "corpus_rankings"
    __table_args__ = (
        UniqueConstraint(
            "country_iso",
            "rubro_slug",
            "city_slug",
            "template_slug",
            "periodo",
            name="uq_corpus_ranking_period",
        ),
        Index("ix_corpus_ranking_lookup", "country_iso", "text_norm", "is_latest"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    country_iso = Column(String(2), nullable=False)
    rubro_slug = Column(String(80), nullable=False)
    city_slug = Column(String(64), nullable=False)
    template_slug = Column(String(32), nullable=False)
    periodo = Column(String(7), nullable=False)
    prompt_text = Column(Text, nullable=False)
    text_norm = Column(String(500), nullable=False, index=True)
    is_latest = Column(Boolean, nullable=False, default=False, index=True)
    payload = Column(_json(), nullable=False)


class CorpusManualRun(CorpusBase):
    """Prueba manual en curso. Vive en la base para que todos los procesos la vean."""

    __tablename__ = "corpus_manual_runs"

    id = Column(String(36), primary_key=True, default=_uuid)
    city_slug = Column(String(64), nullable=False)
    rubro_slug = Column(String(80), nullable=False)
    status = Column(String(16), nullable=False, default="running", index=True)
    error = Column(Text, nullable=True)
    estimate_seconds = Column(Integer, nullable=False, default=0)
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)
