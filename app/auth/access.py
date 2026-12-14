"""
Dependencias de acceso: prueba gratis vencida → 402 (excepto facturación, /me y app nativa gratis).
"""
from fastapi import Depends, HTTPException, Request

from app.auth.routes import get_current_user
from app.auth.models import User
from app.auth.native_client import is_native_free_client
from app.plans import has_active_subscription_access, is_platform_admin


def require_active_trial_or_paid(
    request: Request,
    user: User = Depends(get_current_user),
) -> User:
    if is_native_free_client(request):
        return user
    if is_platform_admin(user):
        return user
    if has_active_subscription_access(user):
        return user
    raise HTTPException(
        status_code=402,
        detail={
            "code": "trial_expired",
            "message": "Tu prueba gratis terminó. Suscribite a un plan para seguir usando CreceRank.",
        },
    )


def require_platform_admin_ga4(user: User = Depends(get_current_user)) -> User:
    """Integración GA4 en dashboard: solo administradores de plataforma por ahora."""
    if not is_platform_admin(user):
        raise HTTPException(
            status_code=403,
            detail="Google Analytics integration is only available for platform administrators.",
        )
    return user
