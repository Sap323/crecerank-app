"""
OAuth Google Analytics 4 (solo lectura) y resumen de tráfico IA en dashboard.
Añadir en Google Cloud Console la URI de redirección exacta que usa el servidor
  ({BACKEND_ORIGIN}/dashboard/ga4/oauth/callback).
  Deploy separado (front en app.* + API en *.onrender.com): registrá la URI con onrender.com,
  no solo el dominio del front. Ver logs "GA4 OAuth redirect_uri=..." o OAUTH_REDIRECT_BASE.

Cada marca se conecta con su propia cuenta de Google Analytics (OAuth independiente).
"""
import logging
import os
import secrets
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.access import require_active_trial_or_paid
from app.auth.jwt_access import decode_access_token_user_id
from app.auth.models import User
from app.auth.routes import (
    _frontend_url,
    _is_split_api_on_render,
    get_current_user,
    oauth_redirect_base,
)
from app.database import get_db
from app.setup.context import get_active_brand
from app.setup.models import Brand
from app.dashboard.ga4_access import (
    clear_ga4_on_disconnect,
    ensure_brand_ga4_property,
    ga4_owner_user_id,
    ga4_uses_per_brand_oauth,
    resolve_ga4_refresh_token,
    store_ga4_refresh_token,
    user_can_connect_brand_google,
)
from app.dashboard.ga4_service import (
    GA4_SCOPE,
    access_token_from_ga4_refresh,
    exchange_code_for_tokens,
    fetch_ga4_account_property_tree,
    fetch_ga4_traffic_summary,
    find_ga4_property_and_account,
    ga4_oauth_configured,
    normalize_ga4_date_range,
    resolve_ga4_property_on_connect,
)
from app.dashboard.gsc_service import (
    GSC_SCOPE,
    GSC_SCOPE_LEGACY,
    fetch_gsc_search_totals,
    gsc_scope_granted,
    resolve_gsc_site_on_connect,
)

logger = logging.getLogger(__name__)

router = APIRouter()
_paid = [Depends(require_active_trial_or_paid)]


class Ga4SelectPropertyBody(BaseModel):
    property_id: str


def _gsc_metrics(refresh_token: str, site_url: Optional[str], start_date: str, end_date: str) -> dict:
    site = (site_url or "").strip()
    if not site or not refresh_token:
        return {}
    try:
        access = _gsc_access_token(refresh_token)
        return {"gsc": fetch_gsc_search_totals(access, site, start_date, end_date)}
    except Exception:
        logger.exception("GSC summary failed site=%s", site)
        return {"gsc_error": "unavailable"}


def _gsc_access_token(refresh_token: str) -> str:
    """Las conexiones viejas tienen el permiso de escritura. Las nuevas, solo lectura."""
    try:
        return access_token_from_ga4_refresh(refresh_token, scopes=[GA4_SCOPE, GSC_SCOPE])
    except Exception:
        logger.info("GSC refresh with readonly scope failed; retrying legacy scope")
        return access_token_from_ga4_refresh(refresh_token, scopes=[GA4_SCOPE, GSC_SCOPE_LEGACY])


def _ga4_brand_panel(brand: Brand, user: User) -> dict:
    return {
        "brand_id": brand.id,
        "ga4_per_brand_oauth": ga4_uses_per_brand_oauth(user),
        "gsc_site_url": brand.gsc_site_url or None,
    }


def _ga4_redirect_uri(request: Request) -> str:
    return f"{oauth_redirect_base(request).rstrip('/')}/dashboard/ga4/oauth/callback"


def hydrate_session_from_access_token(request: Request, access_token: Optional[str]) -> Optional[str]:
    """La SPA navega a OAuth sin header Bearer; el JWT reconstituye la cookie de sesión."""
    token = (access_token or "").strip()
    if not token:
        return None
    uid = decode_access_token_user_id(token)
    if not uid:
        return None
    request.session["user_id"] = str(uid)
    return str(uid)


async def _nav_access_token(request: Request) -> str:
    token = (request.query_params.get("access_token") or "").strip()
    if token or request.method != "POST":
        return token
    form = await request.form()
    return str(form.get("access_token") or "").strip()


def _ga4_oauth_fail_redirect(request: Request, code: str) -> RedirectResponse:
    return RedirectResponse(_frontend_url("/dashboard", f"ga4_error={code}", request), status_code=302)


def _google_consent_redirect(
    request: Request,
    *,
    scope: str,
    include_granted: bool,
    select_account: bool,
) -> RedirectResponse:
    state = secrets.token_urlsafe(32)
    request.session["ga4_oauth_state"] = state
    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    oauth_params = {
        "client_id": client_id,
        "redirect_uri": _ga4_redirect_uri(request),
        "response_type": "code",
        "scope": scope,
        "access_type": "offline",
        "state": state,
        "include_granted_scopes": "true" if include_granted else "false",
        "prompt": "select_account consent" if select_account else "consent",
    }
    resp = RedirectResponse(
        f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(oauth_params)}",
        status_code=302,
    )
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@router.api_route("/ga4/oauth/start", methods=["GET", "POST"])
async def ga4_oauth_start(
    request: Request,
    db: Session = Depends(get_db),
):
    # Navegación full-page: no hay Authorization. El JWT de localStorage llega por POST.
    hydrate_session_from_access_token(request, await _nav_access_token(request))
    try:
        user = get_current_user(request, db)
        user = require_active_trial_or_paid(request, user)
    except HTTPException as e:
        if e.status_code == 401:
            return _ga4_oauth_fail_redirect(request, "not_authenticated")
        if e.status_code == 402:
            return RedirectResponse(_frontend_url("/pagos", "", request), status_code=302)
        raise
    if not ga4_oauth_configured():
        return _ga4_oauth_fail_redirect(request, "server_config")
    brand = get_active_brand(db, user)
    if not brand:
        return _ga4_oauth_fail_redirect(request, "no_property")
    request.session["ga4_oauth_brand_id"] = brand.id
    request.session["ga4_oauth_effective_user_id"] = user.id
    request.session["ga4_oauth_phase"] = "ga4"
    redirect_uri = _ga4_redirect_uri(request)
    if _is_split_api_on_render():
        app_u = (os.getenv("APP_URL") or "").strip().rstrip("/") or "APP_URL"
        logger.info(
            "GA4 OAuth split deploy: front en %s, API en Render. redirect_uri=%s "
            "(registrá ESA URL en Google Cloud Console, no solo %s/dashboard/ga4/oauth/callback)",
            app_u,
            redirect_uri,
            app_u,
        )
    else:
        logger.info(
            "GA4 OAuth redirect_uri=%s (añadir esta URL exacta en Google Cloud Console → OAuth → URIs de redirección)",
            redirect_uri,
        )
    # Solo el permiso ya aprobado. Search Console va en la pantalla siguiente.
    return _google_consent_redirect(request, scope=GA4_SCOPE, include_granted=False, select_account=True)


@router.get("/ga4/oauth/callback")
def ga4_oauth_callback(
    request: Request,
    db: Session = Depends(get_db),
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
):
    def redir(q: str) -> RedirectResponse:
        return RedirectResponse(_frontend_url("/dashboard", q, request), status_code=302)

    phase = request.session.pop("ga4_oauth_phase", None) or "ga4"
    if error:
        if phase == "gsc":
            denied_brand_id = request.session.pop("ga4_oauth_brand_id", None)
            request.session.pop("ga4_oauth_state", None)
            request.session.pop("ga4_oauth_effective_user_id", None)
            if denied_brand_id:
                denied = db.query(Brand).filter(Brand.id == denied_brand_id).first()
                if denied is not None:
                    denied.gsc_site_url = None
                    db.add(denied)
                    db.commit()
            return redir("ga4=connected&gsc=no_scope")
        return redir(f"ga4_error={error}")
    sess_state = request.session.pop("ga4_oauth_state", None)
    brand_id = request.session.pop("ga4_oauth_brand_id", None)
    effective_uid = request.session.pop("ga4_oauth_effective_user_id", None)
    session_uid = request.session.get("user_id")
    owner_uid = effective_uid or session_uid
    if not code or not state or not sess_state or state != sess_state or not brand_id or not session_uid:
        return redir("ga4_error=invalid_state")
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    effective_user = db.query(User).filter(User.id == owner_uid).first() if owner_uid else None
    if not user_can_connect_brand_google(db, effective_user, brand):
        return redir("ga4_error=forbidden")
    if not ga4_oauth_configured():
        return redir("ga4_error=server_config")
    redirect_uri = _ga4_redirect_uri(request)
    try:
        tok = exchange_code_for_tokens(code, redirect_uri)
    except Exception as e:
        logger.exception("GA4 token exchange failed: %s", e)
        return redir("ga4_error=token_exchange")
    refresh = (tok.get("refresh_token") or "").strip()
    if not refresh:
        refresh = resolve_ga4_refresh_token(db, brand, user=effective_user) or ""
    if not refresh:
        return redir("ga4_error=no_refresh_token")
    access = (tok.get("access_token") or "").strip()
    official = (brand.official_name or "").strip()
    target = (brand.ga4_property_id_target or brand.ga4_property_id or "").strip()
    picked = (
        resolve_ga4_property_on_connect(access, brand.url or "", target, official_name=official)
        if phase == "ga4" and access
        else None
    )
    if (tok.get("refresh_token") or "").strip():
        store_ga4_refresh_token(db, brand, brand.user_id, refresh, user=effective_user)
    if phase == "ga4" and picked:
        prop_id, account_id = picked
        brand.ga4_account_id = account_id or None
        brand.ga4_property_id = prop_id
        brand.ga4_property_id_target = prop_id
    gsc_state = "no_scope"
    if phase == "gsc":
        gsc_site = None
        if gsc_scope_granted(tok.get("scope")) and access:
            gsc_site = resolve_gsc_site_on_connect(access, brand.url or "")
            gsc_state = "connected" if gsc_site else "no_site"
        brand.gsc_site_url = gsc_site
    db.add(brand)
    db.commit()
    if phase == "ga4":
        request.session["ga4_oauth_brand_id"] = brand.id
        request.session["ga4_oauth_effective_user_id"] = owner_uid
        request.session["ga4_oauth_phase"] = "gsc"
        # Segunda pantalla, solo Search Console. include_granted_scopes conserva Analytics.
        return _google_consent_redirect(
            request, scope=GSC_SCOPE, include_granted=True, select_account=False
        )
    return redir(f"ga4=connected&gsc={gsc_state}")


@router.get("/ga4/summary", dependencies=_paid)
def ga4_summary(
    request: Request,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    days: int = 30,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    panel = _ga4_brand_panel(brand, user)
    rt = resolve_ga4_refresh_token(db, brand, user=user)
    if not rt:
        return {"connected": False, "configured": False, **panel}
    if not brand.ga4_property_id:
        try:
            if not ensure_brand_ga4_property(db, brand, rt):
                return {
                    "connected": True,
                    "configured": False,
                    "message": "Elegí la propiedad GA4 en el selector de abajo.",
                    **panel,
                }
        except Exception as e:
            logger.exception("GA4 lazy property pick failed brand_id=%s", brand.id)
            return {
                "connected": True,
                "configured": False,
                "message": "Elegí la propiedad GA4 en el selector de abajo.",
                "error": (str(e) or "Error GA4")[:200],
                **panel,
            }
    rt = resolve_ga4_refresh_token(db, brand, user=user)
    if not rt:
        return {
            "connected": True,
            "configured": False,
            "message": "No se pudo leer el token. Volvé a conectar.",
            **panel,
        }
    try:
        range_start, range_end = normalize_ga4_date_range(
            start_date,
            end_date,
            period_days=days,
        )
        data = fetch_ga4_traffic_summary(
            brand.ga4_property_id,
            rt,
            start_date=range_start,
            end_date=range_end,
        )
        data.update(_gsc_metrics(rt, brand.gsc_site_url, range_start, range_end))
        return {
            "connected": True,
            "configured": True,
            "ga4_account_id": brand.ga4_account_id or None,
            "ga4_property_id": brand.ga4_property_id or None,
            **panel,
            **data,
        }
    except Exception as e:
        logger.exception("GA4 summary failed brand_id=%s", brand.id)
        return {
            "connected": True,
            "configured": True,
            "ga4_account_id": brand.ga4_account_id or None,
            "ga4_property_id": brand.ga4_property_id or None,
            **panel,
            "error": (str(e) or "Error GA4")[:400],
        }


@router.get("/ga4/property-options", dependencies=_paid)
def ga4_property_options(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    rt = resolve_ga4_refresh_token(db, brand, user=user)
    if not rt:
        raise HTTPException(status_code=400, detail="Conectá Google Analytics primero.")
    try:
        access = access_token_from_ga4_refresh(rt)
        accounts = fetch_ga4_account_property_tree(access)
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e)[:200]) from e
    except Exception as e:
        logger.exception("GA4 property-options: %s", e)
        raise HTTPException(status_code=502, detail="No se pudo listar cuentas y propiedades de GA4.") from e
    return {
        "accounts": accounts,
        "current_property_id": brand.ga4_property_id or None,
        "current_account_id": brand.ga4_account_id or None,
        "ga4_per_brand_oauth": ga4_uses_per_brand_oauth(user),
    }


@router.post("/ga4/select-property", dependencies=_paid)
def ga4_select_property(
    body: Ga4SelectPropertyBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    pid = (body.property_id or "").strip()
    if not pid.isdigit() or len(pid) > 20:
        raise HTTPException(status_code=400, detail="ID de propiedad inválido.")
    rt = resolve_ga4_refresh_token(db, brand, user=user)
    if not rt:
        raise HTTPException(status_code=400, detail="Conectá Google Analytics primero.")
    try:
        access = access_token_from_ga4_refresh(rt)
    except Exception as e:
        logger.exception("GA4 refresh for select-property: %s", e)
        raise HTTPException(status_code=502, detail="No se pudo renovar el acceso con Google.") from e
    picked = find_ga4_property_and_account(access, pid)
    if not picked:
        raise HTTPException(
            status_code=400,
            detail="Esa propiedad no está en la cuenta de Google que conectaste.",
        )
    prop_id, account_id = picked
    brand.ga4_property_id = prop_id
    brand.ga4_account_id = account_id or None
    brand.ga4_property_id_target = prop_id
    db.add(brand)
    db.commit()
    return {"ok": True, "ga4_property_id": prop_id, "ga4_account_id": account_id}


@router.post("/ga4/disconnect", dependencies=_paid)
def ga4_disconnect(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    brand = get_active_brand(db, user)
    if not brand:
        raise HTTPException(status_code=404, detail="No brand configured")
    clear_ga4_on_disconnect(db, brand, user=user)
    db.commit()
    return {"ok": True, "ga4_per_brand_oauth": ga4_uses_per_brand_oauth(user)}
