"""Referidos ligados a un usuario de CreceRank."""
import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.sql import func

from app.database import Base


class ReferralPartner(Base):
    __tablename__ = "referral_partners"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    slug = Column(String(32), nullable=False)
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    # none | percentage | fixed_usd
    discount_type = Column(String(16), nullable=False, default="none", server_default="none")
    discount_percent = Column(Integer, nullable=True)
    discount_amount_cents = Column(Integer, nullable=True)
    # once | forever | repeating
    discount_duration = Column(String(16), nullable=False, default="once", server_default="once")
    discount_duration_months = Column(Integer, nullable=True)
    polar_discount_id = Column(String(64), nullable=True)
    polar_discount_code = Column(String(64), nullable=True)
    commission_percent = Column(Integer, nullable=False, default=0, server_default="0")
    # first_payment | every_renewal
    commission_scope = Column(String(24), nullable=False, default="first_payment", server_default="first_payment")
    # "" | cortesia. Quien se registra con este link entra en ese plan.
    signup_plan = Column(String(16), nullable=False, default="", server_default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_referral_partners_user_id", "user_id", unique=True),
        Index("ix_referral_partners_slug", "slug", unique=True),
    )


class ReferralEvent(Base):
    """Visita única, registro o venta de App Store (sin comisión)."""

    __tablename__ = "referral_events"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    partner_id = Column(String(36), ForeignKey("referral_partners.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(16), nullable=False)  # click | signup | sale
    visitor_id = Column(String(64), nullable=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    source = Column(String(16), nullable=True)  # apple en ventas de la tienda
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index(
            "uq_referral_events_click",
            "partner_id",
            "visitor_id",
            unique=True,
            postgresql_where=text("kind = 'click' AND visitor_id IS NOT NULL"),
            sqlite_where=text("kind = 'click' AND visitor_id IS NOT NULL"),
        ),
        Index(
            "uq_referral_events_signup",
            "user_id",
            unique=True,
            postgresql_where=text("kind = 'signup'"),
            sqlite_where=text("kind = 'signup'"),
        ),
        Index(
            "uq_referral_events_apple_sale",
            "user_id",
            unique=True,
            postgresql_where=text("kind = 'sale' AND source = 'apple'"),
            sqlite_where=text("kind = 'sale' AND source = 'apple'"),
        ),
    )


class ReferralCommission(Base):
    """Comisión sobre un cobro de Polar. El pago al referido lo marca el admin."""

    __tablename__ = "referral_commissions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    partner_id = Column(String(36), ForeignKey("referral_partners.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    polar_order_id = Column(String(64), nullable=False, unique=True)
    plan_code = Column(String(32), nullable=True)
    amount_cents = Column(Integer, nullable=False, default=0)
    commission_cents = Column(Integer, nullable=False, default=0)
    currency = Column(String(3), nullable=False, default="USD")
    status = Column(String(16), nullable=False, default="pending")  # pending | paid
    paid_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
