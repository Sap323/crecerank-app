"""Cliente app nativa.

macOS y Android siguen como companion gratuito.
iOS con X-Crece-IAP usa el plan real y cobra con App Store (guideline 3.1.1 / 3.1.3b).
Un build iOS anterior, sin esa cabecera, sigue en el companion gratuito.
"""
from __future__ import annotations

from typing import Optional, Sequence

from fastapi import Request

NATIVE_CLIENT_HEADER = "X-Crece-Client"
CLIENT_MACOS = "macos-app"
CLIENT_IOS = "ios-app"
CLIENT_ANDROID = "android-app"

# Límites generosos para ASO (equivalente ~Profesional en prompts/marcas).
NATIVE_FREE_MAX_BRANDS = 5
NATIVE_IOS_MAX_BRANDS = 1
NATIVE_FREE_MAX_PROMPT_SLOTS = 20
# Solo el build iOS sin StoreKit (companion). Con X-Crece-IAP valen los límites del plan.
NATIVE_IOS_MAX_PROMPT_SLOTS = 2


def native_client_id(request: Optional[Request]) -> Optional[str]:
    if request is None:
        return None
    raw = (request.headers.get(NATIVE_CLIENT_HEADER) or "").strip().lower()
    if raw in (CLIENT_MACOS, CLIENT_IOS, CLIENT_ANDROID):
        return raw
    ua = (request.headers.get("user-agent") or "").lower()
    if "creceranknative" not in ua:
        return None
    # iPadOS 13+ usa UA de escritorio (Macintosh). El sufijo CreceRankNative-iOS
    # contiene "ios"; también matcheamos iphone/ipad por si el UA es móvil.
    if any(x in ua for x in ("iphone", "ipad", "ipod", "ios")):
        return CLIENT_IOS
    if "android" in ua:
        return CLIENT_ANDROID
    return CLIENT_MACOS


def is_ios_client(request: Optional[Request]) -> bool:
    return native_client_id(request) == CLIENT_IOS


def ios_supports_iap(request: Optional[Request]) -> bool:
    """La shell iOS nueva anuncia StoreKit. Sin esto, el build viejo sigue gratis."""
    if request is None or not is_ios_client(request):
        return False
    raw = (request.headers.get("X-Crece-IAP") or "").strip().lower()
    return raw in ("1", "true", "yes")


def is_ios_companion(request: Optional[Request]) -> bool:
    return is_ios_client(request) and not ios_supports_iap(request)


def is_native_free_client(request: Optional[Request]) -> bool:
    client = native_client_id(request)
    if client is None:
        return False
    if client == CLIENT_IOS and ios_supports_iap(request):
        return False
    return True


def max_prompt_slots_for_context(request: Optional[Request], user) -> int:
    from app.plans import max_prompt_slots_for_user

    if is_ios_companion(request):
        return NATIVE_IOS_MAX_PROMPT_SLOTS
    if is_native_free_client(request):
        return NATIVE_FREE_MAX_PROMPT_SLOTS
    return max_prompt_slots_for_user(user)


def max_brands_for_context(request: Optional[Request], user) -> int:
    from app.plans import effective_plan, max_brands_for_plan

    if is_ios_companion(request):
        return NATIVE_IOS_MAX_BRANDS
    if is_native_free_client(request):
        return NATIVE_FREE_MAX_BRANDS
    return max_brands_for_plan(effective_plan(user))


def limit_brands_for_ios_companion(accessible: Sequence, active_id: Optional[str]) -> list:
    """En iOS solo la marca activa (o la primera propia). Un plan web no desbloquea más marcas."""
    items = list(accessible or [])
    if not items:
        return items
    owned = [ab for ab in items if getattr(ab, "role", None) == "owner"]
    pool = owned or items
    if active_id:
        for ab in pool:
            brand = getattr(ab, "brand", None)
            if brand is not None and str(getattr(brand, "id", "")) == str(active_id):
                return [ab]
    return pool[:1]
