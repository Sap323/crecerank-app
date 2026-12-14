"""Tablas Autopilot (Postgres). Todo persistido: el disco de Render es efímero."""
from __future__ import annotations

import uuid

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class AutopilotProject(Base):
    """Unidad de trabajo del Autopilot (referencia accionable/CS/listado; no los reemplaza)."""

    __tablename__ = "autopilot_projects"
    __table_args__ = (
        UniqueConstraint("brand_id", "code", name="uq_autopilot_projects_brand_code"),
        UniqueConstraint("brand_id", "fingerprint", name="uq_autopilot_projects_brand_fp"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(32), nullable=False)  # PRJ-12 por marca
    type = Column(String(40), nullable=False, index=True)
    # suggested → selected → approved_to_run → in_progress → operator_review → waiting_client → …
    status = Column(String(32), nullable=False, index=True, default="suggested")
    title = Column(String(280), nullable=False)
    brief = Column(Text, nullable=True)
    why_now = Column(Text, nullable=True)
    expected_outcome = Column(Text, nullable=True)
    evidence = Column(JSONB, nullable=True)
    already_checked = Column(JSONB, nullable=True)
    steps = Column(JSONB, nullable=True)
    score = Column(Float, nullable=True, index=True)
    score_breakdown = Column(JSONB, nullable=True)
    priority_rank = Column(Integer, nullable=True, index=True)
    fingerprint = Column(String(64), nullable=False, index=True)
    source = Column(String(24), nullable=False, default="nightly")
    source_check_id = Column(String(120), nullable=True)
    content_studio_keyword_id = Column(String(36), nullable=True)
    listado_url = Column(String(1024), nullable=True)
    playbook_task_id = Column(String(120), nullable=True)
    selected_option = Column(JSONB, nullable=True)
    operator_notes = Column(Text, nullable=True)
    measurement = Column(JSONB, nullable=True)
    client_token_hash = Column(String(64), nullable=True, index=True)
    client_token_expires_at = Column(DateTime(timezone=True), nullable=True)
    discard_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    artifacts = relationship(
        "AutopilotArtifact",
        back_populates="project",
        cascade="all, delete-orphan",
    )


class AutopilotArtifact(Base):
    """Salida de un paso (borrador, patch, brief, etc.)."""

    __tablename__ = "autopilot_artifacts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(
        String(36), ForeignKey("autopilot_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind = Column(String(40), nullable=False, index=True)
    content = Column(Text, nullable=True)
    payload = Column(JSONB, nullable=True)
    target_url = Column(String(1024), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    payload_hash = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    project = relationship("AutopilotProject", back_populates="artifacts")


class AutopilotMemory(Base):
    """Preferencias, hechos y tácticas con/sin efecto (editable por el usuario)."""

    __tablename__ = "autopilot_memory"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(40), nullable=False, index=True)
    content = Column(JSONB, nullable=False)
    source_project_id = Column(String(36), ForeignKey("autopilot_projects.id", ondelete="SET NULL"), nullable=True)
    editable = Column(Integer, nullable=False, default=1)  # 1 = usuario puede editar/borrar
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AutopilotRun(Base):
    """Una corrida del ciclo (diaria o semanal) por marca."""

    __tablename__ = "autopilot_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(24), nullable=False, default="daily", index=True)  # daily | weekly
    status = Column(String(24), nullable=False, default="running", index=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    candidates_considered = Column(Integer, nullable=False, default=0)
    suggested_count = Column(Integer, nullable=False, default=0)
    skipped_reasons = Column(JSONB, nullable=True)
    tokens = Column(Integer, nullable=True)
    cost_usd = Column(Float, nullable=True)
    error_message = Column(Text, nullable=True)


class AutopilotLlmUsage(Base):
    """Una fila por llamada a modelo (costo visible)."""

    __tablename__ = "autopilot_llm_usage"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(String(36), ForeignKey("autopilot_projects.id", ondelete="SET NULL"), nullable=True, index=True)
    run_id = Column(String(36), ForeignKey("autopilot_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    step = Column(String(64), nullable=True)
    model = Column(String(80), nullable=False)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    cache_read_tokens = Column(Integer, nullable=False, default=0)
    cache_write_tokens = Column(Integer, nullable=False, default=0)
    cost_usd = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
