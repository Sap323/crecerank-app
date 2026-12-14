"""Conexiones CMS por marca (WordPress, luego otros)."""
from __future__ import annotations

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.database import Base


class SiteConnection(Base):
    """Credenciales CMS por marca. Un registro por (brand_id, platform)."""

    __tablename__ = "site_connections"
    __table_args__ = (
        UniqueConstraint("brand_id", "platform", name="uq_site_connections_brand_platform"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = Column(String(24), nullable=False, default="wordpress", index=True)
    site_url = Column(String(512), nullable=False)
    username = Column(String(190), nullable=False)
    secret_enc = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="connected", index=True)
    last_error = Column(Text, nullable=True)
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    meta = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
