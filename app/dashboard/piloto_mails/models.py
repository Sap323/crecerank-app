"""Envíos del sistema de mails del piloto (control manual + historial)."""
from __future__ import annotations

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.database import Base


class PilotoMailSend(Base):
    """Un envío (o reenvío) de un mail del piloto a una marca."""

    __tablename__ = "piloto_mail_sends"
    __table_args__ = (
        UniqueConstraint("brand_id", "mail_key", "provider_id", name="uq_piloto_mail_sends_brand_key_provider"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    mail_key = Column(String(40), nullable=False, index=True)  # mail1_ready, …
    to_email = Column(String(255), nullable=False)
    subject = Column(String(300), nullable=True)
    status = Column(String(24), nullable=False, default="sent", index=True)  # sent | failed
    provider_id = Column(String(120), nullable=True, index=True)
    admin_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    payload_snapshot = Column(JSONB, nullable=True)
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class PilotoActionBatch(Base):
    """Propuesta multi-acción: el cliente elige piloto vs yo en CreceRank."""

    __tablename__ = "piloto_action_batches"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    mail_kind = Column(String(40), nullable=False, default="auditoria")
    # pending | confirmed | expired
    status = Column(String(24), nullable=False, default="pending", index=True)
    token_hash = Column(String(64), nullable=False, index=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=False)
    items = Column(JSONB, nullable=False, default=list)
    choices = Column(JSONB, nullable=True)  # { item_id: "piloto" | "self" }
    # { item_id: "todo" | "done" | "skip" } — control del operador tras confirm del cliente
    admin_actions = Column(JSONB, nullable=True)
    # client | operator (solo client crea lotes visibles al dueño)
    audience = Column(String(24), nullable=True)
    audit_snapshot = Column(JSONB, nullable=True)
    to_email = Column(String(255), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
