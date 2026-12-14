"""
User model for PostgreSQL (auth).
"""
import uuid
from sqlalchemy import Column, LargeBinary, String, DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=True)
    avatar_url = Column(Text, nullable=True)  # URLs de Google pueden superar 512 caracteres
    password_hash = Column(String(255), nullable=True)  # solo para usuarios que se registraron con email
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    plan = Column(String(32), nullable=False, server_default="inicial")  # prueba | inicial | profesional | admin
    trial_ends_at = Column(DateTime(timezone=True), nullable=True)
    payment_method_summary = Column(Text, nullable=True)
    payment_method_external_id = Column(String(128), nullable=True)
    # polar | apple. Null en cuentas anteriores a este campo (se tratan como Polar al renovar por la web).
    billing_provider = Column(String(16), nullable=True)
    apple_original_transaction_id = Column(String(128), nullable=True, unique=True, index=True)
    apple_product_id = Column(String(128), nullable=True)
    apple_expires_at = Column(DateTime(timezone=True), nullable=True)
    signup_utm_source = Column(String(120), nullable=True)
    signup_utm_medium = Column(String(120), nullable=True)
    signup_utm_campaign = Column(String(120), nullable=True)
    signup_utm_content = Column(String(120), nullable=True)
    signup_referrer = Column(String(500), nullable=True)
    phone = Column(String(32), nullable=True)
    # Marca blanca del informe PDF (planes Agencia y Admin): nombre y logo de la agencia.
    white_label_name = Column(String(120), nullable=True)
    white_label_logo = Column(LargeBinary, nullable=True)
    white_label_logo_type = Column(String(40), nullable=True)
    phone_whatsapp_notify_sent_at = Column(DateTime(timezone=True), nullable=True)
    post_registration_onboarding_completed_at = Column(DateTime(timezone=True), nullable=True)
    # Mail único a quien se registró y no creó marca (never_started | setup_abandoned).
    no_brand_nudge_sent_at = Column(DateTime(timezone=True), nullable=True)
    no_brand_nudge_kind = Column(String(32), nullable=True)
    # Mail del fundador, 1 h después del alta, con la marca de esa cuenta.
    founder_intro_sent_at = Column(DateTime(timezone=True), nullable=True)
    founder_intro_booked_at = Column(DateTime(timezone=True), nullable=True)
    founder_intro_booking_uid = Column(String(128), nullable=True)
    # Ciclo de prueba: día antes / 2 días vencida / 14 días vencida.
    trial_ending_nudge_sent_at = Column(DateTime(timezone=True), nullable=True)
    trial_expired_d2_nudge_sent_at = Column(DateTime(timezone=True), nullable=True)
    trial_expired_d14_nudge_sent_at = Column(DateTime(timezone=True), nullable=True)
    active_brand_id = Column(String(36), ForeignKey("brands.id", ondelete="SET NULL"), nullable=True)
    # { "brand_id": "chatgpt" | "aioverview" | "gemini" | "perplexity" } — preferencia de filtro LLM (admin v1)
    analysis_provider_by_brand = Column(JSONB, nullable=True)
    # Referido que trajo esta cuenta (solo altas nuevas). La FK vive en la migración.
    referred_by_partner_id = Column(String(36), nullable=True, index=True)

    brands = relationship(
        "Brand",
        back_populates="user",
        lazy="dynamic",
        foreign_keys="Brand.user_id",
    )
    active_brand = relationship("Brand", foreign_keys=[active_brand_id])
    subscription_invoices = relationship(
        "SubscriptionInvoice",
        back_populates="user",
        lazy="dynamic",
    )


class OAuthStateCache(Base):
    """Estado temporal OAuth2 (state/nonce/redirect_uri) sin depender de cookie en /auth/callback (Safari móvil)."""

    __tablename__ = "oauth_state_cache"

    cache_key = Column(String(384), primary_key=True)
    value = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
