"""
CreceRank - FastAPI entry point.
"""
import asyncio
import logging
import os
import time
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware
from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT / ".env")

from app.chatgpt_ad_capture_zip import (
    build_chatgpt_ad_capture_zip,
    chatgpt_ad_capture_extension_version,
)
from app.public_env import cors_origin_variants, get_app_url, is_production_https

# Sin esto el root logger queda en WARNING y los logger.info de la app (timings de
# sources_panel, etc.) nunca llegan a los logs de Render.
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(levelname)s %(name)s: %(message)s",
)
for _noisy in ("httpx", "httpcore", "urllib3", "openai", "watchfiles"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

try:
    import jsonschema  # noqa: F401 — admin testing: validación del plan de contenidos
except ImportError:
    logger.warning(
        "Paquete jsonschema no instalado. El plan de contenidos (admin/testing) no pasará validación estricta. "
        "Instalación: python3 -m pip install jsonschema (mismo entorno que uvicorn)."
    )

# Build de Vite servido por FastAPI (mismo origen → cookies OK en incógnito). Ver app/spa_static.py
_spa_dir_env = (os.getenv("SERVE_SPA_DIR") or "").strip()
_spa_dist: Optional[Path] = None
if _spa_dir_env:
    _p = Path(_spa_dir_env)
    _spa_dist = _p.resolve() if _p.is_absolute() else (_ROOT / _p).resolve()

# Producción HTTPS: SameSite=None + Secure (obligatorio para cookies cross-site).
# Importante para OAuth Google: el GET /auth/callback llega como navegación desde accounts.google.com;
# con SameSite=Lax, Safari a menudo NO manda la cookie de sesión (state OAuth) → authorize_access_token falla
# o no se persiste la sesión → /auth/me 401. None + Secure corrige móvil; mismo origen SPA+API también lo tolera.
_is_production = is_production_https()

# Override explícito: lax | none | strict (solo usar lax si no usás login Google en ese entorno)
_session_same_site_raw = os.getenv("SESSION_SAME_SITE", "").strip().lower()
if _session_same_site_raw in ("lax", "none", "strict"):
    _session_same_site = _session_same_site_raw
    _session_https_only = os.getenv("SESSION_HTTPS_ONLY", "").strip().lower() in ("1", "true", "yes") or (
        _session_same_site == "none"
    )
else:
    _session_same_site = "none" if _is_production else "lax"
    _session_https_only = _is_production

try:
    _session_max_age = int(os.getenv("SESSION_MAX_AGE", str(14 * 24 * 60 * 60)))
    _session_max_age = max(300, min(_session_max_age, 365 * 24 * 60 * 60))
except ValueError:
    _session_max_age = 14 * 24 * 60 * 60


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """
    Migraciones opcionales al arrancar (run_startup_migrations).
    En Render con SKIP_STARTUP_MIGRATIONS=1 suelen aplicarse solo en preDeploy (ver render.yaml).
    Sin esa variable: útil en local con solo `uvicorn` sin haber corrido alembic antes.
    """
    from app.startup_migrations import run_startup_migrations

    try:
        await asyncio.to_thread(run_startup_migrations)
    except Exception:
        # Asegurar traceback en stderr (Render a veces no muestra logger.exception del app)
        traceback.print_exc()
        logger.exception(
            "Migraciones al inicio fallaron. Revisá DATABASE_URL, o en Shell: "
            "cd al repo && alembic upgrade head. Para omitir: SKIP_STARTUP_MIGRATIONS=1"
        )
        raise

    def _seed_chatgpt_ad_prompts():
        from pathlib import Path

        from app.database import SessionLocal
        from app.dashboard.chatgpt_ad_categories import backfill_ad_categories
        from app.dashboard.chatgpt_ad_seed_prompts import load_seed_csvs

        data_dir = Path(__file__).resolve().parents[1] / "data"
        csv_paths = sorted(data_dir.glob("prompts-semilla-ads-*.csv"))
        if not csv_paths:
            raise FileNotFoundError("No se encontraron catálogos de prompts de ChatGPT Ads")
        db = SessionLocal()
        try:
            result = load_seed_csvs(csv_paths, db, default_language="es-MX")
            logger.info("ChatGPT ad seed prompts sincronizados: %s", result)
            updated_categories = backfill_ad_categories(db)
            logger.info(
                "Categorías de creativos ChatGPT Ads sincronizadas: %s",
                updated_categories,
            )
        finally:
            db.close()

    try:
        await asyncio.to_thread(_seed_chatgpt_ad_prompts)
    except Exception:
        traceback.print_exc()
        logger.exception("No se pudieron sincronizar los prompts semilla de ChatGPT Ads")
        raise

    try:
        from app.dashboard.cloro_async import cloro_transport_mode_label

        logger.info("Cloro API transport (default): %s", cloro_transport_mode_label())
    except Exception:
        logger.debug("Cloro transport label omitido al arranque", exc_info=True)

    def _resume_queue():
        try:
            from app.dashboard.scan_queue import resume_scan_queue_after_startup

            resume_scan_queue_after_startup()
        except Exception:
            logger.exception("No se pudo reanudar la cola de análisis tras el arranque")

    def _cleanup_admin_jobs():
        try:
            from app.dashboard.admin_brand_overlap_test import fail_orphaned_brand_overlap_jobs_on_startup
            from app.dashboard.admin_bulk_prompt_test import fail_orphaned_bulk_prompt_jobs_on_startup
            from app.dashboard.admin_chatgpt_ad_library import fail_orphaned_ad_library_jobs_on_startup
            from app.dashboard.admin_es_en_experiment import fail_orphaned_es_en_jobs_on_startup

            fail_orphaned_brand_overlap_jobs_on_startup()
            fail_orphaned_bulk_prompt_jobs_on_startup()
            fail_orphaned_ad_library_jobs_on_startup()
            fail_orphaned_es_en_jobs_on_startup()
            from app.database import SessionLocal
            from app.dashboard.chatgpt_ad_manual import ingest_bundled_manual_ads

            db = SessionLocal()
            try:
                ingest_bundled_manual_ads(db)
            finally:
                db.close()
        except Exception:
            logger.exception("No se pudieron limpiar admin testing jobs huérfanos al arranque")

    await asyncio.to_thread(_resume_queue)
    await asyncio.to_thread(_cleanup_admin_jobs)
    yield


_enable_api_docs = not _is_production

app = FastAPI(
    title="CreceRank",
    description="Medir visibilidad de marcas en LLMs (GEO)",
    version="0.1.0",
    lifespan=_lifespan,
    docs_url="/docs" if _enable_api_docs else None,
    redoc_url="/redoc" if _enable_api_docs else None,
    openapi_url="/openapi.json" if _enable_api_docs else None,
)
if not _enable_api_docs:
    logger.info("OpenAPI docs deshabilitados (producción HTTPS)")

app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SECRET_KEY", "change-me-in-production-min-32-chars"),
    same_site=_session_same_site,
    https_only=_session_https_only,
    max_age=_session_max_age,
)
logger.info(
    "Session cookie: same_site=%s https_only=%s max_age=%s (prod=%s)",
    _session_same_site,
    _session_https_only,
    _session_max_age,
    _is_production,
)
_cors_raw = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
)
_cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()]
# Misma máquina: abrir la SPA como http://127.0.0.1:5173 vs http://localhost:5173 cambia el origen del fetch.
for _o in list(_cors_origins):
    if "://localhost:" in _o:
        _alt = _o.replace("://localhost:", "://127.0.0.1:", 1)
        if _alt not in _cors_origins:
            _cors_origins.append(_alt)
    elif "://127.0.0.1:" in _o:
        _alt = _o.replace("://127.0.0.1:", "://localhost:", 1)
        if _alt not in _cors_origins:
            _cors_origins.append(_alt)
for _u in (
    (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/"),
    get_app_url(),
    (os.getenv("FRONTEND_URL") or "").strip().rstrip("/"),
    "https://crecerank.com",
    "https://www.crecerank.com",
    "https://chatgpt.com",
    "https://chat.openai.com",
    "https://claude.ai",
    "https://www.claude.ai",
    "https://console.anthropic.com",
    "https://platform.openai.com",
):
    for _o in cors_origin_variants(_u):
        if _o and _o not in _cors_origins:
            _cors_origins.append(_o)
logger.info("CORS allow_origins=%s", _cors_origins)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Comprime respuestas JSON grandes (panel/sources/prompts ~80-130kB) antes de salir a la red.
app.add_middleware(GZipMiddleware, minimum_size=1024)

_TIMING_PREFIXES = ("/dashboard", "/setup", "/auth", "/billing", "/admin", "/mcp", "/.well-known")


@app.middleware("http")
async def _request_timing_middleware(request: Request, call_next):
    """Loguea método, ruta, status y ms de cada request de API para diagnosticar latencia en prod."""
    path = request.url.path
    if not path.startswith(_TIMING_PREFIXES):
        return await call_next(request)
    start = time.monotonic()
    response = await call_next(request)
    elapsed_ms = int((time.monotonic() - start) * 1000)
    query = request.url.query
    logger.info(
        "req %s %s%s status=%s ms=%s",
        request.method,
        path,
        f"?{query}" if query else "",
        response.status_code,
        elapsed_ms,
    )
    return response


# Import models so that Base.metadata has all tables (for create_all / Alembic)
from app.auth import models as auth_models  # noqa: F401, E402
from app.setup import models as setup_models  # noqa: F401, E402
from app.dashboard import models as dashboard_models  # noqa: F401, E402
from app.dashboard.autopilot import models as autopilot_models  # noqa: F401, E402
from app.dashboard.cms import models as cms_models  # noqa: F401, E402
from app.billing import models as billing_models  # noqa: F401, E402
from app.referrals import models as referral_models  # noqa: F401, E402
from app.audit import models as audit_models  # noqa: F401, E402
from app.mcp import models as mcp_models  # noqa: F401, E402


@app.get("/health")
def health():
    return {"status": "ok"}


from app.auth.routes import router as auth_router
from app.setup.routes import router as setup_router
from app.setup.brand_share_routes import router as brand_share_router
from app.dashboard.routes import router as dashboard_router
from app.dashboard.ga4_routes import router as ga4_dashboard_router
from app.billing.routes import router as billing_router
from app.admin_audit.routes import router as admin_audit_router
from app.cron_routes import router as cron_router
from app.crm_export_routes import router as crm_export_router
from app.public_routes import router as public_router
from app.mcp.oauth_routes import router as mcp_oauth_router
from app.mcp.http import router as mcp_http_router
from app.mcp.account_routes import router as mcp_account_router
from app.legal.routes import router as legal_router

from app.dashboard.content_gap_routes import router as content_gap_router
from app.dashboard.content_studio_routes import router as content_studio_router
from app.dashboard.content_studio_routes import user_router as content_studio_user_router
from app.dashboard.ugc_mention_routes import router as ugc_mention_router
from app.dashboard.geo_digest_routes import router as geo_digest_router
from app.dashboard.gmb_profile_routes import router as gmb_profile_router
from app.dashboard.competitor_intel_routes import router as competitor_intel_router
from app.dashboard.geo_digest_user_routes import router as geo_digest_user_router
from app.dashboard.geo_business_opportunities_routes import router as geo_business_opportunities_router
from app.dashboard.piloto_mails.user_routes import router as piloto_actions_user_router
from app.email_stats.routes import admin_router as email_stats_admin_router, webhook_router as resend_webhook_router
from app.dashboard.admin_metrics_routes import router as admin_metrics_router
from app.dashboard.autopilot.admin_routes import router as autopilot_admin_router
from app.dashboard.cms.admin_routes import router as cms_admin_router
from app.dashboard.piloto_mails.routes import router as piloto_mails_router
from app.dashboard.piloto_mails import models as piloto_mails_models  # noqa: F401
from app.referrals.routes import router as referrals_router

app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(referrals_router, prefix="/auth", tags=["referrals"])
app.include_router(referrals_router, prefix="/api/auth", tags=["referrals"], include_in_schema=False)
app.include_router(content_gap_router, prefix="/auth", tags=["content-gap"])
app.include_router(content_studio_router, prefix="/auth", tags=["content-studio"])
app.include_router(ugc_mention_router, prefix="/auth", tags=["ugc-mentions"])
app.include_router(geo_digest_router, prefix="/auth", tags=["geo-digest"])
app.include_router(gmb_profile_router, prefix="/auth", tags=["google-maps-profile"])
app.include_router(competitor_intel_router, prefix="/auth", tags=["competitor-intel"])
app.include_router(autopilot_admin_router, prefix="/auth", tags=["admin-autopilot"])
app.include_router(
    autopilot_admin_router,
    prefix="/api/auth",
    tags=["admin-autopilot"],
    include_in_schema=False,
)
app.include_router(piloto_mails_router, prefix="/auth", tags=["piloto-mails"])
app.include_router(
    piloto_mails_router,
    prefix="/api/auth",
    tags=["piloto-mails"],
    include_in_schema=False,
)
app.include_router(cms_admin_router, prefix="/auth", tags=["admin-cms"])
app.include_router(
    cms_admin_router,
    prefix="/api/auth",
    tags=["admin-cms"],
    include_in_schema=False,
)
# Alias /api/auth (mismo patrón que /api/dashboard): proxies que solo enrutan /api/* al backend.
app.include_router(
    auth_router,
    prefix="/api/auth",
    tags=["auth"],
    include_in_schema=False,
)
app.include_router(
    content_gap_router,
    prefix="/api/auth",
    tags=["content-gap"],
    include_in_schema=False,
)
app.include_router(
    content_studio_router,
    prefix="/api/auth",
    tags=["content-studio"],
    include_in_schema=False,
)
app.include_router(
    ugc_mention_router,
    prefix="/api/auth",
    tags=["ugc-mentions"],
    include_in_schema=False,
)
app.include_router(
    geo_digest_router,
    prefix="/api/auth",
    tags=["geo-digest"],
    include_in_schema=False,
)
app.include_router(
    gmb_profile_router,
    prefix="/api/auth",
    tags=["google-maps-profile"],
    include_in_schema=False,
)
app.include_router(
    competitor_intel_router,
    prefix="/api/auth",
    tags=["competitor-intel"],
    include_in_schema=False,
)
app.include_router(public_router, prefix="/public", tags=["public"])
app.include_router(setup_router, prefix="/setup", tags=["setup"])
app.include_router(brand_share_router, prefix="/setup", tags=["setup"])
app.include_router(dashboard_router, prefix="/dashboard", tags=["dashboard"])
app.include_router(ga4_dashboard_router, prefix="/dashboard", tags=["dashboard-ga4"])
# Alias para proxies que solo reenvían /api/* al backend (evita 404 genérico en POST /dashboard/*).
app.include_router(
    dashboard_router,
    prefix="/api/dashboard",
    tags=["dashboard"],
    include_in_schema=False,
)
app.include_router(
    ga4_dashboard_router,
    prefix="/api/dashboard",
    tags=["dashboard-ga4"],
    include_in_schema=False,
)
app.include_router(geo_digest_user_router, prefix="/dashboard", tags=["dashboard-geo-digest"])
app.include_router(
    geo_digest_user_router,
    prefix="/api/dashboard",
    tags=["dashboard-geo-digest"],
    include_in_schema=False,
)
app.include_router(
    geo_business_opportunities_router,
    prefix="/dashboard",
    tags=["dashboard-geo-business-opportunities"],
)
app.include_router(
    geo_business_opportunities_router,
    prefix="/api/dashboard",
    tags=["dashboard-geo-business-opportunities"],
    include_in_schema=False,
)
app.include_router(piloto_actions_user_router, prefix="/dashboard", tags=["dashboard-piloto-actions"])
app.include_router(
    piloto_actions_user_router,
    prefix="/api/dashboard",
    tags=["dashboard-piloto-actions"],
    include_in_schema=False,
)
app.include_router(content_studio_user_router, prefix="/dashboard", tags=["dashboard-content-studio"])
app.include_router(
    content_studio_user_router,
    prefix="/api/dashboard",
    tags=["dashboard-content-studio"],
    include_in_schema=False,
)
app.include_router(billing_router, prefix="/billing", tags=["billing"])
app.include_router(admin_audit_router, prefix="/admin", tags=["admin-audit"])
# Alias bajo /api/admin (mismo patrón que /api/dashboard): proxies o clientes que solo enrutan /api/*.
app.include_router(
    admin_audit_router,
    prefix="/api/admin",
    tags=["admin-audit"],
    include_in_schema=False,
)
# Métricas de email (Resend): webhook público firmado + agregados admin (Actividad → Emails).
app.include_router(resend_webhook_router, tags=["email-webhooks"])
app.include_router(resend_webhook_router, prefix="/api", tags=["email-webhooks"], include_in_schema=False)
app.include_router(email_stats_admin_router, prefix="/admin", tags=["admin-email-stats"])
app.include_router(email_stats_admin_router, prefix="/api/admin", tags=["admin-email-stats"], include_in_schema=False)
app.include_router(admin_metrics_router, prefix="/admin", tags=["admin-metrics"])
app.include_router(admin_metrics_router, prefix="/api/admin", tags=["admin-metrics"], include_in_schema=False)
app.include_router(cron_router, prefix="/internal/cron", tags=["internal-cron"])
app.include_router(crm_export_router, prefix="/internal/crm", tags=["internal-crm"])
app.include_router(legal_router, tags=["legal"])
app.include_router(mcp_oauth_router, tags=["mcp-oauth"])
app.include_router(mcp_http_router, tags=["mcp"])
app.include_router(mcp_account_router, tags=["mcp-account"])
# Alias /api/mcp/account for proxies that only route /api/*.
app.include_router(mcp_account_router, prefix="/api", tags=["mcp-account"], include_in_schema=False)


@app.middleware("http")
async def _security_headers_middleware(request: Request, call_next):
    from app.security_headers import apply_security_headers

    response = await call_next(request)
    apply_security_headers(response, request, production=_is_production)
    return response


@app.middleware("http")
async def _internal_routes_no_cdn_cache(request: Request, call_next):
    """
    Evita que proxies/CDN (p. ej. Cloudflare) cacheen APIs como si fueran la SPA.
    app.crecerank.com llegó a servir HIT HTML en /auth/admin/... y la extensión veía
    «devolvió HTML, no JSON».
    """
    response = await call_next(request)
    from app.spa_static import _is_api_get_path

    path = request.url.path
    if _is_api_get_path(path) or path.startswith("/internal"):
        response.headers["Cache-Control"] = "private, no-store, max-age=0, must-revalidate"
        response.headers["CDN-Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    return response


@app.exception_handler(Exception)
async def catch_all_exception_handler(request: Request, exc: Exception):
    """Si falla algo en /auth/callback (ej. DB), redirigir al frontend en vez de 500."""
    # Re-lanzar HTTPException rompe el handler de Starlette → 500 text/plain sin CORS (el front ve «red o CORS»).
    if isinstance(exc, StarletteHTTPException):
        return await http_exception_handler(request, exc)
    if isinstance(exc, RequestValidationError):
        return await request_validation_exception_handler(request, exc)
    if request.url.path == "/auth/callback":
        logger.exception("Unhandled exception in /auth/callback: %s", exc)
        from app.auth.routes import _spa_public_origin

        frontend = _spa_public_origin(request)
        return RedirectResponse(url=f"{frontend.rstrip('/')}/?error=callback", status_code=302)
    logger.exception("Unhandled exception for %s %s", request.method, request.url.path)
    detail = "Error interno del servidor."
    if not _is_production:
        detail = f"Error interno del servidor: {str(exc)[:500]}"
    return JSONResponse(
        status_code=500,
        content={"detail": detail},
    )


@app.get("/chatgpt-ad-capture/version")
def chatgpt_ad_capture_version():
    version = chatgpt_ad_capture_extension_version()
    return JSONResponse(
        content={"version": version, "filename": f"chatgpt-ad-capture-{version}.zip"},
        headers={
            "Cache-Control": "private, no-store, max-age=0, must-revalidate",
            "CDN-Cache-Control": "no-store",
            "Pragma": "no-cache",
        },
    )


@app.get("/chatgpt-ad-capture.zip")
def download_chatgpt_ad_capture_zip():
    """Zip generado desde chrome-extension/chatgpt-ad-capture (no un .zip estático viejo)."""
    version = chatgpt_ad_capture_extension_version()
    try:
        payload = build_chatgpt_ad_capture_zip()
    except FileNotFoundError as exc:
        raise StarletteHTTPException(status_code=404, detail="Extensión no encontrada") from exc
    return Response(
        content=payload,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="chatgpt-ad-capture-{version}.zip"',
            "Cache-Control": "private, no-store, max-age=0, must-revalidate",
            "CDN-Cache-Control": "no-store",
            "Pragma": "no-cache",
        },
    )


_spa_active = _spa_dist is not None and (_spa_dist / "index.html").is_file()
if _spa_active:
    from app.spa_static import attach_spa_dist

    attach_spa_dist(app, _spa_dist)
    logger.info("SERVE_SPA_DIR: sirviendo SPA desde %s", _spa_dist)
elif _spa_dir_env:
    logger.warning(
        "SERVE_SPA_DIR=%s pero no hay index.html en %s — se omite el SPA embebido",
        _spa_dir_env,
        _spa_dist,
    )


if not _spa_active:

    @app.get("/")
    def root(request: Request):
        """
        Sin SPA embebida: si APP_URL apunta al frontend en otro dominio, redirigir navegadores
        HTML (p. ej. tras OAuth que cayó en la raíz del API) en lugar de devolver JSON.
        """
        accept = (request.headers.get("accept") or "").lower()
        app_u = get_app_url()
        explicit_app = (os.getenv("APP_URL") or "").strip()
        try:
            fe_host = (urlparse(app_u).hostname or "").lower()
            req_host = (request.url.hostname or "").lower()
            if (
                "text/html" in accept
                and explicit_app
                and fe_host
                and req_host
                and fe_host != req_host
            ):
                return RedirectResponse(url=f"{app_u.rstrip('/')}/", status_code=302)
        except Exception:
            pass
        return {
            "app": "CreceRank",
            "docs": "/docs",
            "health": "/health",
            "auth_login": "/auth/login",
        }


class ForceHTTPSInProductionMiddleware(BaseHTTPMiddleware):
    """Redirige http → https cuando el proxy indica HTTP (p. ej. entrada sin https:// o balanceador en puerto 80)."""

    async def dispatch(self, request: Request, call_next):
        if not is_production_https():
            return await call_next(request)
        proto = (
            (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip().lower()
        )
        if proto != "http":
            return await call_next(request)
        raw_h = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").strip()
        host = raw_h.split(",")[0].strip()
        if not host:
            return await call_next(request)
        path = request.url.path or "/"
        q = request.url.query
        dest = f"https://{host}{path}"
        if q:
            dest = f"{dest}?{q}"
        return RedirectResponse(url=dest, status_code=301)


# Registrado al final: capa más externa (antes de SPA, CORS y sesión).
app.add_middleware(ForceHTTPSInProductionMiddleware)
