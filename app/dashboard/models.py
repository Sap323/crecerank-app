"""
Scan, ScanResult, RawResponse models (dashboard / historial de escaneos).
"""
import uuid
from sqlalchemy import Column, String, Integer, Boolean, Float, DateTime, ForeignKey, Text, LargeBinary, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import deferred, relationship
from sqlalchemy.sql import func
from app.database import Base


class Scan(Base):
    __tablename__ = "scans"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)
    # URL de la marca al iniciar el scan (no cambia si después editás Setup)
    brand_url_at_scan = Column(String(512), nullable=True)
    # Texto del/los prompt(s) usados en este scan (separador || si hay varios); para historial URL+prompt
    analysis_prompt_text_at_scan = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)
    # queued → running → completed | failed (cola global: un solo running a la vez en el worker)
    execution_status = Column(String(16), nullable=True)
    # Cuando el scan puede salir de la cola (cron escalonado); NULL = en cuanto haya slot
    queue_ready_at = Column(DateTime(timezone=True), nullable=True)
    # Inicio real de llamadas a Cloro (tras salir de cola)
    run_started_at = Column(DateTime(timezone=True), nullable=True)
    # manual (NULL) | daily_cron — evita duplicar el job diario si el cron se dispara dos veces
    source = Column(String(32), nullable=True)
    # primary | secondary. Fijo al encolar: no cambia si después movés el prompt de set.
    prompt_set = Column(String(16), nullable=False, default="primary", server_default="primary")
    # Trial / botón admin: persistir Cloro en vivo y servir el panel antes de finished_at
    fast_scan = Column(Boolean, nullable=False, default=False)
    visibility_pct = Column(Float, nullable=True)  # 0-100
    summary = Column(JSONB, nullable=True)  # { "prompts_with_mention": 7, "total_prompts": 10, "avg_position": 3, "llm_counts": {...} }
    # Cache: OpenAI/heurística por fuente citada (key url|label -> bool). Evita re-llamar al modelo.
    # deferred: ~12 kB promedio por fila; solo se carga al accederla (citation_analysis, sources).
    citation_brand_map = deferred(Column(JSONB, nullable=True))
    # Snapshot de build_geo_recommendations al iniciar este scan (no se recalcula en el dashboard)
    geo_recommendations_cache = Column(JSONB, nullable=True)
    # Respuesta cacheada de GET /dashboard/sources (citas + top acción); invalida si cambian fuentes/prompts/país
    # deferred: ~200-800 kB por fila; ver sources_analysis_cache arriba.
    sources_analysis_cache = deferred(Column(JSONB, nullable=True))
    # Núcleo precalculado de GET /dashboard/panel (results_by_prompt, competidores, summary…).
    panel_cache = deferred(Column(JSONB, nullable=True))

    brand = relationship("Brand", back_populates="scans")
    scan_results = relationship("ScanResult", back_populates="scan", cascade="all, delete-orphan")


class ScanResult(Base):
    __tablename__ = "scan_results"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    scan_id = Column(String(36), ForeignKey("scans.id", ondelete="CASCADE"), nullable=False)
    prompt_id = Column(String(36), ForeignKey("analysis_prompts.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(32), nullable=False)  # chatgpt | aioverview | gemini | perplexity
    run_index = Column(Integer, nullable=False)  # 1..RUNS_PER_LLM (histórico puede tener 3)
    brand_mentioned = Column(Boolean, nullable=False, default=False)
    position = Column(Integer, nullable=True)  # 1-based or null
    raw_text = Column(Text, nullable=True)

    scan = relationship("Scan", back_populates="scan_results")
    raw_responses = relationship("RawResponse", back_populates="scan_result", cascade="all, delete-orphan")


class RawResponse(Base):
    __tablename__ = "raw_responses"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    scan_result_id = Column(String(36), ForeignKey("scan_results.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(32), nullable=False)
    prompt = Column(Text, nullable=False)
    response_text = Column(Text, nullable=False)
    sources = Column(JSONB, nullable=True)  # array of { position, url, label, description }
    # Bloques estructurados devueltos por Cloro en el mismo monitor (map, inlineProducts, aioverview.videos/ads, etc.)
    cloro_extracts = Column(JSONB, nullable=True)
    # Async: id de tarea Cloro y X-Request-Id (soporte / créditos)
    cloro_task_id = Column(String(64), nullable=True)
    cloro_request_id = Column(String(64), nullable=True)

    scan_result = relationship("ScanResult", back_populates="raw_responses")


class AdminBulkPromptJob(Base):
    """Corridas admin Testing → bulk prompts (persisten en Postgres, no solo disco efímero)."""

    __tablename__ = "admin_bulk_prompt_jobs"

    job_id = Column(String(36), primary_key=True)
    status = Column(String(16), nullable=False, index=True)
    country_iso = Column(String(2), nullable=False)
    prompt_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True, index=True)
    data = Column(JSONB, nullable=False)


class AdminRepeatPromptJob(Base):
    """Corridas admin Testing → repetir prompt N veces (persisten en Postgres)."""

    __tablename__ = "admin_repeat_prompt_jobs"

    job_id = Column(String(36), primary_key=True)
    status = Column(String(16), nullable=False, index=True)
    country_iso = Column(String(2), nullable=False)
    provider = Column(String(24), nullable=True)
    run_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True, index=True)
    data = Column(JSONB, nullable=False)


class AdminEsEnExperimentJob(Base):
    """Corridas admin Testing → experimento prompts ES vs EN (persisten en Postgres)."""

    __tablename__ = "admin_es_en_experiment_jobs"

    job_id = Column(String(36), primary_key=True)
    status = Column(String(16), nullable=False, index=True)
    experiment_label = Column(String(128), nullable=True)
    pair_count = Column(Integer, nullable=True)
    task_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True, index=True)
    data = Column(JSONB, nullable=False)


class AdminGoogleChatgptOverlapJob(Base):
    """Corridas admin Testing → overlap Google orgánico vs ChatGPT (Experimento 5)."""

    __tablename__ = "admin_google_chatgpt_overlap_jobs"

    job_id = Column(String(36), primary_key=True)
    status = Column(String(16), nullable=False, index=True)
    experiment_label = Column(String(128), nullable=True)
    pair_count = Column(Integer, nullable=True)
    task_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True, index=True)
    data = Column(JSONB, nullable=False)


class ChatgptAdAsset(Base):
    """Asset binario espejado para no depender del CDN de origen."""

    __tablename__ = "chatgpt_ad_assets"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    sha256 = Column(String(64), nullable=False, unique=True, index=True)
    mime = Column(String(128), nullable=False)
    bytes = deferred(Column(LargeBinary, nullable=False))
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    source_url = Column(Text, nullable=True)
    fetched_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ChatgptAdAdvertiser(Base):
    """Anunciante canónico, identificado por el dominio declarado por Cloro."""

    __tablename__ = "chatgpt_ad_advertisers"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    domain = Column(String(253), nullable=False, unique=True, index=True)
    name = Column(String(512), nullable=False)
    favicon_asset_id = Column(
        String(36),
        ForeignKey("chatgpt_ad_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    first_seen_at = Column(DateTime(timezone=True), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=False, index=True)
    ads_count = Column(Integer, nullable=False, default=0)
    countries = Column(ARRAY(String(2)), nullable=False, default=list)


class ChatgptAd(Base):
    """Creativo canónico de la biblioteca (una fila por card/fingerprint)."""

    __tablename__ = "chatgpt_ads"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    fingerprint = Column(String(64), nullable=False, unique=True, index=True)
    advertiser_id = Column(
        String(36),
        ForeignKey("chatgpt_ad_advertisers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = Column(Text, nullable=False)
    body = Column(Text, nullable=True)
    dest_url_normalized = Column(Text, nullable=False)
    dest_url_raw_sample = Column(Text, nullable=False)
    # Clasificada desde el creativo/anunciante; nunca desde el prompt que lo disparó.
    category = Column(String(128), nullable=False, default="otros", index=True)
    image_asset_id = Column(
        String(36),
        ForeignKey("chatgpt_ad_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    image_sha256 = Column(String(64), nullable=True, index=True)
    # Fuente agregada para filtros; el país exacto de cada avistamiento vive en impressions.
    countries = Column(ARRAY(String(2)), nullable=False, default=list)
    first_seen_at = Column(DateTime(timezone=True), nullable=False, index=True)
    last_seen_at = Column(DateTime(timezone=True), nullable=False, index=True)
    impressions_total = Column(Integer, nullable=False, default=0)
    impressions_rendered = Column(Integer, nullable=False, default=0)
    prompts_seen_count = Column(Integer, nullable=False, default=0)
    status = Column(String(24), nullable=False, default="active", index=True)


class ChatgptAdImpression(Base):
    """Un avistamiento trazable; raw_json conserva el objeto ad completo."""

    __tablename__ = "chatgpt_ad_impressions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ad_id = Column(
        String(36),
        ForeignKey("chatgpt_ads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_id = Column(String(36), nullable=True, index=True)
    prompt_text = Column(Text, nullable=False)
    prompt_id = Column(String(36), nullable=True, index=True)
    # Internos para que reejecutar un backfill no duplique impresiones ni prompts.
    prompt_key = Column(String(64), nullable=False, index=True)
    dedupe_key = Column(String(64), nullable=False, unique=True, index=True)
    country = Column(String(2), nullable=False, index=True)
    captured_at = Column(DateTime(timezone=True), nullable=False, index=True)
    ads_response_index = Column(Integer, nullable=True)
    rendered = Column(Boolean, nullable=True, index=True)
    visibility = Column(String(24), nullable=True, index=True)
    dest_url_raw = Column(Text, nullable=False)
    raw_json = Column(JSONB, nullable=False)


class ChatgptAdLibraryRun(Base):
    """Corrida Admin Testing de captura de anuncios, persistida en Postgres."""

    __tablename__ = "chatgpt_ad_library_runs"

    job_id = Column(String(36), primary_key=True)
    status = Column(String(16), nullable=False, index=True)
    country_iso = Column(String(2), nullable=False)
    prompt_count = Column(Integer, nullable=True)
    repetitions = Column(Integer, nullable=True)
    estimated_credits = Column(Integer, nullable=True)
    actual_credits = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True, index=True)
    data = Column(JSONB, nullable=False)


class ChatgptAdSeedPrompt(Base):
    """Prompt estable y localizado para capturas periódicas de anuncios."""

    __tablename__ = "chatgpt_ad_seed_prompts"
    __table_args__ = (
        UniqueConstraint("country", "pair_id", name="uq_chatgpt_ad_seed_prompts_country_pair"),
    )

    prompt_id = Column(String(64), primary_key=True)
    pair_id = Column(String(64), nullable=False, index=True)
    prompt_text = Column(Text, nullable=False)
    categoria = Column(String(128), nullable=False, index=True)
    intencion = Column(String(128), nullable=False, index=True)
    ticket = Column(String(64), nullable=True)
    activo = Column(Boolean, nullable=False, default=True, index=True)
    cadencia_dias = Column(Integer, nullable=False)
    country = Column(String(2), nullable=False, index=True)
    idioma = Column(String(16), nullable=False, index=True)
    bloque = Column(String(16), nullable=False, index=True)


class ContentGapRun(Base):
    """Admin content-gap pipeline: one branded run with independent steps."""

    __tablename__ = "content_gap_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    country_iso = Column(String(2), nullable=False)
    status = Column(String(24), nullable=False, index=True)
    current_step = Column(Integer, nullable=False, default=1)
    error_message = Column(Text, nullable=True)
    extra_seed_keywords = Column(JSONB, nullable=True)
    cost_summary = Column(JSONB, nullable=True)
    step_progress = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    keywords = relationship(
        "ContentGapKeyword",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="ContentGapKeyword.keyword",
    )
    serp_rows = relationship(
        "ContentGapSerpAnalysis",
        back_populates="run",
        cascade="all, delete-orphan",
    )
    ideas = relationship(
        "ContentGapIdea",
        back_populates="run",
        cascade="all, delete-orphan",
    )


class ContentGapKeyword(Base):
    """Candidate / volume row for a content-gap run."""

    __tablename__ = "content_gap_keywords"
    __table_args__ = (UniqueConstraint("run_id", "keyword_norm", name="uq_content_gap_keywords_run_norm"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("content_gap_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    keyword = Column(String(255), nullable=False)
    keyword_norm = Column(String(255), nullable=False)
    origins = Column(JSONB, nullable=False)
    origin_examples = Column(JSONB, nullable=True)
    approved = Column(Boolean, nullable=False, default=True)
    selected_for_serp = Column(Boolean, nullable=False, default=False)
    selected_for_ideas = Column(Boolean, nullable=False, default=False)
    dfseo_volume = Column(Integer, nullable=True)
    dfseo_cpc = Column(Float, nullable=True)
    dfseo_competition = Column(Float, nullable=True)
    dfseo_cost_usd = Column(Float, nullable=True)
    ahrefs_volume = Column(Integer, nullable=True)
    ahrefs_cpc = Column(Float, nullable=True)
    ahrefs_units = Column(Float, nullable=True)
    combined_volume = Column(Integer, nullable=True)
    volume_delta_pct = Column(Float, nullable=True)
    rank_in_volume = Column(Integer, nullable=True)

    run = relationship("ContentGapRun", back_populates="keywords")
    serp = relationship("ContentGapSerpAnalysis", back_populates="keyword", uselist=False, cascade="all, delete-orphan")
    idea = relationship("ContentGapIdea", back_populates="keyword", uselist=False, cascade="all, delete-orphan")


class ContentGapSerpAnalysis(Base):
    """Top-10 SERP feasibility for a keyword (DR/DA, not provider KD)."""

    __tablename__ = "content_gap_serp_analysis"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("content_gap_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    keyword_id = Column(
        String(36),
        ForeignKey("content_gap_keywords.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    top_10_urls = Column(JSONB, nullable=True)
    avg_dr = Column(Float, nullable=True)
    min_dr = Column(Float, nullable=True)
    weak_domains_count = Column(Integer, nullable=True)
    easy_opportunity_flag = Column(Boolean, nullable=False, default=False)
    opportunity_status = Column(String(16), nullable=True)
    dfseo_serp_cost_usd = Column(Float, nullable=True)
    ahrefs_units = Column(Float, nullable=True)

    run = relationship("ContentGapRun", back_populates="serp_rows")
    keyword = relationship("ContentGapKeyword", back_populates="serp")


class ContentGapIdea(Base):
    """Multi-format content blueprints for a top keyword."""

    __tablename__ = "content_gap_ideas"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("content_gap_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    keyword_id = Column(
        String(36),
        ForeignKey("content_gap_keywords.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    blog = Column(JSONB, nullable=True)
    video = Column(JSONB, nullable=True)
    carousel = Column(JSONB, nullable=True)
    model = Column(String(64), nullable=True)
    generated_at = Column(DateTime(timezone=True), server_default=func.now())

    run = relationship("ContentGapRun", back_populates="ideas")
    keyword = relationship("ContentGapKeyword", back_populates="idea")


class CompetitorIntelRun(Base):
    """Admin testing: shared backlinks, sitemap gaps, Jev SERP reads, listicle outreach."""

    __tablename__ = "competitor_intel_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    country_iso = Column(String(2), nullable=False)
    category = Column(String(160), nullable=True)
    status = Column(String(24), nullable=False, index=True)
    error_message = Column(Text, nullable=True)
    progress = Column(JSONB, nullable=True)
    result = Column(JSONB, nullable=True)
    cost_summary = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ContentStudioRun(Base):
    """Admin testing: automatic content-gap + full article generation."""

    __tablename__ = "content_studio_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    country_iso = Column(String(2), nullable=False)
    status = Column(String(24), nullable=False, index=True)
    error_message = Column(Text, nullable=True)
    cost_summary = Column(JSONB, nullable=True)
    progress = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    keywords = relationship(
        "ContentStudioKeyword",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="ContentStudioKeyword.rank",
    )


class ContentStudioKeyword(Base):
    """One of the top-10 gap keywords, plus the generated article payload."""

    __tablename__ = "content_studio_keywords"
    __table_args__ = (UniqueConstraint("run_id", "keyword_norm", name="uq_content_studio_keywords_run_norm"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("content_studio_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    keyword = Column(String(255), nullable=False)
    keyword_norm = Column(String(255), nullable=False)
    rank = Column(Integer, nullable=True)
    volume = Column(Integer, nullable=True)
    status = Column(String(24), nullable=False, default="pending", index=True)
    error_message = Column(Text, nullable=True)
    analysis = Column(JSONB, nullable=True)
    article = Column(JSONB, nullable=True)
    generated_at = Column(DateTime(timezone=True), nullable=True)

    run = relationship("ContentStudioRun", back_populates="keywords")


class UgcMentionJob(Base):
    """Admin generate-job for UGC comment opportunities."""

    __tablename__ = "ugc_mention_jobs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(24), nullable=False, index=True)
    error_message = Column(Text, nullable=True)
    created_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class GeoDigestRun(Base):
    """
    Digest GEO semanal (admin testing → mail): técnico básico + UGC + content gaps + directorios.
    `sections` guarda el snapshot completo que se renderiza en el mail; los items editables van en GeoDigestItem.
    """

    __tablename__ = "geo_digest_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    scan_id = Column(String(36), ForeignKey("scans.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(24), nullable=False, index=True)
    error_message = Column(Text, nullable=True)
    country_iso = Column(String(2), nullable=True)
    # Visibilidad IA del último análisis al generar: sirve para medir semana a semana si los accionables mueven la aguja.
    visibility_pct = Column(Float, nullable=True)
    sections = Column(JSONB, nullable=True)
    step_progress = Column(JSONB, nullable=True)
    cost_summary = Column(JSONB, nullable=True)
    email_subject = Column(String(200), nullable=True)
    email_to = Column(String(255), nullable=True)
    email_sent_at = Column(DateTime(timezone=True), nullable=True)
    email_test_sent_at = Column(DateTime(timezone=True), nullable=True)
    email_provider_id = Column(String(120), nullable=True)
    # Un mail por tema: [{topic, to, test, sent_at, subject, provider_id}]
    email_log = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    items = relationship("GeoDigestItem", back_populates="run", cascade="all, delete-orphan")


class GeoDigestItem(Base):
    """Accionable individual del digest (técnico, content gap o directorio) con estado hecho/descartado."""

    __tablename__ = "geo_digest_items"
    __table_args__ = (UniqueConstraint("run_id", "item_key", name="uq_geo_digest_items_run_key"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("geo_digest_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(24), nullable=False, index=True)  # technical | content_gap | directory | competitor | opportunity
    item_key = Column(String(200), nullable=False)  # estable por marca: technical:ga4, content_gap:<kw>, directory:<host>, opportunity:<id>
    title = Column(String(280), nullable=True)
    ok = Column(Boolean, nullable=False, default=False)  # técnico: pasa; content/directory: ya cubierto
    payload = Column(JSONB, nullable=True)
    done = Column(Boolean, nullable=False, default=False, index=True)
    done_at = Column(DateTime(timezone=True), nullable=True)
    dismissed = Column(Boolean, nullable=False, default=False)
    include_in_email = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    run = relationship("GeoDigestRun", back_populates="items")


class UgcMentionItem(Base):
    """One commentable UGC URL with suggested replies for a brand."""

    __tablename__ = "ugc_mention_items"
    __table_args__ = (UniqueConstraint("brand_id", "url_norm", name="uq_ugc_mention_items_brand_url"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(String(36), ForeignKey("brands.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id = Column(String(36), ForeignKey("ugc_mention_jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    channel = Column(String(16), nullable=False, index=True)
    url = Column(Text, nullable=False)
    url_norm = Column(String(512), nullable=False)
    title = Column(String(280), nullable=True)
    why_it_matters = Column(Text, nullable=True)
    content_summary = Column(Text, nullable=True)
    existing_comments = Column(JSONB, nullable=True)
    suggested_comments = Column(JSONB, nullable=True)
    relevance_score = Column(Float, nullable=True)
    citation_count = Column(Integer, nullable=True)
    providers = Column(JSONB, nullable=True)
    commented = Column(Boolean, nullable=False, default=False, index=True)
    commented_at = Column(DateTime(timezone=True), nullable=True)
    source_published_at = Column(DateTime(timezone=True), nullable=True, index=True)
    model = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class EmailDelivery(Base):
    """
    Un mail enviado por Resend + su ciclo de vida (entregado / abierto / clic / rebote / queja).
    Se crea al enviar (id de Resend) y se actualiza con el webhook de Resend o con el sync por API.
    """

    __tablename__ = "email_deliveries"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    provider = Column(String(24), nullable=False, default="resend")
    provider_id = Column(String(120), nullable=False, unique=True, index=True)
    template = Column(String(64), nullable=True, index=True)  # tag "template" (geo_digest, scan_ready_success, …)
    topic = Column(String(64), nullable=True, index=True)  # tag "topic" (technical, ugc, …)
    brand_id = Column(String(36), nullable=True, index=True)
    to_email = Column(String(255), nullable=True, index=True)
    subject = Column(String(300), nullable=True)
    is_test = Column(Boolean, nullable=False, default=False)
    last_event = Column(String(32), nullable=True, index=True)
    sent_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    opened_at = Column(DateTime(timezone=True), nullable=True)
    clicked_at = Column(DateTime(timezone=True), nullable=True)
    bounced_at = Column(DateTime(timezone=True), nullable=True)
    complained_at = Column(DateTime(timezone=True), nullable=True)
    open_count = Column(Integer, nullable=False, default=0)
    click_count = Column(Integer, nullable=False, default=0)
    # Últimos eventos crudos: [{type, at, link?}] (tope 40)
    events = Column(JSONB, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Exp789Celda(Base):
    """Ciudad × sector de los experimentos 7/8/9. El polígono vive con la celda."""

    __tablename__ = "exp789_celdas"

    celda_id = Column(String(64), primary_key=True)
    ciudad = Column(String(64), nullable=False)
    pais = Column(String(2), nullable=False)
    sector = Column(String(64), nullable=False)
    sector_label = Column(String(128), nullable=False)
    geojson = Column(JSONB, nullable=False)
    terminos = Column(JSONB, nullable=False)
    es_piloto = Column(Boolean, nullable=False, default=False)
    segunda_fuente_id = Column(String(64), nullable=False)
    segunda_fuente_label = Column(String(256), nullable=False)


class Exp789CensoEmpresa(Base):
    """Empresa del censo congelable. Los criterios de inclusión son columnas, no un filtro."""

    __tablename__ = "exp789_censo_empresas"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    celda_id = Column(String(64), ForeignKey("exp789_celdas.celda_id"), nullable=False, index=True)
    place_id = Column(String(256), nullable=True)
    place_ids = Column(JSONB, nullable=False)
    nombre = Column(Text, nullable=False, default="")
    nombre_normalizado = Column(Text, nullable=False, default="")
    telefono = Column(Text, nullable=False, default="")
    telefono_normalizado = Column(Text, nullable=False, default="")
    direccion = Column(Text, nullable=False, default="")
    direccion_normalizada = Column(Text, nullable=False, default="")
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)
    website = Column(Text, nullable=False, default="")
    tiene_web = Column(Boolean, nullable=False, default=False)
    business_status = Column(String(32), nullable=False, default="")
    activo = Column(Boolean, nullable=True)
    cerrado = Column(Boolean, nullable=True)
    direccion_dentro_poligono = Column(Boolean, nullable=True)
    atencion_al_publico = Column(Boolean, nullable=True)
    fuentes = Column(JSONB, nullable=False)
    dedupe_key = Column(String(900), nullable=False, default="")
    inclusion_motivo = Column(Text, nullable=False, default="")
    places_raw = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Exp789CensoAlta(Base):
    """Alta posterior al congelado. No entra en el hash ni en el análisis."""

    __tablename__ = "exp789_censo_altas"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    celda_id = Column(String(64), ForeignKey("exp789_celdas.celda_id"), nullable=False, index=True)
    place_id = Column(String(256), nullable=True)
    place_ids = Column(JSONB, nullable=False)
    nombre = Column(Text, nullable=False, default="")
    nombre_normalizado = Column(Text, nullable=False, default="")
    telefono = Column(Text, nullable=False, default="")
    telefono_normalizado = Column(Text, nullable=False, default="")
    direccion = Column(Text, nullable=False, default="")
    direccion_normalizada = Column(Text, nullable=False, default="")
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)
    website = Column(Text, nullable=False, default="")
    tiene_web = Column(Boolean, nullable=False, default=False)
    business_status = Column(String(32), nullable=False, default="")
    activo = Column(Boolean, nullable=True)
    cerrado = Column(Boolean, nullable=True)
    direccion_dentro_poligono = Column(Boolean, nullable=True)
    atencion_al_publico = Column(Boolean, nullable=True)
    fuentes = Column(JSONB, nullable=False)
    dedupe_key = Column(String(900), nullable=False, default="")
    inclusion_motivo = Column(Text, nullable=False, default="")
    places_raw = Column(JSONB, nullable=True)
    motivo_alta = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Exp789Prompt(Base):
    """Prompt del estudio. Se congela con hash antes de cualquier corrida."""

    __tablename__ = "exp789_prompts"
    __table_args__ = (UniqueConstraint("celda_id", "prompt_id", name="uq_exp789_prompts_celda_prompt"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    celda_id = Column(String(64), ForeignKey("exp789_celdas.celda_id"), nullable=False, index=True)
    prompt_id = Column(String(64), nullable=False)
    tipo = Column(String(32), nullable=False)
    persona = Column(Text, nullable=False)
    prompt_es = Column(Text, nullable=False)


class Exp789Congelado(Base):
    """Sha256 del conjunto que entra en el análisis. celda_id vacío = hash global."""

    __tablename__ = "exp789_congelados"
    __table_args__ = (UniqueConstraint("kind", "celda_id", name="uq_exp789_congelados_kind_celda"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    kind = Column(String(16), nullable=False)
    celda_id = Column(String(64), nullable=False, default="")
    sha256 = Column(String(64), nullable=False)
    row_count = Column(Integer, nullable=False, default=0)
    frozen_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Exp789CensoJob(Base):
    """Barrido de Places de una celda. No llama a Cloro."""

    __tablename__ = "exp789_censo_jobs"

    job_id = Column(String(36), primary_key=True)
    celda_id = Column(String(64), ForeignKey("exp789_celdas.celda_id"), nullable=False, index=True)
    status = Column(String(16), nullable=False, index=True)
    progress = Column(JSONB, nullable=False)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Exp789Run(Base):
    """Recolección de los tres motores. Los experimentos 7, 8 y 9 leen estas filas."""

    __tablename__ = "exp789_runs"

    run_id = Column(String(36), primary_key=True)
    celda_id = Column(String(64), ForeignKey("exp789_celdas.celda_id"), nullable=False, index=True)
    status = Column(String(16), nullable=False, index=True)
    censo_sha256 = Column(String(64), nullable=False)
    prompts_sha256 = Column(String(64), nullable=False)
    progress = Column(JSONB, nullable=False)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Exp789RunResult(Base):
    """Una respuesta de un motor. experiment guarda el id del motor, no el número del estudio."""

    __tablename__ = "exp789_run_results"
    __table_args__ = (
        UniqueConstraint("run_id", "prompt_id", "experiment", name="uq_exp789_run_prompt_experiment"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("exp789_runs.run_id"), nullable=False, index=True)
    celda_id = Column(String(64), nullable=False)
    prompt_id = Column(String(64), nullable=False)
    experiment = Column(String(32), nullable=False)
    provider = Column(String(32), nullable=False)
    success = Column(Boolean, nullable=False, default=False)
    error = Column(Text, nullable=True)
    texto = Column(Text, nullable=False, default="")
    menciones = Column(JSONB, nullable=False)
    citas = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Exp789MedicionJob(Base):
    """Medición de sitios de una celda. No llama a ningún modelo."""

    __tablename__ = "exp789_medicion_jobs"

    job_id = Column(String(36), primary_key=True)
    celda_id = Column(String(64), ForeignKey("exp789_celdas.celda_id"), nullable=False, index=True)
    status = Column(String(16), nullable=False, index=True)
    measurement_round = Column(Integer, nullable=False)
    censo_sha256 = Column(String(64), nullable=False)
    progress = Column(JSONB, nullable=False)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Exp789SitioMedicion(Base):
    """Resultado por empresa y ronda. La cohorte de la ronda 1 no se reescribe."""

    __tablename__ = "exp789_sitio_mediciones"
    __table_args__ = (
        UniqueConstraint("company_id", "measurement_round", name="uq_exp789_sitio_company_round"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String(36), ForeignKey("exp789_medicion_jobs.job_id"), nullable=False, index=True)
    company_id = Column(String(36), nullable=False, index=True)
    celda_id = Column(String(64), nullable=False, index=True)
    measurement_round = Column(Integer, nullable=False)
    tiene_web = Column(Boolean, nullable=False)
    origen = Column(Text, nullable=False, default="")
    cohorte = Column(String(1), nullable=True)
    cohorte_motivo = Column(Text, nullable=False, default="")
    sitemap_urls = Column(Integer, nullable=True)
    sitemap_truncado = Column(Boolean, nullable=True)
    measured_at = Column(DateTime(timezone=True), nullable=False)


class Exp789Acceso(Base):
    """Un intento de fetch. Un fallo queda como fallo, sin status inventado."""

    __tablename__ = "exp789_accesos"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String(36), ForeignKey("exp789_medicion_jobs.job_id"), nullable=False, index=True)
    company_id = Column(String(36), nullable=False, index=True)
    celda_id = Column(String(64), nullable=False)
    measurement_round = Column(Integer, nullable=False)
    url = Column(Text, nullable=False)
    user_agent = Column(String(32), nullable=False)
    ip_bucket = Column(String(32), nullable=False)
    intento = Column(Integer, nullable=False)
    checked_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(Integer, nullable=True)
    body_bytes = Column(Integer, nullable=True)
    response_ms = Column(Integer, nullable=True)
    server = Column(Text, nullable=True)
    cf_ray = Column(Text, nullable=True)
    x_robots_tag = Column(Text, nullable=True)
    vary = Column(Text, nullable=True)
    body_hash = Column(String(64), nullable=True)
    clasificacion = Column(String(16), nullable=False)
    timeout_alcanzado = Column(Boolean, nullable=False, default=False)
    error = Column(Text, nullable=True)


class Exp789VelocidadJob(Base):
    """Medición de velocidad de una celda. No llama a ningún modelo."""

    __tablename__ = "exp789_velocidad_jobs"

    job_id = Column(String(36), primary_key=True)
    celda_id = Column(String(64), ForeignKey("exp789_celdas.celda_id"), nullable=False, index=True)
    status = Column(String(16), nullable=False, index=True)
    franja = Column(String(16), nullable=False)
    progress = Column(JSONB, nullable=False)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Exp789Velocidad(Base):
    """PageSpeed, CrUX y peso del HTML. Un hueco queda vacío, con motivo."""

    __tablename__ = "exp789_velocidad"
    __table_args__ = (
        UniqueConstraint("company_id", "franja", "fecha", name="uq_exp789_velocidad_company_franja_fecha"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String(36), ForeignKey("exp789_velocidad_jobs.job_id"), nullable=False, index=True)
    company_id = Column(String(36), nullable=False, index=True)
    celda_id = Column(String(64), nullable=False, index=True)
    franja = Column(String(16), nullable=False)
    fecha = Column(String(10), nullable=False)
    measured_at = Column(DateTime(timezone=True), nullable=False)
    psi_score = Column(Float, nullable=True)
    psi_lcp_ms = Column(Float, nullable=True)
    psi_tbt_ms = Column(Float, nullable=True)
    psi_cls = Column(Float, nullable=True)
    psi_motivo = Column(Text, nullable=True)
    crux_disponible = Column(Boolean, nullable=False, default=False)
    crux_lcp_p75 = Column(Float, nullable=True)
    crux_inp_p75 = Column(Float, nullable=True)
    crux_cls_p75 = Column(Float, nullable=True)
    crux_motivo = Column(Text, nullable=True)
    html_bytes = Column(Integer, nullable=True)
    html_truncado = Column(Boolean, nullable=True)
    timeout_ms = Column(Integer, nullable=False)


class Exp789Ttfb(Base):
    """Una medición de TTFB. El timeout es un dato, no un valor inventado."""

    __tablename__ = "exp789_ttfb"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String(36), ForeignKey("exp789_velocidad_jobs.job_id"), nullable=False, index=True)
    company_id = Column(String(36), nullable=False, index=True)
    celda_id = Column(String(64), nullable=False)
    franja = Column(String(16), nullable=False)
    intento = Column(Integer, nullable=False)
    user_agent = Column(String(32), nullable=False)
    ttfb_ms = Column(Integer, nullable=True)
    timeout_alcanzado = Column(Boolean, nullable=False, default=False)
    status = Column(Integer, nullable=True)
    measured_at = Column(DateTime(timezone=True), nullable=False)


# Autopilot (proyectos / memoria / runs) — modelos en paquete dedicado
from app.dashboard.autopilot.models import (  # noqa: E402, F401
    AutopilotArtifact,
    AutopilotLlmUsage,
    AutopilotMemory,
    AutopilotProject,
    AutopilotRun,
)

# Mails del piloto (onboarding / seguimiento)
from app.dashboard.piloto_mails.models import PilotoActionBatch, PilotoMailSend  # noqa: E402, F401
