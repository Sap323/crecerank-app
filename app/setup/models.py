"""
Brand, BrandKeyword, BrandVariation, AnalysisPrompt models (setup).
"""
import uuid
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Boolean, Float, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base


class Brand(Base):
    __tablename__ = "brands"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    url = Column(String(512), nullable=False)
    # Nombre elegido por el usuario para UI (dashboard, competidores); si es NULL se usan otras heurísticas.
    official_name = Column(String(200), nullable=True)
    country_iso = Column(String(2), nullable=False)  # AR, MX, US, etc.
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    # { "scan_uuid": "nota corta" } para la gráfica de visibilidad en el dashboard
    visibility_notes = Column(JSONB, nullable=True)
    # Snapshot JSON de fetch_ahrefs_bundle_for_brand; se refresca al completar un análisis (no en cada GET /panel).
    ahrefs_cache = Column(JSONB, nullable=True)
    # Plan de recomendaciones de contenido (persistente; no se borra al refrescar Ahrefs ni al limpiar ahrefs_cache).
    content_recommendations_cache = Column(JSONB, nullable=True)
    # Resumen DataForSEO para el panel (referring_pages); TTL vía _panel_fetched_at en el JSON (ver dataforseo_client).
    dataforseo_panel_cache = Column(JSONB, nullable=True)
    # Query fan-out Cloro (searchQueries) por prompt — persiste entre análisis y consultas admin.
    query_fanout_cache = Column(JSONB, nullable=True)
    # { "check_id": true } — marcas hechas por el usuario en "Accionables para GEO" (persistente por marca).
    geo_actionables_done = Column(JSONB, nullable=True)
    # { "check_id": "texto nota" } — notas por accionable (misma pantalla).
    geo_actionables_notes = Column(JSONB, nullable=True)
    # Playbook GEO: quincena activa, inicio, último scan resuelto.
    geo_playbook_state = Column(JSONB, nullable=True)
    # Último análisis de ficha Google Maps (admin testing) + place_ids rechazados.
    gmb_profile_cache = Column(JSONB, nullable=True)
    # Oportunidades de negocio (reseñas/comentarios de competidores); status + items.
    geo_business_opportunities_cache = Column(JSONB, nullable=True)
    # Plan Admin: si no es NULL, el dashboard muestra este % en lugar del último análisis.
    dashboard_visibility_override_pct = Column(Float, nullable=True)
    # Plan Admin: veces que se corre cada prompt por LLM (NULL = default según plan: 2 o 3).
    runs_per_llm = Column(Integer, nullable=True)
    # Google Analytics 4 (OAuth): token cifrado + id numérico de propiedad (sin prefijo "properties/").
    ga4_refresh_token_enc = Column(Text, nullable=True)
    ga4_account_id = Column(String(32), nullable=True)
    ga4_property_id = Column(String(32), nullable=True)
    # Si está definido, al conectar GA4 se usa esta propiedad (número) en lugar de inferirla por la URL de la marca.
    ga4_property_id_target = Column(String(32), nullable=True)
    # Propiedad de Search Console del sitio (sc-domain:… o URL). Usa el mismo OAuth que GA4.
    gsc_site_url = Column(String(512), nullable=True)

    # users.active_brand_id → brands.id añade otro FK User↔Brand; hay que fijar el lado "dueño de la marca".
    user = relationship("User", back_populates="brands", foreign_keys=[user_id])
    keywords = relationship("BrandKeyword", back_populates="brand", cascade="all, delete-orphan")
    variations = relationship("BrandVariation", back_populates="brand", cascade="all, delete-orphan")
    analysis_prompts = relationship("AnalysisPrompt", back_populates="brand", cascade="all, delete-orphan")
    scans = relationship("Scan", back_populates="brand", cascade="all, delete-orphan", lazy="dynamic")
    members = relationship("BrandMember", back_populates="brand", cascade="all, delete-orphan")


class BrandMember(Base):
    """Miembro invitado de una marca (el dueño sigue en `brands.user_id`). Roles: co_owner | viewer."""

    __tablename__ = "brand_members"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(16), nullable=False)
    invited_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    brand = relationship("Brand", back_populates="members")


class BrandInvite(Base):
    """Enlace de invitación pendiente o consumida."""

    __tablename__ = "brand_invites"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)
    token = Column(String(64), nullable=False, unique=True)
    role = Column(String(16), nullable=False)
    created_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    notify_email = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True), nullable=True)
    consumed_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class BrandKeyword(Base):
    __tablename__ = "brand_keywords"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)
    keyword = Column(String(255), nullable=False)

    brand = relationship("Brand", back_populates="keywords")


class BrandVariation(Base):
    __tablename__ = "brand_variations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)
    variation = Column(String(255), nullable=False)

    brand = relationship("Brand", back_populates="variations")


class AnalysisPrompt(Base):
    __tablename__ = "analysis_prompts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)
    text = Column(String(2000), nullable=False)
    order = Column(Integer, nullable=False, default=0)
    # Plan admin: solo los marcados se ejecutan en el análisis; default false para nuevas filas
    included_in_scan = Column(Boolean, nullable=False, server_default="false")
    # Soft delete: el prompt deja de contar para config/slots/nuevos análisis, pero sus
    # ScanResults persisten y los análisis viejos lo siguen mostrando (pestaña «Borrados»).
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    # primary | secondary. El secundario corre en un scan aparte (solo plan admin).
    prompt_set = Column(String(16), nullable=False, default="primary", server_default="primary")

    brand = relationship("Brand", back_populates="analysis_prompts")

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


def active_analysis_prompts(brand) -> list:
    """Prompts vigentes (no soft-borrados) de una marca, ordenados por `order`."""
    return sorted(
        (p for p in brand.analysis_prompts if p.deleted_at is None),
        key=lambda p: p.order,
    )
