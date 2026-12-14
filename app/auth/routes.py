"""
Google OAuth login, callback, logout; registro e inicio con email/contraseña.
"""
import hashlib
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from fastapi import APIRouter, Request, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response, StreamingResponse
from itsdangerous import BadSignature, SignatureExpired
from pydantic import BaseModel, Field
from app.dashboard.daily_auto_scan import count_weekly_cron_active_brands, weekly_cron_shard_count
from sqlalchemy import func, or_
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from copy import deepcopy
from authlib.integrations.starlette_client import OAuth
from authlib.integrations.base_client.errors import MismatchingStateError, OAuthError
from starlette.config import Config

from app.auth.oauth_cache import oauth_db_cache
from app.auth.jwt_access import create_access_token, decode_access_token_user_id

from app.database import get_db
from app.auth.service import (
    get_or_create_user,
    get_user_by_id,
    get_user_by_email,
    register_user,
    user_has_any_completed_scan,
    user_has_any_completed_scan_owned,
    user_has_visible_scan,
    user_post_registration_onboarding_done,
    mark_post_registration_onboarding_seen,
    verify_password,
)
from app.auth.models import User
from app.audit.models import AuditEvent
from app.setup.models import AnalysisPrompt, Brand, BrandVariation
from app.setup.brand_access import user_has_shared_brand_access
from app.setup.context import ensure_brand_accessible, get_active_brand
from app.plans import (
    PLAN_AGENCIA,
    PLAN_CORTESIA,
    PLAN_EQUIPO,
    PLAN_INICIAL,
    PLAN_PRUEBA,
    PLAN_PROFESIONAL,
    VALID_PLANS,
    can_export_white_label_analysis_pdf,
    effective_plan,
    has_payment_method_linked,
    is_platform_admin,
    is_trial_period_expired,
    max_brands_for_plan,
    max_prompt_slots_for_user,
    monthly_price_usd,
    plan_display_name,
    stored_plan,
    trial_end_utc,
    user_requires_subscription_paywall,
)
from app.auth.signup_token import make_signup_token, load_signup_token
from app.auth.email_resend import notify_operator_user_bug_report, send_signup_link_email
from app.audit.service import record_audit_event
from app.auth.native_client import (
    ios_supports_iap,
    is_ios_companion,
    is_native_free_client,
    max_brands_for_context,
    max_prompt_slots_for_context,
    native_client_id,
)
from app.public_env import cors_origin_variants, get_app_url, get_backend_url, is_production_https
from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    domain_from_brand_url,
    fetch_current_domain_rating,
    fetch_top50_branded_stats,
)
from app.dashboard import dataforseo_client as dfs_client
from app.dashboard.dataforseo_client import fetch_page_text_content_parsing_live
from app.dashboard.content_plan_page_context import (
    build_onpage_excerpt_for_prompt,
    extract_seeds_from_markdown,
    fallback_search_phrases_from_prompts,
    home_url_from_brand_url,
)
from app.dashboard.content_plan_demo import (
    align_reddit_suggested_comments_with_threads,
    build_admin_demo_content_plan,
    build_heuristic_creative_rows,
    content_plan_slots,
    fetch_sitemap_url_count,
    format_reddit_threads_for_openai,
    jsonschema_installed,
    validate_content_plan,
    origin_from_brand_url,
)
from app.dashboard.content_plan_reddit_serp import (
    enrich_reddit_threads_with_body_text,
    fetch_reddit_threads_for_content_plan,
)
from app.dashboard.content_plan_images import attach_visual_assets_to_plan
from app.dashboard.content_plan_openai import content_plan_output_english, generate_plan_creative_copy
from app.dashboard.content_plan_service import (
    brand_content_plan_cache_blob,
    build_and_persist_content_recommendations_for_brand,
    next_monday_utc_midnight_ms,
)
from app.dashboard.geo_playbook import (
    _citation_sources_from_scan,
    geo_actionables_done_map,
    preview_geo_playbook,
    resolve_program_anchor_at,
)
from app.dashboard.models import Scan
from app.dashboard.admin_bulk_prompt_test import (
    get_bulk_job,
    list_persisted_bulk_jobs,
    start_bulk_prompt_sources_job,
)
from app.dashboard.admin_repeat_prompt_test import (
    get_repeat_prompt_job,
    list_repeat_prompt_jobs,
    start_repeat_prompt_job,
)
from app.dashboard import admin_chatgpt_ad_library as ad_library_admin
from app.dashboard import admin_chatgpt_ad_library_catalog as ad_library_catalog
from app.dashboard.admin_es_en_experiment import (
    build_export_zip,
    get_es_en_experiment_job,
    job_is_exportable,
    list_es_en_experiment_jobs,
    preview_es_en_experiment,
    resume_es_en_experiment_job,
    start_es_en_experiment_job,
)
from app.dashboard import admin_google_chatgpt_overlap as gco
from app.dashboard import admin_exp789_census as exp789

logger = logging.getLogger(__name__)


def _brand_content_plan_cache_blob(brand: Brand) -> Optional[dict]:
    return brand_content_plan_cache_blob(brand)


def _next_monday_utc_midnight_ms(now: Optional[datetime] = None) -> int:
    return next_monday_utc_midnight_ms(now)


router = APIRouter()

# Evita enviar por error el token JWT largo en el campo "password" (confunde a bcrypt).
_MAX_PASSWORD_CHARS = 128

# Sin env_file: OAuth lee solo os.environ (Render, Docker). En local, main.py hace load_dotenv antes de importar esto.
config = Config()
oauth = OAuth(config, cache=oauth_db_cache)
oauth.register(
    name="google",
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)


def _localhost_different_ports(app_url: str, backend_url: str) -> bool:
    """Dev con Vite: APP en :5173 y API en :8000 → el callback OAuth debe ir por el proxy (misma cookie que /auth/me)."""
    try:
        a, b = urlparse(app_url), urlparse(backend_url)
        local = {"localhost", "127.0.0.1"}
        if a.hostname not in local or b.hostname not in local:
            return False
        return a.netloc != b.netloc
    except Exception:
        return False


def _oauth_hostname(url: str) -> str:
    try:
        return (urlparse((url or "").strip().rstrip("/")).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


def _is_split_api_on_render() -> bool:
    """
    Front (APP_URL) en dominio propio y API público en *.onrender.com.
    En ese caso el OAuth empieza en Render y el callback debe registrarse con el host de Render,
    aunque APP_URL / BACKEND_URL apunten al dominio custom.
    """
    render_u = (os.getenv("RENDER_EXTERNAL_URL") or "").strip()
    backend_e = (os.getenv("BACKEND_URL") or "").strip()
    if not render_u:
        return False
    render_h = _oauth_hostname(render_u)
    back_h = _oauth_hostname(backend_e) if backend_e else ""
    return bool(render_h and back_h and render_h != back_h and "onrender.com" in render_h)


def _allowed_oauth_hostnames() -> set[str]:
    """
    Hostnames permitidos para armar redirect_uri según el Host de la petición.
    Incluye APP_URL, BACKEND_URL, RENDER_EXTERNAL_URL (con variantes www / sin www como CORS)
    y OAUTH_ALLOWED_HOSTS (coma-separado).
    """
    out: set[str] = set()
    for key in ("APP_URL", "BACKEND_URL", "RENDER_EXTERNAL_URL"):
        u = (os.getenv(key) or "").strip()
        if not u:
            continue
        for variant in cors_origin_variants(u.rstrip("/")):
            try:
                h = (urlparse(variant).hostname or "").lower()
                if h:
                    out.add(h)
            except Exception:
                pass
    for part in (os.getenv("OAUTH_ALLOWED_HOSTS") or "").split(","):
        p = part.strip().lower()
        if p:
            out.add(p.split(":")[0])
    return out


def _oauth_base_from_incoming_request(request: Request) -> Optional[str]:
    """
    Si entrás por app.crecerank.com pero RENDER_EXTERNAL_URL sigue siendo *.onrender.com,
    igual usamos el Host real para redirect_uri (debe estar en la lista permitida y en Google Console).
    """
    allowed = _allowed_oauth_hostnames()
    if not allowed:
        return None
    raw = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").strip()
    if not raw:
        return None
    forwarded = raw.split(",")[0].strip()
    host_key = forwarded.split(":")[0].lower()
    if host_key not in allowed:
        return None
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        proto = "https"
    return f"{proto}://{forwarded}".rstrip("/")


def _spa_public_origin(request: Optional[Request] = None) -> str:
    """
    Origen de la SPA para redirects tras OAuth (éxito o error).

    Si APP_URL está definido y el callback llega en un host distinto al de la SPA (p. ej. API en
    crecerank.onrender.com con APP_URL=app.crecerank.com), devolvemos APP_URL: evita redirigir al
    backend sin SPA embebida, que devuelve JSON 404 y en móvil parece que "no loguea".

    En local con Vite (APP_URL :5173, API :8000), el callback llega con Host localhost:8000; como el
    hostname coincide con APP_URL, se compara netloc con BACKEND_URL y se fuerza APP_URL.

    Sin APP_URL explícito, prioriza el Host del callback (dominio custom unificado, etc.).
    """
    app_u = get_app_url()
    explicit_app = (os.getenv("APP_URL") or "").strip()

    if request is None:
        return app_u

    backend_u = get_backend_url()
    try:
        raw_h = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").strip()
        cb_host = raw_h.split(",")[0].strip().split(":")[0].lower()
        app_host = (urlparse(app_u).hostname or "").lower()
        backend_host = (urlparse(backend_u).hostname or "").lower()
        cb_norm = cb_host.removeprefix("www.")
        app_norm = app_host.removeprefix("www.")
        back_norm = backend_host.removeprefix("www.")
    except Exception:
        raw_h = ""
        cb_norm = ""
        app_norm = ""
        back_norm = ""

    # Vite (:5173) + API (:8000): mismo hostname (localhost / 127.0.0.1), distinto puerto. El bloque de abajo
    # compara solo hostname y confunde localhost:8000 con localhost:5173 → hay que volver siempre a APP_URL
    # cuando el callback llegó al netloc del backend (p. ej. GA4 OAuth en /dashboard/ga4/oauth/callback).
    if explicit_app and _localhost_different_ports(app_u, backend_u) and raw_h:
        fwd0 = raw_h.split(",")[0].strip()
        back_netloc = (urlparse(backend_u).netloc or "").lower()
        if fwd0.lower() == back_netloc:
            return app_u.rstrip("/")

    # Deploy separado: callback en *.onrender.com (o BACKEND_URL distinto) pero la SPA en APP_URL.
    if explicit_app and cb_norm and app_norm and cb_norm != app_norm:
        return app_u.rstrip("/")

    built = _oauth_base_from_incoming_request(request)
    if built:
        built_h = _oauth_hostname(built)
        if explicit_app and app_norm and built_h and built_h != app_norm:
            return app_u.rstrip("/")
        return built
    raw = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").strip()
    if not raw:
        return app_u
    forwarded = raw.split(",")[0].strip()
    host_key = forwarded.split(":")[0].lower()
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        proto = "https"
    if is_production_https() or host_key in ("localhost", "127.0.0.1"):
        return f"{proto}://{forwarded}".rstrip("/")
    return app_u


def oauth_redirect_base(request: Optional[Request] = None) -> str:
    """
    Origen público para redirect_uri de Google.
    - OAUTH_REDIRECT_BASE: override explícito (debe coincidir con Google Cloud Console).
    - Si hay Request y Host está en APP_URL / BACKEND_URL / RENDER_EXTERNAL_URL / OAUTH_ALLOWED_HOSTS: ese origen.
    - Deploy separado (Static Site + API en Render): aunque BACKEND_URL=APP_URL sea el dominio custom,
      el callback OAuth usa el host de Render donde vive el API (p. ej. crecerank.onrender.com).
    - Local multi-puerto: APP_URL (p. ej. :5173) para que Set-Cookie quede en el origen de la SPA.
    - Si no: BACKEND_URL (producción o API directa).
    """
    explicit = (os.getenv("OAUTH_REDIRECT_BASE") or "").strip().rstrip("/")
    if explicit:
        return explicit
    render_u = (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if request is not None:
        from_request = _oauth_base_from_incoming_request(request)
        if from_request:
            if _is_split_api_on_render() and render_u:
                req_h = _oauth_hostname(from_request)
                render_h = _oauth_hostname(render_u)
                if req_h == render_h:
                    return from_request
            return from_request
    app_url = get_app_url()
    backend = get_backend_url()
    if app_url and _localhost_different_ports(app_url, backend):
        return app_url
    if _is_split_api_on_render() and render_u:
        return render_u
    return backend


class LoginEmailBody(BaseModel):
    email: str
    password: str


class EmailSignupBody(BaseModel):
    email: str
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    utm_content: Optional[str] = None
    referrer: Optional[str] = None
    referral_code: Optional[str] = None


class CompleteSignupBody(BaseModel):
    token: str
    password: str
    # event_id del pixel Meta para deduplicar con CAPI
    event_id: Optional[str] = None
    fbp: Optional[str] = None
    fbc: Optional[str] = None
    # Cookies del pixel de OpenAI Ads (__oppref / __obref) leídas en el navegador
    oai_oppref: Optional[str] = None
    oai_obref: Optional[str] = None


def _schedule_openai_registration(
    request: Request,
    user: User,
    *,
    source_url: Optional[str],
    oppref: Optional[str] = None,
    obref: Optional[str] = None,
) -> Optional[str]:
    """
    OpenAI Ads `registration_completed` por Conversions API, SOLO con la cuenta ya creada.
    Devuelve el event id estable (`signup_<user_id>`) para que el pixel del navegador
    dispare el mismo evento y OpenAI lo deduplique. Nunca lanza.
    """
    try:
        from app.integrations.openai_capi import (
            oai_cookies_from_request,
            schedule_registration_completed,
        )

        cookie_oppref, cookie_obref = oai_cookies_from_request(request)
        return schedule_registration_completed(
            user_id=user.id,
            email=user.email,
            source_url=source_url,
            client_ip=_client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:1024] or None,
            oppref=(oppref or "").strip() or cookie_oppref,
            obref=(obref or "").strip() or cookie_obref,
        )
    except Exception:
        logger.exception("OpenAI CAPI schedule (signup) falló")
        return None


def _client_ip(request: Request) -> Optional[str]:
    from app.integrations.meta_capi import client_ip_from_request

    return client_ip_from_request(request)


def _user_id_from_session_or_jwt(request: Request) -> Optional[str]:
    """
    Cookie de sesión primero; si no hay (móvil / Safari / ITP), JWT Bearer del header.
    El front guarda `crecerank_access_token` y api.js manda Authorization en cada fetch.
    """
    uid = request.session.get("user_id")
    if uid:
        return str(uid)
    auth = (request.headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return decode_access_token_user_id(token)
    return None


def get_current_user_id(request: Request) -> Optional[str]:
    """Return user_id from session, JWT Bearer, or None."""
    return _user_id_from_session_or_jwt(request)


def get_real_actor_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Usuario que inició sesión (sin impersonación)."""
    user_id = _user_id_from_session_or_jwt(request)
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Usuario efectivo: si un admin impersona, devuelve el usuario objetivo."""
    real = get_real_actor_user(request, db)
    imp_id = request.session.get("impersonate_user_id")
    if imp_id and is_platform_admin(real):
        target = get_user_by_id(db, imp_id)
        if target:
            return target
    return real


class ImpersonateBody(BaseModel):
    user_id: str


class AdminSetPlanBody(BaseModel):
    plan: str


class AdminPolarDiscountCreateBody(BaseModel):
    """Crea un descuento con código en Polar (checkout puede aplicar el cupón si allow_discount_codes está activo)."""

    name: str = Field(..., min_length=1, max_length=200)
    code: str = Field(
        ...,
        min_length=3,
        max_length=256,
        pattern=r"^[a-zA-Z0-9]+$",
        description="Código alfanumérico que el cliente ingresa en el checkout.",
    )
    discount_type: str = Field(..., description="percentage | fixed_usd")
    duration: str = Field(..., description="once | forever | repeating")
    percent: Optional[float] = None
    amount_cents_usd: Optional[int] = None
    duration_in_months: Optional[int] = Field(
        default=None,
        ge=1,
        description="Obligatorio si duration=repeating (meses de facturas con descuento).",
    )
    max_redemptions: Optional[int] = Field(default=None, ge=1)
    product_ids: Optional[List[str]] = None


@router.get("/login")
async def login(request: Request):
    from app.auth.signup_attribution import attribution_from_request, remember_session_attribution

    remember_session_attribution(request, attribution_from_request(request))
    from app.referrals.service import normalize_slug

    referral_code = normalize_slug(request.query_params.get("ref"))
    if referral_code:
        request.session["referral_code"] = referral_code
    next_path = (request.query_params.get("next") or "").strip()
    if next_path.startswith("/integrations/mcp/"):
        request.session["mcp_oauth_next"] = next_path[:500]
    base = oauth_redirect_base(request)
    redirect_uri = f"{base}/auth/callback"
    # Debe coincidir carácter a carácter con "URI de redirección autorizadas" en Google Cloud Console
    logger.info("OAuth Google redirect_uri=%s (si Google bloquea, copiá esta URL exacta en la consola)", redirect_uri)
    # prompt=select_account: siempre mostrar selector de cuenta (útil tras cerrar sesión)
    return await oauth.google.authorize_redirect(request, redirect_uri, prompt="select_account")


def _frontend_url(path: str = "/", query: str = "", request: Optional[Request] = None) -> str:
    base = _spa_public_origin(request)
    path = path if path.startswith("/") else f"/{path}"
    url = f"{base}{path}"
    if query:
        url += "?" + query.lstrip("?")
    return url


def _html_redirect_after_oauth(absolute_url: str, access_token: str) -> HTMLResponse:
    """
    Guarda JWT en localStorage y redirige a la SPA con el mismo token en el hash (#cr_token=).

    En incógnito / restricciones de almacenamiento, localStorage puede fallar; App.jsx lee el hash
    (no viaja al servidor) y llama a setAccessToken antes de /auth/me.
    """
    import json

    safe_url = json.dumps(absolute_url)
    safe_tok = json.dumps(access_token)
    return HTMLResponse(
        status_code=200,
        media_type="text/html; charset=utf-8",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
        content=(
            "<!DOCTYPE html><html lang=\"es\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>CreceRank</title></head><body>"
            "<p style=\"font-family:system-ui;margin:2rem;\">Entrando…</p>"
            "<script>"
            f"(function(){{var t={safe_tok};var u={safe_url};"
            "try{localStorage.setItem('crecerank_access_token',t);}catch(e){}"
            "var b=String(u);var i=b.indexOf('#');if(i>=0)b=b.slice(0,i);"
            "window.location.replace(b+'#cr_token='+encodeURIComponent(t));"
            "})();"
            "</script></body></html>"
        ),
    )


@router.get("/callback", name="auth_callback")
async def auth_callback(request: Request, db: Session = Depends(get_db)):
    app_origin = _spa_public_origin(request)
    after_login = f"{app_origin.rstrip('/')}/"
    mcp_next = (request.session.pop("mcp_oauth_next", None) or "").strip()
    if mcp_next.startswith("/integrations/mcp/"):
        after_login = f"{app_origin.rstrip('/')}{mcp_next}"
    try:
        token = await oauth.google.authorize_access_token(request)
    except MismatchingStateError:
        logger.warning(
            "OAuth MismatchingState: state no encontrado (¿cookie de sesión bloqueada?). "
            "Con cache en DB esto no debería ocurrir salvo state expirado."
        )
        return RedirectResponse(url=_frontend_url("/", "error=access_denied", request), status_code=302)
    except OAuthError as e:
        logger.exception("OAuth error en callback: %s", e)
        return RedirectResponse(url=_frontend_url("/", "error=access_denied", request), status_code=302)
    except Exception as e:
        logger.exception("OAuth token exchange failed: %s", e)
        return RedirectResponse(url=_frontend_url("/", "error=access_denied", request), status_code=302)
    userinfo = token.get("userinfo")
    if not userinfo:
        # Authlib solo rellena userinfo si hay id_token + nonce en state; si falta nonce, pedimos userinfo al endpoint de Google.
        try:
            userinfo = await oauth.google.userinfo(token=token)
        except Exception as e:
            logger.exception("Google userinfo fallback failed: %s", e)
            userinfo = None
    if not userinfo:
        return RedirectResponse(url=_frontend_url("/", "error=no_userinfo", request), status_code=302)
    email = userinfo.get("email")
    if not email:
        return RedirectResponse(url=_frontend_url("/", "error=no_email", request), status_code=302)
    try:
        user, created = get_or_create_user(
            db,
            email=email,
            name=userinfo.get("name"),
            avatar_url=userinfo.get("picture"),
        )
        from app.auth.signup_attribution import apply_user_attribution, session_attribution

        oauth_attrs = session_attribution(request)
        if created or not (getattr(user, "signup_utm_source", None) or "").strip():
            try:
                apply_user_attribution(user, oauth_attrs)
                db.add(user)
                db.commit()
                db.refresh(user)
            except Exception:
                # Si la columna no existe aún en un entorno sin migrar, no bloquear el login OAuth.
                db.rollback()
        request.session.pop("signup_utm_source", None)
        request.session.pop("signup_attribution", None)
        referral_code = (request.session.pop("referral_code", None) or "").strip() or None
        if created and referral_code:
            try:
                from app.referrals.service import attribute_new_user

                if attribute_new_user(db, user, referral_code):
                    db.commit()
            except Exception:
                db.rollback()
                logger.warning("No se pudo atribuir el referido en el alta de Google", exc_info=True)
        request.session["user_id"] = user.id
        request.session["user_email"] = user.email
        logger.info("OAuth callback OK user_id=%s created=%s", user.id, created)
        record_audit_event(
            category="auth",
            action="auth.login.oauth",
            actor_user_id=user.id,
            subject_user_id=user.id,
            detail={"provider": "google", "created": bool(created)},
        )
        meta_event_id = None
        if created:
            try:
                from app.integrations.meta_capi import (
                    client_ip_from_request,
                    fbp_fbc_from_request,
                    schedule_complete_registration,
                )

                fbp, fbc = fbp_fbc_from_request(request)
                meta_event_id = schedule_complete_registration(
                    email=user.email,
                    user_id=user.id,
                    event_source_url=after_login,
                    client_ip=client_ip_from_request(request),
                    client_user_agent=(request.headers.get("user-agent") or "")[:1024] or None,
                    fbp=fbp,
                    fbc=fbc,
                    method="google",
                )
            except Exception:
                logger.exception("Meta CAPI schedule (oauth signup) falló")
            openai_event_id = _schedule_openai_registration(request, user, source_url=after_login)
            sep = "&" if "?" in after_login else "?"
            after_login = f"{after_login}{sep}cr_signup=1"
            if meta_event_id:
                after_login = f"{after_login}&cr_eid={meta_event_id}"
            if openai_event_id:
                after_login = f"{after_login}&cr_oeid={openai_event_id}"
        jwt_token = create_access_token(user.id)
        return _html_redirect_after_oauth(after_login, jwt_token)
    except OperationalError as e:
        db.rollback()
        logger.exception("Callback DB connection error (¿Postgres encendido y DATABASE_URL?): %s", e)
        return RedirectResponse(url=_frontend_url("/", "error=database", request), status_code=302)
    except (ProgrammingError, DataError) as e:
        db.rollback()
        logger.exception("Callback DB error (¿migraciones pendientes o columna corta?): %s", e)
        orig = str(getattr(e, "orig", e) or "")
        # Columna faltante (plan, etc.) o varchar(512) en avatar_url sin migración 010
        if (
            "does not exist" in orig
            or "UndefinedColumn" in orig
            or "value too long" in orig.lower()
            or "too long" in orig.lower()
            or "string data right truncation" in orig.lower()
        ):
            return RedirectResponse(url=_frontend_url("/", "error=schema", request), status_code=302)
        return RedirectResponse(url=_frontend_url("/", "error=callback", request), status_code=302)
    except Exception as e:
        db.rollback()
        logger.exception("Callback failed (db or session): %s", e)
        return RedirectResponse(url=_frontend_url("/", "error=callback", request), status_code=302)


@router.get("/logout")
async def logout_get(request: Request):
    """Compat: redirección (p. ej. enlaces viejos). Preferí POST /logout desde el frontend."""
    request.session.clear()
    frontend_url = get_app_url()
    return RedirectResponse(url=f"{frontend_url}/", status_code=302)


@router.post("/logout")
async def logout_post(request: Request):
    """
    Cierre de sesión vía API: el navegador recibe Set-Cookie en la misma respuesta (fiable con proxy Vite).
    """
    request.session.clear()
    return {"ok": True}


def _hard_delete_user(
    db: Session,
    request: Request,
    user_id: str,
    *,
    actor_user_id: str,
    audit_action: str,
    audit_category: str = "auth",
) -> dict:
    """Elimina un usuario y datos en cascada (marcas → escaneos, facturas, etc.)."""
    target = get_user_by_id(db, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    email_snapshot = (target.email or "")[:255]
    was_platform_admin = is_platform_admin(target)
    imp = request.session.get("impersonate_user_id")
    if imp == user_id:
        request.session.pop("impersonate_user_id", None)
    db.expunge(target)
    try:
        brand_ids = [r[0] for r in db.query(Brand.id).filter(Brand.user_id == user_id).all()]
        if brand_ids:
            db.query(User).filter(User.active_brand_id.in_(brand_ids)).update(
                {User.active_brand_id: None},
                synchronize_session=False,
            )
        db.query(User).filter(User.id == user_id).update(
            {User.active_brand_id: None},
            synchronize_session=False,
        )
        db.flush()
        db.query(Brand).filter(Brand.user_id == user_id).delete(synchronize_session=False)
        db.flush()
        deleted = db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
        if deleted != 1:
            db.rollback()
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        db.commit()
    except IntegrityError as e:
        db.rollback()
        orig = getattr(e, "orig", None)
        pgmsg = getattr(orig, "pgerror", None) or str(orig)
        logger.exception("_hard_delete_user: integridad DB user_id=%s: %s", user_id, pgmsg)
        raise HTTPException(
            status_code=409,
            detail="No se pudo eliminar la cuenta por restricciones en la base de datos. Contactá soporte.",
        ) from e
    record_audit_event(
        category=audit_category,
        action=audit_action,
        actor_user_id=actor_user_id,
        subject_user_id=None,
        resource_type="user",
        resource_id=user_id,
        detail={"email": email_snapshot, "was_platform_admin": was_platform_admin},
    )
    request.session.clear()
    return {"ok": True, "deleted_id": user_id}


@router.delete("/me")
def delete_my_account(
    request: Request,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Eliminación de cuenta iniciada por el usuario (Guideline 5.1.1(v))."""
    if request.session.get("impersonate_user_id"):
        raise HTTPException(
            status_code=400,
            detail="Salí de la vista como otro usuario antes de eliminar tu cuenta.",
        )
    return _hard_delete_user(
        db,
        request,
        real.id,
        actor_user_id=real.id,
        audit_action="user.account.deleted",
    )


@router.post("/register")
async def register_disabled():
    """El registro con contraseña en esta ruta está deshabilitado: usá el enlace por correo."""
    raise HTTPException(
        status_code=400,
        detail="Registro solo por correo: solicitá el enlace en la pantalla de inicio (Crear cuenta con correo).",
    )


@router.post("/request-email-signup")
def request_email_signup(body: EmailSignupBody, db: Session = Depends(get_db)):
    """
    Envía un email (Resend) con enlace para definir contraseña y completar el registro.
    """
    email = body.email.lower().strip()
    if get_user_by_email(db, email):
        raise HTTPException(status_code=400, detail="Ya existe una cuenta con ese email")
    utm_source = (body.utm_source or "").strip()[:120] or None
    token = make_signup_token(
        email,
        None,
        utm_source=utm_source,
        utm_medium=(body.utm_medium or "").strip()[:120] or None,
        utm_campaign=(body.utm_campaign or "").strip()[:120] or None,
        utm_content=(body.utm_content or "").strip()[:120] or None,
        referrer=(body.referrer or "").strip()[:500] or None,
        referral_code=(body.referral_code or "").strip()[:32] or None,
    )
    app_url = get_app_url()
    link = f"{app_url}/set-password?token={token}"
    if not os.getenv("RESEND_API_KEY"):
        raise HTTPException(
            status_code=503,
            detail="Email no configurado en el servidor (RESEND_API_KEY). Configurá la API key o usá Entrar con Gmail.",
        )
    sent = send_signup_link_email(email, link, None)
    if not sent:
        raise HTTPException(status_code=502, detail="No se pudo enviar el email. Reintentá más tarde.")
    return {"ok": True, "message": "Te enviamos un enlace para crear tu cuenta."}


@router.get("/validate-signup-token")
def validate_signup_token(token: str = Query(..., description="Token del enlace")):
    try:
        data = load_signup_token(token)
        return {"email": data.get("email"), "name": data.get("name") or "", "valid": True}
    except SignatureExpired:
        raise HTTPException(status_code=400, detail="El enlace expiró. Solicitá uno nuevo.")
    except BadSignature:
        raise HTTPException(status_code=400, detail="Enlace inválido.")


@router.post("/complete-signup")
def complete_signup(body: CompleteSignupBody, request: Request, db: Session = Depends(get_db)):
    """Define contraseña y crea la cuenta a partir del token del email."""
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")
    if len(body.password) > _MAX_PASSWORD_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"La contraseña no puede superar {_MAX_PASSWORD_CHARS} caracteres.",
        )
    try:
        data = load_signup_token(body.token)
    except SignatureExpired:
        raise HTTPException(status_code=400, detail="El enlace expiró.")
    except BadSignature:
        raise HTTPException(status_code=400, detail="Enlace inválido.")
    email = (data.get("email") or "").lower().strip()
    name = (data.get("name") or "").strip() or None
    utm_source = (data.get("utm_source") or "").strip()[:120] or None
    signup_attribution = {
        "source": utm_source,
        "medium": (data.get("utm_medium") or "").strip()[:120] or None,
        "campaign": (data.get("utm_campaign") or "").strip()[:120] or None,
        "content": (data.get("utm_content") or "").strip()[:120] or None,
        "referrer": (data.get("referrer") or "").strip()[:500] or None,
    }
    if not email:
        raise HTTPException(status_code=400, detail="Token inválido")
    if get_user_by_email(db, email):
        raise HTTPException(status_code=400, detail="Ya existe una cuenta con ese email")
    try:
        user = register_user(
            db,
            email,
            body.password,
            name,
            signup_utm_source=utm_source,
            signup_attribution=signup_attribution,
            referral_code=(data.get("referral_code") or "").strip()[:32] or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    request.session["user_id"] = user.id
    request.session["user_email"] = user.email
    record_audit_event(
        category="auth",
        action="auth.signup.password_set",
        actor_user_id=user.id,
        subject_user_id=user.id,
    )
    meta_event_id = (body.event_id or "").strip() or None
    try:
        from app.integrations.meta_capi import (
            client_ip_from_request,
            fbp_fbc_from_request,
            new_event_id,
            schedule_complete_registration,
        )

        if not meta_event_id:
            meta_event_id = new_event_id()
        cookie_fbp, cookie_fbc = fbp_fbc_from_request(request)
        schedule_complete_registration(
            email=user.email,
            user_id=user.id,
            event_id=meta_event_id,
            event_source_url=str(request.headers.get("referer") or get_app_url() or "")[:2048] or None,
            client_ip=client_ip_from_request(request),
            client_user_agent=(request.headers.get("user-agent") or "")[:1024] or None,
            fbp=(body.fbp or "").strip() or cookie_fbp,
            fbc=(body.fbc or "").strip() or cookie_fbc,
            method="email",
        )
    except Exception:
        logger.exception("Meta CAPI schedule (email signup) falló")
    openai_event_id = _schedule_openai_registration(
        request,
        user,
        source_url=str(request.headers.get("referer") or get_app_url() or "")[:2048] or None,
        oppref=body.oai_oppref,
        obref=body.oai_obref,
    )
    at = create_access_token(user.id)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "access_token": at,
        "token_type": "bearer",
        "expires_in": 14 * 24 * 60 * 60,
        "meta_event_id": meta_event_id,
        "openai_event_id": openai_event_id,
    }


@router.post("/login-email")
async def login_email(body: LoginEmailBody, request: Request, db: Session = Depends(get_db)):
    """Inicio de sesión con email y contraseña. Establece la sesión y devuelve el usuario."""
    if len(body.password) > _MAX_PASSWORD_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"La contraseña no puede superar {_MAX_PASSWORD_CHARS} caracteres.",
        )
    user = get_user_by_email(db, body.email)
    if not user or not user.password_hash:
        raise HTTPException(status_code=401, detail="Email o contraseña incorrectos")
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email o contraseña incorrectos")
    request.session["user_id"] = user.id
    request.session["user_email"] = user.email
    record_audit_event(
        category="auth",
        action="auth.login.password",
        actor_user_id=user.id,
        subject_user_id=user.id,
    )
    at = create_access_token(user.id)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "avatar_url": user.avatar_url,
        "access_token": at,
        "token_type": "bearer",
        "expires_in": 14 * 24 * 60 * 60,
    }


def _user_is_referrer(db: Session, user_id: str) -> bool:
    try:
        from app.referrals.service import partner_for_user

        return partner_for_user(db, user_id) is not None
    except Exception:
        logger.warning("is_referrer", exc_info=True)
        return False


def _referral_discount_for_me(db: Session, user: User):
    try:
        from app.referrals.service import discount_for_me

        return discount_for_me(db, user)
    except Exception:
        logger.warning("referral_discount", exc_info=True)
        return None


@router.get("/me")
async def me(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    real = get_real_actor_user(request, db)
    imp_id = request.session.get("impersonate_user_id")
    plan = effective_plan(user)
    te = trial_end_utc(user)
    trial_extra_scan_blocked = False
    native_free = is_native_free_client(request)
    if not native_free and not is_platform_admin(real):
        if stored_plan(user) == PLAN_PRUEBA and effective_plan(user) == PLAN_PRUEBA:
            trial_extra_scan_blocked = user_has_any_completed_scan_owned(db, user.id)
    subscription_blocked = False if native_free else user_requires_subscription_paywall(user, real)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "avatar_url": user.avatar_url,
        "plan": plan,
        "plan_stored": stored_plan(user),
        "plan_name": plan_display_name(plan),
        "max_brands": max_brands_for_context(request, user),
        "max_prompt_slots": max_prompt_slots_for_context(request, user),
        "monthly_price_usd": monthly_price_usd(plan),
        "impersonating": bool(imp_id),
        "real_user_email": real.email if imp_id else None,
        # UI (sidebar, guards): admin del usuario efectivo; APIs admin siguen usando get_real_actor_user.
        "is_platform_admin": is_platform_admin(user),
        "actor_is_platform_admin": is_platform_admin(real),
        "has_any_completed_scan": user_has_any_completed_scan(db, user.id),
        "has_visible_scan": user_has_visible_scan(db, user.id),
        "has_shared_brand_access": user_has_shared_brand_access(db, user.id),
        "trial_extra_scan_blocked": trial_extra_scan_blocked,
        "trial_ends_at": te.isoformat() if te else None,
        "trial_expired": False if native_free else is_trial_period_expired(user),
        "has_payment_method": has_payment_method_linked(user),
        "subscription_blocked": subscription_blocked,
        "native_app_free": native_free,
        "native_client": native_client_id(request),
        "ios_companion": is_ios_companion(request),
        "apple_iap": ios_supports_iap(request),
        "phone": (user.phone or "").strip() or None,
        "post_registration_onboarding_done": user_post_registration_onboarding_done(db, user),
        "white_label_name": (getattr(user, "white_label_name", None) or "").strip() or None,
        "white_label_has_logo": bool(getattr(user, "white_label_logo", None)),
        "is_referrer": _user_is_referrer(db, user.id),
        "referral_discount": _referral_discount_for_me(db, user),
    }


def _require_white_label_plan(user: User) -> None:
    if not can_export_white_label_analysis_pdf(user):
        raise HTTPException(
            status_code=403,
            detail="El nombre y el logo del informe están disponibles en los planes Agencia y Admin.",
        )


@router.get("/white-label/logo")
def get_white_label_logo(user: User = Depends(get_current_user)):
    blob = getattr(user, "white_label_logo", None)
    if not blob:
        raise HTTPException(status_code=404, detail="No hay logo cargado.")
    media = (getattr(user, "white_label_logo_type", None) or "image/png").strip() or "image/png"
    return Response(content=bytes(blob), media_type=media)


@router.put("/white-label")
async def update_white_label(
    name: str = Form(""),
    remove_logo: str = Form(""),
    logo: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Nombre y logo de la agencia para el membrete del PDF."""
    _require_white_label_plan(user)
    from app.auth.white_label import normalize_white_label_logo

    cleaned = " ".join((name or "").split()).strip()[:120]
    user.white_label_name = cleaned or None
    if str(remove_logo).strip().lower() in ("1", "true", "yes", "on"):
        user.white_label_logo = None
        user.white_label_logo_type = None
    if logo is not None and (logo.filename or ""):
        raw = await logo.read()
        try:
            user.white_label_logo = normalize_white_label_logo(raw)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        user.white_label_logo_type = "image/png"
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        "white_label_name": (user.white_label_name or "").strip() or None,
        "white_label_has_logo": bool(user.white_label_logo),
    }


@router.post("/me/post-registration-onboarding-seen")
async def post_registration_onboarding_seen(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    mark_post_registration_onboarding_seen(db, user)
    return {"ok": True, "post_registration_onboarding_done": True}


_CLIENT_ERROR_EMAIL_COOLDOWN: dict[str, float] = {}
_CLIENT_ERROR_COOLDOWN_SEC = 120.0


def _client_error_email_allowed(fingerprint: str) -> bool:
    """Evita spam de correos por el mismo error repetido en pocos segundos."""
    now = time.time()
    cutoff = now - _CLIENT_ERROR_COOLDOWN_SEC * 3
    dead = [k for k, t in _CLIENT_ERROR_EMAIL_COOLDOWN.items() if t < cutoff]
    for k in dead:
        del _CLIENT_ERROR_EMAIL_COOLDOWN[k]
    prev = _CLIENT_ERROR_EMAIL_COOLDOWN.get(fingerprint, 0.0)
    if now - prev < _CLIENT_ERROR_COOLDOWN_SEC:
        return False
    _CLIENT_ERROR_EMAIL_COOLDOWN[fingerprint] = now
    return True


class ClientErrorReportBody(BaseModel):
    """Reporte desde el navegador (usuario autenticado). Campos acotados para auditoría."""

    kind: str = Field(default="client_error", max_length=48)
    message: str = Field(default="", max_length=2000)
    stack: Optional[str] = Field(default=None, max_length=8000)
    url: Optional[str] = Field(default=None, max_length=2000)
    route: Optional[str] = Field(default=None, max_length=500)
    user_agent: Optional[str] = Field(default=None, max_length=500)
    api_path: Optional[str] = Field(default=None, max_length=500)
    api_status: Optional[int] = Field(default=None)
    component_stack: Optional[str] = Field(default=None, max_length=4000)


@router.post("/client-error-report")
def report_client_error(
    body: ClientErrorReportBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Registra un fallo experimentado por el usuario en el cliente y avisa al operador por correo.
    Requiere sesión válida (cookie o Bearer). No envía correo si el usuario (o el actor real
    al impersonar) es admin de plataforma.
    """
    real = get_real_actor_user(request, db)
    kind = (body.kind or "client_error").strip()[:48] or "client_error"
    msg = (body.message or "").strip()[:2000]
    plan_label = plan_display_name(stored_plan(user))

    detail = {
        "kind": kind,
        "message": msg,
        "stack": (body.stack or "")[:8000] if body.stack else None,
        "url": body.url,
        "route": body.route,
        "user_agent": body.user_agent,
        "api_path": body.api_path,
        "api_status": body.api_status,
        "component_stack": (body.component_stack or "")[:4000] if body.component_stack else None,
        "impersonating": bool(request.session.get("impersonate_user_id")),
    }

    record_audit_event(
        category="user_bug",
        action=f"client.{kind}"[:96],
        actor_user_id=user.id,
        subject_user_id=user.id,
        resource_type="client_error",
        resource_id=None,
        detail=detail,
    )

    fp_src = f"{user.id}|{kind}|{msg[:400]}"
    fingerprint = hashlib.sha256(fp_src.encode("utf-8", errors="replace")).hexdigest()
    send_mail = _client_error_email_allowed(fingerprint)

    page_url_l = (body.url or "").strip().lower()
    if send_mail and ("localhost" in page_url_l or "127.0.0.1" in page_url_l):
        send_mail = False
    if send_mail and (is_platform_admin(user) or is_platform_admin(real)):
        send_mail = False

    real_actor_email = None
    if request.session.get("impersonate_user_id"):
        real_actor_email = (real.email or "").strip() or None

    if send_mail:
        try:
            notify_operator_user_bug_report(
                user_email=user.email or "",
                user_id=user.id,
                user_name=user.name,
                plan_label=plan_label,
                kind=kind,
                message=msg or "(sin mensaje)",
                stack=body.stack,
                page_url=body.url,
                route=body.route,
                user_agent=body.user_agent,
                api_path=body.api_path,
                api_status=body.api_status,
                component_stack=body.component_stack,
                real_actor_email=real_actor_email,
            )
        except Exception:
            logger.warning("notify_operator_user_bug_report falló", exc_info=True)

    return {"ok": True, "recorded": True, "email_sent": send_mail}


@router.get("/admin/kpis")
def admin_platform_kpis(
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """
    KPIs globales para el panel admin (usuarios y planes).
    - active_brands_weekly_cron: marcas que el cron semanal encolaría (3 noches, shards=3 por defecto).
    - plan_inicial / plan_profesional / plan_agencia / plan_equipo / plan_cortesia: según columna `users.plan` en BD (normalizada); valores desconocidos cuentan como inicial.
    """
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")

    total_users = int(db.query(func.count(User.id)).scalar() or 0)

    cron_shards = weekly_cron_shard_count()
    active_brands_weekly_cron = count_weekly_cron_active_brands(db, shards=cron_shards)

    plan_norm = func.lower(func.trim(func.coalesce(User.plan, "")))
    plan_prueba = int(db.query(func.count(User.id)).filter(plan_norm == PLAN_PRUEBA).scalar() or 0)
    plan_equipo = int(db.query(func.count(User.id)).filter(plan_norm == PLAN_EQUIPO).scalar() or 0)
    plan_inicial = int(
        db.query(func.count(User.id))
        .filter(
            or_(
                plan_norm == PLAN_INICIAL,
                plan_norm == "",
                ~plan_norm.in_((PLAN_PROFESIONAL, PLAN_AGENCIA, "admin", PLAN_PRUEBA, PLAN_EQUIPO, PLAN_CORTESIA)),
            )
        )
        .scalar()
        or 0
    )
    plan_profesional = int(db.query(func.count(User.id)).filter(plan_norm == PLAN_PROFESIONAL).scalar() or 0)
    plan_agencia = int(db.query(func.count(User.id)).filter(plan_norm == PLAN_AGENCIA).scalar() or 0)
    plan_cortesia = int(db.query(func.count(User.id)).filter(plan_norm == PLAN_CORTESIA).scalar() or 0)

    total_brands = int(db.query(func.count(Brand.id)).scalar() or 0)

    return {
        "total_users": total_users,
        "active_brands_weekly_cron": active_brands_weekly_cron,
        "weekly_cron_shards": cron_shards,
        "plan_prueba": plan_prueba,
        "plan_equipo": plan_equipo,
        "plan_inicial": plan_inicial,
        "plan_profesional": plan_profesional,
        "plan_agencia": plan_agencia,
        "plan_cortesia": plan_cortesia,
        "total_brands": total_brands,
        "active_brands_weekly_cron_note": (
            f"Marcas con dueño elegible para auto-análisis (Inicial, Profesional, Agencia, Admin o Prueba vigente; no Cortesía), "
            f"con prompts y variaciones configurados. Se reparten en {cron_shards} corrida(s) del cron "
            f"(viernes, sábado y domingo de noche, a la 01:00, hora Uruguay)."
        ),
    }


def _resolve_brand_for_content_plan(db: Session, user: User, brand_id: str) -> Brand:
    """Marca activa o explícita: dueño o miembro (co_owner / viewer)."""
    bid = (brand_id or "").strip()
    if bid:
        selected = ensure_brand_accessible(db, user.id, bid)
        if not selected:
            raise HTTPException(status_code=404, detail="Marca no encontrada o sin acceso")
        return selected
    selected = get_active_brand(db, user)
    if not selected:
        raise HTTPException(status_code=404, detail="El usuario no tiene marcas")
    return selected


def _content_recommendations_plan_demo_result(
    *,
    db: Session,
    user: User,
    real_actor: User,
    brand_id: str,
    with_images: bool,
    only_cached: bool = False,
    regenerate: bool = False,
) -> Dict[str, Any]:
    """Plan de contenido persistido en `brand.content_recommendations_cache` (JSONB); mismo dato en cualquier dispositivo."""
    selected_brand = _resolve_brand_for_content_plan(db, user, brand_id)

    domain = domain_from_brand_url(selected_brand.url or "")
    if not domain:
        raise HTTPException(status_code=400, detail="URL de marca inválida")

    latest_scan_id = (
        db.query(Scan.id)
        .filter(Scan.brand_id == selected_brand.id, Scan.finished_at.isnot(None))
        .order_by(Scan.started_at.desc())
        .limit(1)
        .scalar()
    )
    cache_blob = _brand_content_plan_cache_blob(selected_brand)
    admin_unlock = is_platform_admin(real_actor)
    force_regen = bool(regenerate and admin_unlock and not only_cached)

    cache_scan_matches_latest = (
        isinstance(cache_blob, dict)
        and str(cache_blob.get("scan_id") or "") == str(latest_scan_id or "")
    )

    if (
        not force_regen
        and isinstance(cache_blob, dict)
        and isinstance(cache_blob.get("plan"), dict)
        and cache_scan_matches_latest
    ):
        from app.dashboard.content_plan_reddit_serp import plan_without_closed_reddit_threads

        cached_plan = deepcopy(cache_blob["plan"])
        lock_ms = None
        _lr = cache_blob.get("lock_until_ms")
        if isinstance(_lr, (int, float)):
            lock_ms = int(_lr)
        schema_ok, schema_errors = validate_content_plan(cached_plan)
        images_meta: Dict[str, Any] = {"attempted": False, "with_images": bool(with_images), "cached": True}
        # Lectura only_cached: no llamar a Images API (lento); el plan en BD no guarda b64 de imágenes.
        if (
            with_images
            and not only_cached
            and isinstance(cached_plan.get("ideas"), list)
            and cached_plan["ideas"]
        ):
            images_meta = attach_visual_assets_to_plan(
                cached_plan["ideas"],
                brand_display=(selected_brand.official_name or "").strip() or domain,
                domain=domain,
            )
            images_meta["with_images"] = True
            images_meta["cached"] = True
            schema_ok, schema_errors = validate_content_plan(cached_plan)
        elif with_images and only_cached:
            images_meta["skipped_reason"] = "images_not_regenerated_on_cached_read"
        blob_scan = cache_blob.get("scan_id")
        return {
            "schema_valid": schema_ok,
            "schema_errors": schema_errors,
            "plan": plan_without_closed_reddit_threads(cached_plan),
            "meta": {
                "brand_id": selected_brand.id,
                "prompts_used": int(cache_blob.get("prompts_used") or 0),
                "ahrefs_error": cache_blob.get("ahrefs_error"),
                "sitemap_origin": cache_blob.get("sitemap_origin") or "",
                "python_executable": sys.executable,
                "jsonschema_installed": jsonschema_installed(),
                "copy_source": cache_blob.get("copy_source") or "openai",
                "images": images_meta,
                "cached": True,
                "cache_scan_id": blob_scan,
                "latest_completed_scan_id": latest_scan_id,
                "cache_outdated_vs_latest_scan": str(blob_scan or "") != str(latest_scan_id or ""),
                "content_plan_locked_until": (None if admin_unlock else lock_ms),
            },
        }

    if only_cached:
        lock_only = None
        if isinstance(cache_blob, dict):
            _lo = cache_blob.get("lock_until_ms")
            if isinstance(_lo, (int, float)):
                lock_only = int(_lo)
        return {
            "schema_valid": None,
            "schema_errors": [],
            "plan": None,
            "meta": {
                "brand_id": selected_brand.id,
                "cached": False,
                "cache_scan_id": latest_scan_id,
                "content_plan_locked_until": (None if admin_unlock else lock_only),
            },
        }

    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    regen_lock = None
    if isinstance(cache_blob, dict) and str(cache_blob.get("scan_id") or "") == str(latest_scan_id or ""):
        _rl = cache_blob.get("lock_until_ms")
        if isinstance(_rl, (int, float)):
            regen_lock = int(_rl)
    if not admin_unlock and regen_lock is not None and regen_lock > now_ms:
        raise HTTPException(
            status_code=429,
            detail="Ya se generó el plan para este análisis. Podés volver a ejecutarlo después del próximo lunes (medianoche UTC).",
        )

    built = build_and_persist_content_recommendations_for_brand(
        db,
        selected_brand,
        scan_id=str(latest_scan_id or ""),
        with_images=with_images,
        respect_weekly_lock=True,
        force_regenerate=force_regen,
    )
    if built.get("reason") == "weekly_lock":
        raise HTTPException(
            status_code=429,
            detail="Ya se generó el plan para este análisis. Podés volver a ejecutarlo después del próximo lunes (medianoche UTC).",
        )
    if not built.get("ok"):
        raise HTTPException(status_code=500, detail="No se pudo generar el plan de contenido")

    from app.dashboard.content_plan_reddit_serp import plan_without_closed_reddit_threads

    plan = plan_without_closed_reddit_threads(built.get("plan"))
    schema_ok = bool(built.get("schema_valid"))
    schema_errors = built.get("schema_errors") or []
    images_meta = built.get("images") or {"attempted": False, "with_images": bool(with_images)}
    new_lock_ms = built.get("lock_until_ms")

    return {
        "schema_valid": schema_ok,
        "schema_errors": schema_errors,
        "plan": plan,
        "meta": {
            "brand_id": selected_brand.id,
            "prompts_used": int(built.get("prompts_used") or 0),
            "ahrefs_error": built.get("ahrefs_error"),
            "sitemap_origin": built.get("sitemap_origin") or "",
            "python_executable": sys.executable,
            "jsonschema_installed": jsonschema_installed(),
            "copy_source": built.get("copy_source") or "openai",
            "images": images_meta,
            "cached": bool(built.get("cached")),
            "cache_scan_id": latest_scan_id,
            "content_plan_locked_until": (None if admin_unlock else new_lock_ms),
        },
    }


class AdminBulkPromptSourcesBody(BaseModel):
    country_iso: str = Field(..., min_length=2, max_length=2)
    prompts: List[str] = Field(..., min_length=1)


@router.post("/admin/testing/bulk-prompt-sources")
def admin_bulk_prompt_sources_start(
    body: AdminBulkPromptSourcesBody,
    real: User = Depends(get_real_actor_user),
):
    """
    Solo admin: encola análisis Cloro async (4 LLMs) sobre prompts pegados en bulk.
    Sin análisis web adicional; agrega top fuentes por relevancia y frecuencia.
    """
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return start_bulk_prompt_sources_job(body.country_iso, body.prompts)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/admin/testing/bulk-prompt-sources")
def admin_bulk_prompt_sources_list(
    limit: int = Query(40, ge=1, le=100),
    real: User = Depends(get_real_actor_user),
):
    """Lista análisis bulk guardados (disco) para reabrir resultados."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return {"jobs": list_persisted_bulk_jobs(limit=limit)}


@router.get("/admin/testing/bulk-prompt-sources/{job_id}")
def admin_bulk_prompt_sources_status(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    job = get_bulk_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    return job


class AdminRepeatPromptBody(BaseModel):
    country_iso: str = Field(..., min_length=2, max_length=2)
    prompt: str = Field(..., min_length=1)
    provider: str = Field(..., min_length=1)
    run_count: int = Field(..., ge=1, le=100)


@router.post("/admin/testing/repeat-prompt")
def admin_repeat_prompt_start(
    body: AdminRepeatPromptBody,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: ejecuta el mismo prompt N veces contra un LLM y país."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return start_repeat_prompt_job(body.country_iso, body.prompt, body.provider, body.run_count)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/admin/testing/repeat-prompt")
def admin_repeat_prompt_list(
    limit: int = Query(40, ge=1, le=100),
    real: User = Depends(get_real_actor_user),
):
    """Lista corridas repeat-prompt guardadas para reabrir resultados."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return {"jobs": list_repeat_prompt_jobs(limit=limit)}


@router.get("/admin/testing/repeat-prompt/{job_id}")
def admin_repeat_prompt_status(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    job = get_repeat_prompt_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    return job


class AdminAdLibraryCaptureBody(BaseModel):
    country_iso: str = Field(..., min_length=2, max_length=2)
    repetitions: int = Field(1, ge=1, le=10)
    set_mode: str = Field("all", min_length=1)
    categories: Optional[List[str]] = None
    block: Optional[str] = None
    prompt_ids: Optional[List[str]] = None
    sample_size: Optional[int] = Field(None, ge=1, le=500)
    prompts_per_conversation: Optional[int] = Field(None, ge=1, le=3)
    engine: str = Field("cloro", min_length=1, max_length=24)


class AdminAdLibraryBrowserIngestBody(BaseModel):
    country_iso: str = Field(..., min_length=2, max_length=2)
    prompt_text: str = Field(..., min_length=1, max_length=10000)
    prompt_id: Optional[str] = Field(None, max_length=64)
    ads: List[Dict[str, Any]] = Field(default_factory=list)
    source_id: Optional[str] = Field(None, max_length=80)


@router.get("/admin/testing/ad-library/prompts")
def admin_ad_library_prompts(
    country_iso: Optional[str] = Query(None, min_length=2, max_length=2),
    active_only: bool = Query(False),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return {
            "prompts": ad_library_admin.list_seed_prompts(
                country_iso=country_iso,
                active_only=active_only,
            )
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/admin/testing/ad-library/captures/preview")
def admin_ad_library_capture_preview(
    body: AdminAdLibraryCaptureBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return ad_library_admin.preview_capture_request(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/admin/testing/ad-library/captures")
def admin_ad_library_capture_start(
    body: AdminAdLibraryCaptureBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return ad_library_admin.start_capture_job(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/admin/testing/ad-library/captures")
def admin_ad_library_capture_list(
    limit: int = Query(40, ge=1, le=100),
    engine: Optional[str] = Query(None, min_length=1, max_length=24),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return {"jobs": ad_library_admin.list_capture_jobs(limit=limit, engine=engine)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/admin/testing/ad-library/captures/{job_id}")
def admin_ad_library_capture_status(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    job = ad_library_admin.get_capture_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    return job


@router.delete("/admin/testing/ad-library/captures/{job_id}")
def admin_ad_library_capture_delete(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return ad_library_admin.delete_capture_job(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/admin/testing/ad-library/captures/ingest")
def admin_ad_library_capture_ingest(
    body: AdminAdLibraryBrowserIngestBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return ad_library_admin.ingest_browser_capture(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _ad_library_filters(
    search: str = Query("", max_length=500),
    advertiser_id: str = Query("", max_length=36),
    category: str = Query("", max_length=128),
    block: str = Query("", max_length=16),
    country: str = Query("", max_length=2),
    rendered: Optional[bool] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
) -> Dict[str, Any]:
    return {
        "search": search,
        "advertiser_id": advertiser_id,
        "category": category,
        "block": block,
        "country": country,
        "rendered": rendered,
        "date_from": date_from,
        "date_to": date_to,
    }


@router.get("/admin/testing/ad-library/ads")
def admin_ad_library_ads(
    limit: int = Query(48, ge=1, le=200),
    offset: int = Query(0, ge=0),
    filters: Dict[str, Any] = Depends(_ad_library_filters),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return ad_library_catalog.list_ads(db, limit=limit, offset=offset, **filters)


@router.get("/admin/testing/ad-library/facets")
def admin_ad_library_facets(
    country: str = Query(default="", max_length=2),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return ad_library_catalog.library_facets(db, country=country)


@router.get("/admin/testing/ad-library/coverage")
def admin_ad_library_coverage(
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return {"countries": ad_library_catalog.country_coverage(db)}


@router.get("/admin/testing/ad-library/duplicates")
def admin_ad_library_duplicates(
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return {"groups": ad_library_catalog.duplicate_candidates(db)}


@router.get("/admin/testing/ad-library/exports/ads.csv")
def admin_ad_library_export_ads(
    filters: Dict[str, Any] = Depends(_ad_library_filters),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return Response(
        content=ad_library_catalog.export_ads_csv(db, **filters),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="chatgpt-ads.csv"'},
    )


@router.get("/admin/testing/ad-library/exports/impressions.csv")
def admin_ad_library_export_impressions(
    filters: Dict[str, Any] = Depends(_ad_library_filters),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return Response(
        content=ad_library_catalog.export_impressions_csv(db, **filters),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="chatgpt-ad-impressions.csv"'},
    )


@router.get("/admin/testing/ad-library/asset/{asset_id}")
def admin_ad_library_asset(
    asset_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    asset = ad_library_catalog.get_asset(db, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset no encontrado")
    return Response(
        content=asset.bytes,
        media_type=asset.mime,
        headers={
            "Cache-Control": "private, max-age=86400, immutable",
            "ETag": f'"{asset.sha256}"',
        },
    )


@router.get("/admin/testing/ad-library/advertisers/{advertiser_id}")
def admin_ad_library_advertiser(
    advertiser_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    advertiser = ad_library_catalog.get_advertiser_detail(db, advertiser_id)
    if advertiser is None:
        raise HTTPException(status_code=404, detail="Anunciante no encontrado")
    return advertiser


@router.get("/admin/testing/ad-library/ads/{ad_id}")
def admin_ad_library_ad(
    ad_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    ad = ad_library_catalog.get_ad_detail(db, ad_id)
    if ad is None:
        raise HTTPException(status_code=404, detail="Anuncio no encontrado")
    return ad


class AdminEsEnExperimentBody(BaseModel):
    prompts_es: str = Field(..., min_length=1)
    prompts_en: str = Field(..., min_length=1)
    providers: Optional[List[str]] = None
    repetitions: int = Field(3, ge=1, le=20)
    experiment_label: str = Field(..., min_length=1, max_length=120)


@router.post("/admin/testing/es-en-experiment/preview")
def admin_es_en_experiment_preview(
    body: AdminEsEnExperimentBody,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: valida pares ES/EN y devuelve estimación de llamadas/costo/tiempo."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return preview_es_en_experiment(
            body.prompts_es,
            body.prompts_en,
            body.providers,
            body.repetitions,
            body.experiment_label,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/admin/testing/es-en-experiment")
def admin_es_en_experiment_start(
    body: AdminEsEnExperimentBody,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: encola experimento ES vs EN (Cloro, sesiones limpias)."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return start_es_en_experiment_job(
            body.prompts_es,
            body.prompts_en,
            body.providers,
            body.repetitions,
            body.experiment_label,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/admin/testing/es-en-experiment")
def admin_es_en_experiment_list(
    limit: int = Query(40, ge=1, le=100),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return {"jobs": list_es_en_experiment_jobs(limit=limit)}


@router.get("/admin/testing/es-en-experiment/{job_id}")
def admin_es_en_experiment_status(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    job = get_es_en_experiment_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    return job


@router.post("/admin/testing/es-en-experiment/{job_id}/resume")
def admin_es_en_experiment_resume(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return resume_es_en_experiment_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/admin/testing/es-en-experiment/{job_id}/export")
def admin_es_en_experiment_export(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: ZIP con runs.csv + citations.csv."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    job = get_es_en_experiment_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    if not job_is_exportable(job):
        raise HTTPException(
            status_code=400,
            detail="El CSV solo se puede descargar cuando el experimento terminó por completo.",
        )
    label = (job.get("experiment_label") or "es-en").strip().replace(" ", "-")[:40]
    short = str(job.get("job_id") or "export")[:8]
    filename = f"es-en-experiment-{label}-{short}.zip"
    return Response(
        content=build_export_zip(job),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class AdminGoogleChatgptOverlapBody(BaseModel):
    csv_text: str = Field(..., min_length=1)
    experiment_label: str = Field(..., min_length=1, max_length=120)
    wave: int = Field(1, ge=1, le=3)
    pilot_only: bool = False
    brand_dictionary: Optional[Dict[str, Any]] = None
    brand_dictionary_version: str = Field("v0", max_length=64)


@router.post("/admin/testing/google-chatgpt-overlap/preview")
def admin_gco_preview(
    body: AdminGoogleChatgptOverlapBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.preview_overlap_experiment(
            body.csv_text,
            experiment_label=body.experiment_label,
            wave=body.wave,
            pilot_only=body.pilot_only,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/admin/testing/google-chatgpt-overlap")
def admin_gco_start(
    body: AdminGoogleChatgptOverlapBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.start_overlap_job(
            body.csv_text,
            experiment_label=body.experiment_label,
            wave=body.wave,
            pilot_only=body.pilot_only,
            brand_dictionary=body.brand_dictionary,
            brand_dictionary_version=body.brand_dictionary_version,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/admin/testing/google-chatgpt-overlap")
def admin_gco_list(
    limit: int = Query(40, ge=1, le=100),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return {"jobs": gco.list_overlap_jobs(limit=limit)}


@router.get("/admin/testing/google-chatgpt-overlap/{job_id}")
def admin_gco_status(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    job = gco.get_overlap_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    return job


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/resume")
def admin_gco_resume(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.resume_overlap_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class AdminGcoDiscardBody(BaseModel):
    reason: str = Field(..., min_length=3, max_length=2000)


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/discard")
def admin_gco_discard(
    job_id: str,
    body: AdminGcoDiscardBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.discard_overlap_job(job_id, body.reason)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/admin/testing/google-chatgpt-overlap/{job_id}/export")
def admin_gco_export(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    job = gco.get_overlap_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    if (job.get("status") or "") == "discarded":
        raise HTTPException(
            status_code=400,
            detail=f"Job descartado: {job.get('discard_reason') or 'sin motivo'}. "
            "Exportá el job completo de la oleada.",
        )
    if not gco.job_is_exportable(job):
        raise HTTPException(
            status_code=400,
            detail="El ZIP se puede descargar cuando la oleada terminó (completed o incomplete).",
        )
    label = (job.get("experiment_label") or "gco").strip().replace(" ", "-")[:40]
    wave = job.get("wave") or 0
    short = str(job.get("job_id") or "export")[:8]
    filename = f"google-chatgpt-overlap-{label}-w{wave}-{short}.zip"
    return Response(
        content=gco.build_export_zip(job),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class AdminGcoBrandDictBody(BaseModel):
    brand_dictionary: Dict[str, Any] = Field(default_factory=dict)
    brand_dictionary_version: str = Field("v0", max_length=64)


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/brand-dictionary")
def admin_gco_brand_dictionary(
    job_id: str,
    body: AdminGcoBrandDictBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.update_brand_dictionary(
            job_id, body.brand_dictionary, body.brand_dictionary_version
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/retry-weak-serps")
def admin_gco_retry_weak_serps(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: reintenta SERPs failed/shallow sin repetir ChatGPT."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.retry_weak_serps_for_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/extract-brands")
def admin_gco_extract_brands(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.extract_brands_for_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception("extract_brands falló job=%s", job_id[:8])
        raise HTTPException(status_code=500, detail=f"extract_brands falló: {e}") from e


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/extract-serp-mentions")
def admin_gco_extract_serp_mentions(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.extract_serp_mentions_for_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception("extract_serp_mentions falló job=%s", job_id[:8])
        raise HTTPException(status_code=500, detail=f"extract_serp_mentions falló: {e}") from e


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/post-process")
def admin_gco_post_process(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: marcas + mentions SERP + métricas sobre respuestas ya guardadas."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    errors = []
    try:
        gco.extract_brands_for_job(job_id)
    except Exception as e:
        logger.exception("post-process brands job=%s", job_id[:8])
        errors.append(f"extract_brands: {e}")
    try:
        gco.extract_serp_mentions_for_job(job_id)
    except Exception as e:
        logger.exception("post-process serp mentions job=%s", job_id[:8])
        errors.append(f"extract_serp_mentions: {e}")
    try:
        job = gco.recompute_job_metrics(job_id)
    except Exception as e:
        logger.exception("post-process metrics job=%s", job_id[:8])
        raise HTTPException(status_code=500, detail=f"recompute_metrics falló: {e}") from e
    if errors:
        job = dict(job or {})
        job["post_process_errors"] = errors
        job["warning"] = ((job.get("warning") or "") + " | " if job.get("warning") else "") + " | ".join(
            errors
        )
    return job


@router.post("/admin/testing/google-chatgpt-overlap/{job_id}/recompute-metrics")
def admin_gco_recompute_metrics(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        return gco.recompute_job_metrics(job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class AdminGcoStabilityBody(BaseModel):
    job_ids: List[str] = Field(..., min_length=2, max_length=3)


@router.post("/admin/testing/google-chatgpt-overlap/brand-stability")
def admin_gco_brand_stability(
    body: AdminGcoStabilityBody,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    jobs = []
    for jid in body.job_ids:
        job = gco.get_overlap_job(jid)
        if not job:
            raise HTTPException(status_code=404, detail=f"Job no encontrado: {jid}")
        jobs.append(job)
    return gco.compute_brand_stability(jobs)


class Exp789CeldaBody(BaseModel):
    celda_id: str = Field(..., min_length=1, max_length=64)


class Exp789FreezeBody(BaseModel):
    celda_id: Optional[str] = None


class Exp789CsvBody(BaseModel):
    csv_text: str = Field(..., min_length=1)


class Exp789SecondSourceBody(BaseModel):
    celda_id: str = Field(..., min_length=1, max_length=64)
    csv_text: str = Field(..., min_length=1)


def _exp789_admin(real: User) -> None:
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")


def _exp789_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ProgrammingError as exc:
        raise HTTPException(
            status_code=503,
            detail="Falta aplicar la migración del censo (065_exp789_census).",
        ) from exc


@router.get("/admin/testing/exp789")
def admin_exp789_overview(real: User = Depends(get_real_actor_user)):
    """Censo y prompts de los experimentos 7/8/9. No dispara corridas de LLM."""
    _exp789_admin(real)
    return _exp789_call(exp789.overview)


@router.post("/admin/testing/exp789/censo/construir")
def admin_exp789_build_census(
    body: Exp789CeldaBody,
    real: User = Depends(get_real_actor_user),
):
    """Barrido Places de una celda. Las altas posteriores al congelado no entran en el hash."""
    _exp789_admin(real)
    return _exp789_call(exp789.start_census_build, body.celda_id)


@router.get("/admin/testing/exp789/censo/jobs/{job_id}")
def admin_exp789_census_job(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    _exp789_admin(real)
    job = _exp789_call(exp789.get_census_job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    return job


@router.post("/admin/testing/exp789/censo/congelar")
def admin_exp789_freeze_census(
    body: Exp789FreezeBody,
    real: User = Depends(get_real_actor_user),
):
    _exp789_admin(real)
    return _exp789_call(exp789.freeze_census, body.celda_id)


@router.post("/admin/testing/exp789/censo/segunda-fuente")
def admin_exp789_second_source(
    body: Exp789SecondSourceBody,
    real: User = Depends(get_real_actor_user),
):
    _exp789_admin(real)
    return _exp789_call(exp789.import_second_source, body.celda_id, body.csv_text)


@router.get("/admin/testing/exp789/prompts/plantilla")
def admin_exp789_prompt_template(
    celda_id: str,
    real: User = Depends(get_real_actor_user),
):
    """Devuelve el CSV de 30 prompts de esa celda para pegarlo en el panel."""
    _exp789_admin(real)
    return _exp789_call(exp789.prompt_template, celda_id)


@router.post("/admin/testing/exp789/prompts/importar")
def admin_exp789_import_prompts(
    body: Exp789CsvBody,
    real: User = Depends(get_real_actor_user),
):
    _exp789_admin(real)
    return _exp789_call(exp789.import_prompts, body.csv_text)


@router.post("/admin/testing/exp789/prompts/congelar")
def admin_exp789_freeze_prompts(
    body: Exp789FreezeBody,
    real: User = Depends(get_real_actor_user),
):
    _exp789_admin(real)
    return _exp789_call(exp789.freeze_prompts, body.celda_id)


@router.get("/admin/testing/exp789/corrida")
def admin_exp789_run_status(
    celda_id: str,
    real: User = Depends(get_real_actor_user),
):
    """Última recolección de los tres motores para una celda. No es un experimento."""
    from app.dashboard import admin_exp789_run as exp789_run

    _exp789_admin(real)
    return {"run": _exp789_call(exp789_run.latest_run, celda_id)}


@router.get("/admin/testing/exp789/medicion")
def admin_exp789_measure_status(
    celda_id: str,
    real: User = Depends(get_real_actor_user),
):
    """Última medición de sitios. No llama a ningún modelo."""
    from app.dashboard import admin_exp789_measure as exp789_measure

    _exp789_admin(real)
    return {"medicion": _exp789_call(exp789_measure.latest_medicion, celda_id)}


@router.get("/admin/testing/exp789/medicion.csv")
def admin_exp789_measure_csv(
    celda_id: str,
    real: User = Depends(get_real_actor_user),
):
    """CSV de la medición. No calcula tasas ni modelos."""
    from app.dashboard import admin_exp789_measure as exp789_measure

    _exp789_admin(real)
    filename = f"exp789-sitios-{celda_id or 'celda'}.csv"
    return Response(
        content=_exp789_call(exp789_measure.export_sitios_csv, celda_id),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/admin/testing/exp789/velocidad")
def admin_exp789_speed_status(
    celda_id: str,
    real: User = Depends(get_real_actor_user),
):
    """Última medición de velocidad. No llama a ningún modelo."""
    from app.dashboard import admin_exp789_speed as exp789_speed

    _exp789_admin(real)
    return {"velocidad": _exp789_call(exp789_speed.latest_velocidad, celda_id)}


@router.post("/admin/testing/exp789/velocidad")
def admin_exp789_start_speed(
    body: Exp789CeldaBody,
    real: User = Depends(get_real_actor_user),
):
    """Mide PageSpeed, CrUX y TTFB de las webs de la celda."""
    from app.dashboard import admin_exp789_speed as exp789_speed

    _exp789_admin(real)
    return _exp789_call(exp789_speed.start_velocidad, body.celda_id)


@router.get("/admin/testing/exp789/velocidad.zip")
def admin_exp789_speed_zip(
    celda_id: str,
    real: User = Depends(get_real_actor_user),
):
    """ZIP con velocidad.csv y ttfb_mediciones.csv. No calcula medianas."""
    from app.dashboard import admin_exp789_speed as exp789_speed

    _exp789_admin(real)
    filename = f"exp789-velocidad-{celda_id or 'celda'}.zip"
    return Response(
        content=_exp789_call(exp789_speed.export_velocidad_zip, celda_id),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/admin/testing/exp789/medir")
def admin_exp789_start_measure(
    body: Exp789CeldaBody,
    real: User = Depends(get_real_actor_user),
):
    """Descarga las webs de la celda desde el servidor. Costo de API: 0."""
    from app.dashboard import admin_exp789_measure as exp789_measure

    _exp789_admin(real)
    return _exp789_call(exp789_measure.start_medicion, body.celda_id)


@router.get("/admin/testing/exp789/prompts.zip")
def admin_exp789_prompts_zip(
    celda_id: str,
    real: User = Depends(get_real_actor_user),
):
    """ZIP con respuestas, menciones y citas. No calcula tasas."""
    from app.dashboard import admin_exp789_run as exp789_run

    _exp789_admin(real)
    filename = f"exp789-prompts-{celda_id or 'celda'}.zip"
    return Response(
        content=_exp789_call(exp789_run.export_prompts_zip, celda_id),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/admin/testing/exp789/probar")
def admin_exp789_start_probe(
    body: Exp789CeldaBody,
    real: User = Depends(get_real_actor_user),
):
    """Un prompt de la celda en los tres motores, con puesto y citas."""
    from app.dashboard import admin_exp789_run as exp789_run

    _exp789_admin(real)
    return _exp789_call(exp789_run.start_probe, body.celda_id)


@router.post("/admin/testing/exp789/correr")
def admin_exp789_start_run(
    body: Exp789CeldaBody,
    real: User = Depends(get_real_actor_user),
):
    """Pregunta los prompts congelados a ChatGPT, Gemini y AI Overview. No toca el censo."""
    from app.dashboard import admin_exp789_run as exp789_run

    _exp789_admin(real)
    return _exp789_call(exp789_run.start_run, body.celda_id)


class AdminBrandOverlapBody(BaseModel):
    country_iso: str = Field(..., min_length=2, max_length=2)
    prompts: List[str] = Field(..., min_length=1)


@router.post("/admin/testing/brand-overlap")
def admin_brand_overlap_start(
    body: AdminBrandOverlapBody,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: overlap de marcas recomendadas entre LLMs (Cloro)."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        from app.dashboard.admin_brand_overlap_test import start_brand_overlap_job

        return start_brand_overlap_job(body.country_iso, body.prompts)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/admin/testing/brand-overlap")
def admin_brand_overlap_list(
    limit: int = Query(40, ge=1, le=100),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.dashboard.admin_brand_overlap_test import list_brand_overlap_jobs

    return {"jobs": list_brand_overlap_jobs(limit=limit)}


@router.get("/admin/testing/brand-overlap/{job_id}")
def admin_brand_overlap_status(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.dashboard.admin_brand_overlap_test import get_brand_overlap_job

    job = get_brand_overlap_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado o expirado")
    return job


class AdminRunBrandsScanBody(BaseModel):
    brand_ids: List[str] = Field(..., min_length=1, max_length=99)


@router.post("/admin/testing/run-brands-scan")
def admin_run_brands_scan(
    body: AdminRunBrandsScanBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: encola un análisis por cada marca seleccionada (accesibles al usuario)."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.dashboard.enqueue_scan import try_enqueue_brand_scan
    from app.dashboard.scan_queue import try_start_next_queued_scan

    seen: set[str] = set()
    brand_ids: List[str] = []
    for raw in body.brand_ids:
        bid = str(raw or "").strip()
        if not bid or bid in seen:
            continue
        seen.add(bid)
        brand_ids.append(bid)
    if not brand_ids:
        raise HTTPException(status_code=400, detail="Seleccioná al menos una marca")

    results: List[dict] = []
    for bid in brand_ids:
        brand = ensure_brand_accessible(db, user.id, bid)
        if not brand:
            results.append({"brand_id": bid, "ok": False, "error": "Marca no encontrada o sin acceso"})
            continue
        db.refresh(brand)
        results.append(
            try_enqueue_brand_scan(
                db,
                user=user,
                real=real,
                brand=brand,
                skip_role_check=True,
                skip_trial_limit=True,
            )
        )
    try_start_next_queued_scan()
    queued = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    return {
        "queued_count": len(queued),
        "failed_count": len(failed),
        "results": results,
    }


@router.get("/admin/testing/active-brand-visibility")
def admin_active_brand_visibility(
    paid_or_admin_only: bool = Query(
        False,
        description="Si true, excluye marcas de trial/prueba (solo admin o planes de pago).",
    ),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: visibilidad IA de marcas de usuarios con acceso activo."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.dashboard.admin_active_brand_visibility import list_active_brand_visibility

    return list_active_brand_visibility(db, paid_or_admin_only=paid_or_admin_only)


@router.get("/admin/testing/piloto-automatico")
@router.get("/admin/testing/camino-geo", include_in_schema=False)  # legacy
def admin_piloto_automatico(
    brand_id: str = Query("", max_length=64),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: datos reales de una marca para Piloto automático. No modifica la marca."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.dashboard.admin_camino_geo import camino_geo_snapshot

    payload = camino_geo_snapshot(db, brand_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    return payload


class AdminCaminoGenerateArticleBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    keyword: str = Field("", max_length=200)


class AdminCaminoListadoItem(BaseModel):
    url: str = Field("", max_length=500)
    label: str = Field("", max_length=200)
    cites: int = 0


class AdminCaminoListadoOutreachBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    items: List[AdminCaminoListadoItem] = Field(default_factory=list)


class AdminCaminoCredibilityItem(BaseModel):
    id: str = Field("", max_length=80)
    title: str = Field("", max_length=200)
    result: str = Field("", max_length=4000)
    why: str = Field("", max_length=600)
    severity: str = Field("", max_length=24)
    preview_image_url: str = Field("", max_length=500)
    links: List[str] = Field(default_factory=list)
    owner_only: bool = False


class AdminCaminoCredibilityTestMailBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    to_email: str = Field("", max_length=320)
    page_url: str = Field("", max_length=500)
    preview_image_url: str = Field("", max_length=500)
    items: List[AdminCaminoCredibilityItem] = Field(default_factory=list)
    dry_run: bool = False
    # credibilidad | auditoria | aplicado | mencion
    mail_kind: str = Field("credibilidad", max_length=32)
    # operator → admin; client → dueño de la marca
    audience: str = Field("operator", max_length=16)
    audit_overall: Optional[float] = None
    audit_rating: str = Field("", max_length=40)
    audit_summary: str = Field("", max_length=1200)


@router.post("/admin/testing/piloto-automatico/credibility-test-mail")
@router.post("/admin/testing/camino-geo/credibility-test-mail", include_in_schema=False)  # legacy
def admin_piloto_credibility_test_mail(
    body: AdminCaminoCredibilityTestMailBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: mail de piloto (credibilidad, auditoría o mención) con shell CreceRank vía Resend."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    brand_id = str(body.brand_id or "").strip()
    if not brand_id:
        raise HTTPException(status_code=400, detail="Falta brand_id")
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    from app.dashboard.admin_camino_geo import send_piloto_credibility_test_mail
    from app.setup.brand_display import brand_display_name

    audience = str(body.audience or "operator").strip().lower()
    explicit = str(body.to_email or "").strip()
    to_emails = None
    if audience == "client":
        from app.dashboard.piloto_mails.service import _access_emails_for_brand

        # El correo al cliente sale a las personas vinculadas, no a una sola dirección.
        to_emails = _access_emails_for_brand(db, brand)
        to_email = to_emails[0] if to_emails else ""
        if not to_email:
            raise HTTPException(status_code=400, detail="La marca no tiene personas con acceso y email")
    else:
        to_email = explicit or str(getattr(real, "email", "") or "").strip()
    audit = {
        "overall": body.audit_overall,
        "rating": str(body.audit_rating or "").strip(),
        "summary": str(body.audit_summary or "").strip(),
    }
    try:
        return send_piloto_credibility_test_mail(
            to_email=to_email,
            to_emails=to_emails,
            brand_name=brand_display_name(db, brand) or brand.url or "tu marca",
            items=[item.model_dump() for item in body.items],
            page_url=str(body.page_url or "").strip(),
            dry_run=bool(body.dry_run),
            mail_kind=str(body.mail_kind or "credibilidad"),
            audience=audience,
            audit=audit,
            brand_id=brand_id,
            db=db,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/admin/testing/piloto-automatico/generate-article")
@router.post("/admin/testing/camino-geo/generate-article", include_in_schema=False)  # legacy
def admin_piloto_generate_article(
    body: AdminCaminoGenerateArticleBody,
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: genera el artículo de Content Studio dentro de Piloto automático."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    brand_id = str(body.brand_id or "").strip()
    keyword = str(body.keyword or "").strip()
    if not brand_id or not keyword:
        raise HTTPException(status_code=400, detail="Falta brand_id o keyword")
    from app.dashboard.admin_camino_geo import start_piloto_article_job

    return start_piloto_article_job(brand_id, keyword)


@router.get("/admin/testing/piloto-automatico/generate-article/{job_id}")
@router.get("/admin/testing/camino-geo/generate-article/{job_id}", include_in_schema=False)  # legacy
def admin_piloto_generate_article_status(
    job_id: str,
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.dashboard.admin_camino_geo import piloto_article_job

    payload = piloto_article_job(job_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Trabajo no encontrado o expirado")
    return payload


@router.post("/admin/testing/piloto-automatico/listado-outreach")
@router.post("/admin/testing/camino-geo/listado-outreach", include_in_schema=False)  # legacy
def admin_piloto_listado_outreach(
    body: AdminCaminoListadoOutreachBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Solo admin: busca contacto del listado y arma mails personalizados. No envía."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    brand_id = str(body.brand_id or "").strip()
    if not brand_id or not body.items:
        raise HTTPException(status_code=400, detail="Falta brand_id o listados")
    from app.dashboard.admin_camino_geo import build_listado_outreach_bundle

    try:
        return build_listado_outreach_bundle(
            db,
            brand_id,
            [item.model_dump() for item in body.items],
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/admin/testing/ai-visibility-lead")
def admin_ai_visibility_lead_paragraph(
    brand_id: str = Query("", max_length=64),
    scan_id: str = Query("", max_length=64),
    regenerate: bool = Query(False, description="Ignora párrafo cacheado en scan.summary"),
    include_context: bool = Query(False, description="Incluye JSON de datos usados (debug admin)"),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    """
    Solo admin: párrafo cliente — por qué la marca lidera visibilidad IA (último análisis o scan_id).
    """
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    selected_brand = _resolve_brand_for_content_plan(db, user, brand_id)
    from app.dashboard.ai_visibility_lead import (
        build_ai_visibility_lead_for_scan,
        latest_finished_scan_for_brand,
    )

    scan = latest_finished_scan_for_brand(db, selected_brand.id, scan_id or None)
    if not scan:
        raise HTTPException(
            status_code=404,
            detail="No hay análisis completado para esta marca. Corré un análisis primero.",
        )
    out = build_ai_visibility_lead_for_scan(
        db,
        selected_brand,
        scan,
        regenerate=regenerate,
        persist=False,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "No se pudo generar el párrafo")
    if not include_context:
        out = {k: v for k, v in out.items() if k != "context"}
    return out


class AdminQueryFanoutFetchBody(BaseModel):
    brand_id: str = Field("", max_length=64)
    prompt_id: str = Field("", max_length=64)


@router.get("/admin/testing/query-fanout")
def admin_testing_query_fanout(
    brand_id: str = Query("", max_length=64),
    max_scans: int = Query(5, ge=1, le=10),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    """Solo admin: prompts + fan-out cacheado (rápido, sin Cloro live)."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    selected_brand = _resolve_brand_for_content_plan(db, user, brand_id)
    from app.dashboard.cloro_query_fanout import get_query_fanout_panel

    return get_query_fanout_panel(db, selected_brand, max_scans=max_scans)


@router.post("/admin/testing/query-fanout/fetch-prompt")
def admin_testing_query_fanout_fetch_prompt(
    body: AdminQueryFanoutFetchBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    """Solo admin: Cloro live (ChatGPT + Perplexity) para un prompt; guarda en caché de marca."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    selected_brand = _resolve_brand_for_content_plan(db, user, body.brand_id)
    pid = (body.prompt_id or "").strip()
    if not pid:
        raise HTTPException(status_code=400, detail="prompt_id requerido")
    prompt = (
        db.query(AnalysisPrompt)
        .filter(AnalysisPrompt.id == pid, AnalysisPrompt.brand_id == selected_brand.id)
        .first()
    )
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt no encontrado para esta marca")
    from app.dashboard.cloro_query_fanout import fetch_prompt_fanout_live

    out = fetch_prompt_fanout_live(db, selected_brand, prompt)
    if not out.get("ok"):
        raise HTTPException(status_code=502, detail=out.get("error") or "Error al consultar Cloro")
    return out


@router.get("/admin/testing/content-recommendations-plan")
def admin_content_recommendations_plan_demo(
    brand_id: str = Query("", max_length=64),
    with_images: bool = Query(
        True,
        description="Si true, genera solo imagen demo GMB (titular + CTA) vía Images API (gpt-image-2 por defecto).",
    ),
    regenerate: bool = Query(
        False,
        description="Si true, ignora caché y candado semanal (solo admins). false = misma lectura que el endpoint público con caché.",
    ),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    """
    Solo admin: plan demo de recomendaciones de contenido (10 ideas) validado contra JSON Schema.
    Copy de títulos vía OpenAI (OPENAI_CONTENT_PLAN_MODEL, default gpt-6-sol) + fallback heurístico.
    Opcionalmente adjunta visual_assets (JPEG base64) solo en ideas GMB (titular + CTA en imagen).
    """
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    return _content_recommendations_plan_demo_result(
        db=db,
        user=user,
        real_actor=real,
        brand_id=brand_id,
        with_images=with_images,
        only_cached=False,
        regenerate=regenerate,
    )


@router.get("/admin/testing/geo-playbook-preview")
def admin_geo_playbook_preview(
    brand_id: str = Query("", max_length=64),
    scan_id: str = Query("", max_length=64),
    simulate_access: str = Query(
        "paid",
        description="Simula acceso trial (solo Mes 1) o plan pago.",
    ),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    """
    Fase 1 — preview del programa completo (6 meses expandibles) para admin/testing.
    """
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    access = (simulate_access or "paid").strip().lower()
    if access not in ("trial", "paid"):
        raise HTTPException(status_code=400, detail="simulate_access debe ser trial o paid")

    selected_brand = _resolve_brand_for_content_plan(db, user, brand_id)
    sid = (scan_id or "").strip()
    scan_q = db.query(Scan).filter(Scan.brand_id == selected_brand.id)
    if sid:
        scan = scan_q.filter(Scan.id == sid).first()
        if not scan:
            raise HTTPException(status_code=404, detail="Scan no encontrado para esta marca")
    else:
        scan = (
            scan_q.filter(Scan.finished_at.isnot(None))
            .order_by(Scan.started_at.desc())
            .first()
        )

    geo_cache = getattr(scan, "geo_recommendations_cache", None) if scan else None
    cache_blob = brand_content_plan_cache_blob(selected_brand)
    content_plan: Optional[dict] = None
    content_plan_scan_match = False
    if isinstance(cache_blob, dict) and isinstance(cache_blob.get("plan"), dict):
        if scan and str(cache_blob.get("scan_id") or "") == str(scan.id):
            content_plan = cache_blob["plan"]
            content_plan_scan_match = True
        elif not scan:
            content_plan = cache_blob["plan"]

    # Trial: respetar blur y reglas de acceso reales; paid: desbloquear todo para revisión editorial.
    vis_pct: Optional[float] = None
    if scan is not None and scan.visibility_pct is not None:
        try:
            vis_pct = round(float(scan.visibility_pct), 1)
        except (TypeError, ValueError):
            vis_pct = None
    dr_val: Optional[float] = None
    ahrefs_cache = getattr(selected_brand, "ahrefs_cache", None)
    if isinstance(ahrefs_cache, dict) and ahrefs_cache.get("domain_rating") is not None:
        try:
            dr_val = round(float(ahrefs_cache["domain_rating"]), 1)
        except (TypeError, ValueError):
            dr_val = None

    from app.dashboard.ahrefs_client import domain_from_brand_url

    citation_sources = _citation_sources_from_scan(scan)
    brand_domain = domain_from_brand_url(getattr(selected_brand, "url", "") or "") or ""

    out = preview_geo_playbook(
        brand_id=str(selected_brand.id),
        scan_id=str(scan.id) if scan else None,
        geo_cache=geo_cache if isinstance(geo_cache, dict) else None,
        content_plan=content_plan,
        done_map=geo_actionables_done_map(selected_brand),
        simulate_access=access,
        admin_preview=(access == "paid"),
        visibility_pct=vis_pct,
        domain_rating=dr_val,
        citation_sources=citation_sources,
        brand_domain=brand_domain,
    )
    out["content_plan_scan_match"] = content_plan_scan_match
    out["has_scan"] = scan is not None
    out["has_geo_cache"] = isinstance(geo_cache, dict) and bool(geo_cache.get("checks"))
    out["has_content_plan"] = isinstance(content_plan, dict) and bool(content_plan.get("ideas"))
    if scan and not out["has_geo_cache"]:
        out["warnings"] = ["El scan no tiene geo_recommendations_cache; las tareas técnicas/mención estarán vacías."]
    elif scan and not content_plan_scan_match:
        out["warnings"] = [
            "El plan de contenido cacheado no coincide con este scan; tareas YouTube/Reddit pueden faltar.",
        ]
    else:
        out["warnings"] = []
    anchor = resolve_program_anchor_at(db, str(selected_brand.id))
    if not anchor and scan and scan.finished_at:
        dt = scan.finished_at
        anchor = dt.isoformat() if dt.tzinfo else dt.replace(tzinfo=timezone.utc).isoformat()
    out["program_anchor_at"] = anchor or out.get("program_anchor_at")
    return out


@router.get("/admin/testing/playbook-content-brief")
def admin_playbook_content_brief(
    brand_id: str = Query("", max_length=64),
    task_id: str = Query("", max_length=200),
    channel: str = Query("", max_length=40),
    fortnight_id: str = Query("", max_length=40),
    playbook_slot: str = Query("", max_length=40),
    fortnight_title: str = Query("", max_length=200),
    regenerate: bool = Query(False),
    idea_context: str = Query("", max_length=12000),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
    user: User = Depends(get_current_user),
):
    """Brief publicable enriquecido (OpenAI) para una tarea de contenido del playbook."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    selected_brand = _resolve_brand_for_content_plan(db, user, brand_id)
    ctx: Optional[dict] = None
    raw_ctx = (idea_context or "").strip()
    if raw_ctx:
        try:
            parsed = json.loads(raw_ctx)
            if isinstance(parsed, dict):
                ctx = parsed
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="idea_context debe ser JSON válido")
    from app.dashboard.playbook_content_brief import get_playbook_content_brief

    out = get_playbook_content_brief(
        db,
        brand=selected_brand,
        task_id=task_id,
        channel=channel,
        fortnight_id=fortnight_id,
        playbook_slot=playbook_slot,
        idea_context=ctx,
        fortnight_title=fortnight_title,
        regenerate=regenerate,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "Error al generar brief")
    return out


@router.get("/content-recommendations-plan")
def content_recommendations_plan(
    brand_id: str = Query("", max_length=64),
    with_images: bool = Query(
        True,
        description="Si true, adjunta imagen demo GMB (titular + CTA) cuando corresponda.",
    ),
    only_cached: bool = Query(
        False,
        description="Si true, no regenera el plan: solo devuelve datos si ya hay caché válida para el último scan.",
    ),
    regenerate: bool = Query(
        False,
        description="Solo administradores de plataforma: ignora caché y candado semanal; fuerza nueva generación.",
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    real: User = Depends(get_real_actor_user),
):
    """Plan de contenido para la marca activa del usuario (misma caché que en admin; visible en todos los dispositivos)."""
    return _content_recommendations_plan_demo_result(
        db=db,
        user=user,
        real_actor=real,
        brand_id=brand_id,
        with_images=with_images,
        only_cached=only_cached,
        regenerate=regenerate,
    )


@router.get("/admin/polar/discounts")
def admin_polar_discounts_list(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    q: str = Query("", max_length=200),
    real: User = Depends(get_real_actor_user),
):
    """Lista descuentos/cupones en Polar (mismo token que checkout)."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        from app.billing.polar_checkout import polar_admin_api_configured
        from app.billing.polar_discounts import list_discounts, polar_json_response
    except Exception as e:
        logger.exception("admin_polar_discounts_list import")
        raise HTTPException(
            status_code=502,
            detail=f"No se pudo cargar el módulo Polar: {str(e)[:300]}",
        ) from e

    if not polar_admin_api_configured():
        raise HTTPException(
            status_code=503,
            detail="Polar no está configurado (definí POLAR_ACCESS_TOKEN). Opcional: POLAR_ORGANIZATION_ID.",
        )
    try:
        payload = list_discounts(page=page, limit=limit, name_query=q or None, active_only=True)
        return polar_json_response(payload)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)[:2000]) from e
    except Exception as e:
        logger.exception("admin_polar_discounts_list")
        raise HTTPException(status_code=502, detail=f"Error al listar cupones Polar: {str(e)[:500]}") from e


@router.post("/admin/polar/discounts")
def admin_polar_discounts_create(
    body: AdminPolarDiscountCreateBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Crea un descuento con código en Polar para usar en el checkout."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        from app.billing.polar_checkout import polar_admin_api_configured
        from app.billing.polar_discounts import create_discount
    except Exception as e:
        logger.exception("admin_polar_discounts_create import")
        raise HTTPException(
            status_code=502,
            detail=f"No se pudo cargar el módulo Polar: {str(e)[:300]}",
        ) from e

    if not polar_admin_api_configured():
        raise HTTPException(
            status_code=503,
            detail="Polar no está configurado (definí POLAR_ACCESS_TOKEN). Opcional: POLAR_ORGANIZATION_ID.",
        )
    dt = (body.discount_type or "").strip().lower()
    dur = (body.duration or "").strip().lower()
    if dt not in ("percentage", "fixed_usd"):
        raise HTTPException(
            status_code=400,
            detail="discount_type debe ser percentage o fixed_usd.",
        )
    if dur not in ("once", "forever", "repeating"):
        raise HTTPException(
            status_code=400,
            detail="duration debe ser once, forever o repeating.",
        )
    if dur == "repeating" and (body.duration_in_months is None or body.duration_in_months < 1):
        raise HTTPException(
            status_code=400,
            detail="Con duration=repeating tenés que enviar duration_in_months ≥ 1.",
        )
    if dt == "percentage" and body.percent is None:
        raise HTTPException(status_code=400, detail="percent es obligatorio para discount_type=percentage.")
    if dt == "fixed_usd" and body.amount_cents_usd is None:
        raise HTTPException(
            status_code=400,
            detail="amount_cents_usd es obligatorio para discount_type=fixed_usd.",
        )
    try:
        out = create_discount(
            name=body.name,
            code=body.code,
            discount_type=dt,
            duration=dur,
            percent=body.percent,
            amount_cents_usd=body.amount_cents_usd,
            duration_in_months=body.duration_in_months,
            max_redemptions=body.max_redemptions,
            product_ids=body.product_ids,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    record_audit_event(
        category="admin",
        action="admin.polar.discount_created",
        actor_user_id=real.id,
        subject_user_id=None,
        resource_type="polar_discount",
        resource_id=str(out.get("id") or ""),
        detail={"code": body.code[:64], "name": body.name[:120], "discount_type": dt, "duration": dur},
    )
    return {"ok": True, "discount": out}


@router.delete("/admin/polar/discounts/{discount_id}")
def admin_polar_discounts_delete(
    discount_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    try:
        from app.billing.polar_checkout import polar_admin_api_configured
        from app.billing.polar_discounts import delete_discount
    except Exception as e:
        logger.exception("admin_polar_discounts_delete import")
        raise HTTPException(
            status_code=502,
            detail=f"No se pudo cargar el módulo Polar: {str(e)[:300]}",
        ) from e

    if not polar_admin_api_configured():
        raise HTTPException(
            status_code=503,
            detail="Polar no está configurado (definí POLAR_ACCESS_TOKEN). Opcional: POLAR_ORGANIZATION_ID.",
        )
    try:
        delete_discount(discount_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    record_audit_event(
        category="admin",
        action="admin.polar.discount_deleted",
        actor_user_id=real.id,
        subject_user_id=None,
        resource_type="polar_discount",
        resource_id=discount_id.strip(),
        detail={},
    )
    return {"ok": True}


@router.get("/admin/users")
def admin_list_users(
    q: str = Query("", max_length=200),
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    query = db.query(User)
    if q.strip():
        term = f"%{q.strip().lower()}%"
        query = query.filter(User.email.ilike(term))
    users = query.order_by(User.email.asc()).limit(500).all()
    user_ids = [u.id for u in users]
    brand_counts: dict[str, int] = {}
    last_activity_at: dict[str, datetime] = {}
    from app.auth.signup_source import first_auth_action_by_user, signup_source_payload

    first_auth = first_auth_action_by_user(db, user_ids) if user_ids else {}
    if user_ids:
        for uid, cnt in (
            db.query(Brand.user_id, func.count(Brand.id))
            .filter(Brand.user_id.in_(user_ids))
            .group_by(Brand.user_id)
            .all()
        ):
            brand_counts[uid] = int(cnt)
        # Excluir análisis automáticos (cron semanal): detail.source = daily_cron.
        # Si el usuario solo tiene esos eventos, last_activity_at queda vacío.
        for uid, last_dt in (
            db.query(AuditEvent.actor_user_id, func.max(AuditEvent.created_at))
            .filter(AuditEvent.actor_user_id.in_(user_ids))
            .filter(AuditEvent.actor_user_id.isnot(None))
            .filter(
                or_(
                    AuditEvent.detail.is_(None),
                    AuditEvent.detail.op("->>")("source").is_(None),
                    AuditEvent.detail.op("->>")("source") != "daily_cron",
                )
            )
            .group_by(AuditEvent.actor_user_id)
            .all()
        ):
            if last_dt is not None:
                last_activity_at[uid] = last_dt

    def _dt_iso(dt: Optional[datetime]) -> Optional[str]:
        if dt is None:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()

    return {
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "created_at": _dt_iso(getattr(u, "created_at", None)),
                "last_activity_at": _dt_iso(last_activity_at.get(u.id)),
                "brand_count": brand_counts.get(u.id, 0),
                "plan": effective_plan(u),
                "plan_db": (getattr(u, "plan", None) or "inicial").strip().lower(),
                "plan_effective": effective_plan(u),
                "plan_effective_name": plan_display_name(effective_plan(u)),
                "platform_admin": is_platform_admin(u),
                **signup_source_payload(u, first_auth_action=first_auth.get(u.id)),
            }
            for u in users
        ]
    }


@router.put("/admin/users/{user_id}/plan")
def admin_set_user_plan(
    user_id: str,
    body: AdminSetPlanBody,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    target = get_user_by_id(db, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    new_plan = (body.plan or "").strip().lower()
    if new_plan not in VALID_PLANS:
        raise HTTPException(
            status_code=400,
            detail=f"Plan inválido. Usá uno de: {', '.join(VALID_PLANS)}",
        )
    old_plan = (getattr(target, "plan", None) or "inicial").strip().lower()
    if old_plan == new_plan:
        return {
            "ok": True,
            "user_id": target.id,
            "plan_db": new_plan,
            "plan_effective": effective_plan(target),
            "plan_effective_name": plan_display_name(effective_plan(target)),
            "platform_admin": is_platform_admin(target),
        }
    target.plan = new_plan
    db.commit()
    db.refresh(target)
    from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

    schedule_mailerlite_sync_for_user(target)
    record_audit_event(
        category="admin",
        action="admin.user.plan_set",
        actor_user_id=real.id,
        subject_user_id=target.id,
        resource_type="user",
        resource_id=target.id,
        detail={"from_plan": old_plan, "to_plan": new_plan},
    )
    return {
        "ok": True,
        "user_id": target.id,
        "plan_db": new_plan,
        "plan_effective": effective_plan(target),
        "plan_effective_name": plan_display_name(effective_plan(target)),
        "platform_admin": is_platform_admin(target),
    }


@router.post("/admin/impersonate")
def admin_impersonate(
    body: ImpersonateBody,
    request: Request,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    target = get_user_by_id(db, body.user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    request.session["impersonate_user_id"] = target.id
    record_audit_event(
        category="admin",
        action="admin.impersonate.start",
        actor_user_id=real.id,
        subject_user_id=target.id,
        resource_type="user",
        resource_id=target.id,
    )
    return {"ok": True, "impersonating_user_id": target.id, "email": target.email}


@router.post("/admin/stop-impersonating")
def admin_stop_impersonating(request: Request, real: User = Depends(get_real_actor_user)):
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    prev = request.session.pop("impersonate_user_id", None)
    if prev:
        record_audit_event(
            category="admin",
            action="admin.impersonate.stop",
            actor_user_id=real.id,
            subject_user_id=str(prev),
            resource_type="user",
            resource_id=str(prev),
        )
    return {"ok": True}


@router.get("/admin/users/{user_id}/brands")
def admin_list_user_brands(
    user_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Lista marcas de un usuario (solo admin de plataforma)."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    target = get_user_by_id(db, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    brands = (
        db.query(Brand)
        .filter(Brand.user_id == user_id)
        .order_by(Brand.created_at.asc())
        .all()
    )
    out = []
    for b in brands:
        created = b.created_at.isoformat() if getattr(b, "created_at", None) else None
        scan_count = b.scans.count()
        out.append(
            {
                "id": b.id,
                "url": b.url,
                "country_iso": b.country_iso,
                "created_at": created,
                "scan_count": scan_count,
            }
        )
    return {"brands": out}


@router.delete("/admin/brands/{brand_id}")
def admin_delete_brand(
    brand_id: str,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Elimina una marca y datos en cascada (scans, prompts, etc.). Solo admin."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(status_code=404, detail="Marca no encontrada")
    owner_id = brand.user_id
    url_snapshot = (brand.url or "")[:512]
    db.delete(brand)
    db.commit()
    record_audit_event(
        category="admin",
        action="admin.brand.deleted",
        actor_user_id=real.id,
        subject_user_id=owner_id,
        resource_type="brand",
        resource_id=brand_id,
        detail={"url": url_snapshot},
    )
    return {"ok": True, "deleted_id": brand_id, "user_id": owner_id}


@router.delete("/admin/users/{user_id}")
def admin_delete_user(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    real: User = Depends(get_real_actor_user),
):
    """Elimina un usuario y datos en cascada (marcas → escaneos, facturas, etc.). No podés borrarte a vos mismo."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    if user_id == real.id:
        raise HTTPException(status_code=400, detail="No podés eliminar tu propia cuenta")
    return _hard_delete_user(
        db,
        request,
        user_id,
        actor_user_id=real.id,
        audit_action="admin.user.deleted",
        audit_category="admin",
    )


@router.get("/admin/testing/corpus/summary")
def admin_corpus_summary(
    periodo: Optional[str] = None,
    country: Optional[str] = None,
    city: Optional[str] = None,
    rubro: Optional[str] = None,
    real: User = Depends(get_real_actor_user),
):
    """Resumen de la cosecha mensual. Solo admin. Lee la base del corpus, no la de clientes."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.corpus.report import corpus_summary

    return corpus_summary(periodo=periodo, country=country, city=city, rubro=rubro)


class AdminCorpusManualBody(BaseModel):
    city: str = Field(..., min_length=2, max_length=64)
    rubro: str = Field(..., min_length=2, max_length=80)


@router.post("/admin/testing/corpus/manual")
def admin_corpus_manual_start(
    body: AdminCorpusManualBody,
    real: User = Depends(get_real_actor_user),
):
    """Arranca una prueba de una ciudad y un rubro. Solo admin."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    from app.corpus.manual import ManualBusy, ManualRejected, start_manual

    try:
        return start_manual(body.city, body.rubro)
    except ManualBusy as exc:
        raise HTTPException(status_code=409, detail="Ya hay una prueba en curso") from exc
    except ManualRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/admin/testing/corpus/exports/{kind}.csv")
def admin_corpus_export(
    kind: str,
    periodo: str = Query(..., min_length=7, max_length=7),
    country: Optional[str] = None,
    city: Optional[str] = None,
    rubro: Optional[str] = None,
    real: User = Depends(get_real_actor_user),
):
    """Descarga apariciones o respuestas del periodo. Solo admin."""
    if not is_platform_admin(real):
        raise HTTPException(status_code=403, detail="Solo administradores")
    if kind not in ("apariciones", "respuestas"):
        raise HTTPException(status_code=404, detail="Export desconocido")
    from app.corpus.report import csv_chunks, open_export

    opened = open_export(kind, periodo, country, city, rubro)
    if opened is None:
        raise HTTPException(status_code=503, detail="El corpus no está conectado")
    fields, rows, close = opened

    def generate():
        try:
            yield from csv_chunks(fields, rows)
        finally:
            close()

    filename = f"corpus-{kind}-{periodo}.csv"
    return StreamingResponse(
        generate(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
