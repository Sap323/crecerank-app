"""
Acceso GA4 multi-marca.

Cada marca tiene su propio OAuth de Google y su propia propiedad GA4.
Conectar o desconectar una marca no replica el token en las demás.
"""
from __future__ import annotations

import logging
from typing import Optional, Tuple

from sqlalchemy.orm import Session

from app.auth.models import User
from app.plans import is_platform_admin
from app.dashboard.ga4_crypto import decrypt_ga4_refresh_token, encrypt_ga4_refresh_token
from app.dashboard.ga4_service import (
    access_token_from_ga4_refresh,
    pick_ga4_property_and_account,
    resolve_ga4_property_on_connect,
)
from app.setup.brand_access import ROLE_CO_OWNER, ROLE_OWNER, brand_role_for_user, list_owned_brands
from app.setup.models import Brand

logger = logging.getLogger(__name__)


def user_can_connect_brand_google(db: Session, user: Optional[User], brand: Optional[Brand]) -> bool:
    """El dueño, un coadministrador de la marca o un admin de la plataforma."""
    if user is None or brand is None:
        return False
    if is_platform_admin(user):
        return True
    return brand_role_for_user(db, user.id, brand.id) in (ROLE_OWNER, ROLE_CO_OWNER)


def ga4_owner_user_id(brand: Brand) -> str:
    """Dueño de la marca: su cuenta Google es la que autoriza GA4."""
    return brand.user_id


def ga4_uses_per_brand_oauth(user: Optional[User] = None) -> bool:
    """Cada marca se vincula con su propia cuenta de Google Analytics."""
    return True


def brand_has_ga4_connected(brand: Brand) -> bool:
    return bool(brand.ga4_refresh_token_enc)


def user_has_ga4_connected(db: Session, owner_user_id: str) -> bool:
    for b in list_owned_brands(db, owner_user_id):
        if b.ga4_refresh_token_enc:
            return True
    return False


def should_prompt_ga4_consent(db: Session, brand: Brand, user: User) -> bool:
    if ga4_uses_per_brand_oauth(user):
        return not brand_has_ga4_connected(brand)
    return not user_has_ga4_connected(db, ga4_owner_user_id(brand))


def resolve_ga4_refresh_token(
    db: Session,
    brand: Brand,
    *,
    user: Optional[User] = None,
) -> Optional[str]:
    """
    Token de renovación para la marca activa.
    Usuarios normales: reutiliza el de otra marca del mismo dueño si falta.
    Admin: solo el token de esta marca.
    """
    if brand.ga4_refresh_token_enc:
        rt = decrypt_ga4_refresh_token(brand.ga4_refresh_token_enc)
        if rt:
            return rt
    if ga4_uses_per_brand_oauth(user):
        return None
    owner_id = ga4_owner_user_id(brand)
    for sibling in list_owned_brands(db, owner_id):
        if sibling.id == brand.id or not sibling.ga4_refresh_token_enc:
            continue
        rt = decrypt_ga4_refresh_token(sibling.ga4_refresh_token_enc)
        if rt:
            brand.ga4_refresh_token_enc = sibling.ga4_refresh_token_enc
            db.add(brand)
            db.commit()
            return rt
    return None


def store_ga4_refresh_token(
    db: Session,
    brand: Brand,
    owner_user_id: str,
    refresh_token: str,
    *,
    user: User,
) -> str:
    """Persiste el refresh token. Admin: solo en la marca activa; resto: en todas las marcas del dueño."""
    enc = encrypt_ga4_refresh_token(refresh_token)
    if ga4_uses_per_brand_oauth(user):
        brand.ga4_refresh_token_enc = enc
        db.add(brand)
        return enc
    for b in list_owned_brands(db, owner_user_id):
        b.ga4_refresh_token_enc = enc
        db.add(b)
    return enc


def clear_ga4_for_brand(db: Session, brand: Brand) -> None:
    brand.ga4_refresh_token_enc = None
    brand.ga4_account_id = None
    brand.ga4_property_id = None
    brand.ga4_property_id_target = None
    brand.gsc_site_url = None
    db.add(brand)


def clear_ga4_for_owner_brands(db: Session, owner_user_id: str) -> None:
    for b in list_owned_brands(db, owner_user_id):
        clear_ga4_for_brand(db, b)


def clear_ga4_on_disconnect(db: Session, brand: Brand, *, user: User) -> None:
    if ga4_uses_per_brand_oauth(user):
        clear_ga4_for_brand(db, brand)
        return
    clear_ga4_for_owner_brands(db, ga4_owner_user_id(brand))


def propagate_ga4_token_to_owner_brands(db: Session, owner_user_id: str, refresh_token: str) -> str:
    """Compat: guarda el mismo token cifrado en todas las marcas del dueño."""
    enc = encrypt_ga4_refresh_token(refresh_token)
    for b in list_owned_brands(db, owner_user_id):
        b.ga4_refresh_token_enc = enc
        db.add(b)
    return enc


def ensure_brand_ga4_property(db: Session, brand: Brand, refresh_token: str) -> bool:
    """
    Asigna propiedad GA4 a la marca si falta (por URL / nombre de la marca).
    Devuelve True si quedó configurada.
    """
    if brand.ga4_property_id:
        return True
    try:
        access = access_token_from_ga4_refresh(refresh_token)
    except Exception:
        logger.exception("GA4 refresh failed for brand_id=%s", brand.id)
        return False
    target = (brand.ga4_property_id_target or "").strip()
    official = (brand.official_name or "").strip()
    picked: Optional[Tuple[str, str]] = None
    if access:
        picked = resolve_ga4_property_on_connect(
            access,
            brand.url or "",
            target,
            official_name=official,
        )
        if not picked:
            picked = pick_ga4_property_and_account(
                access,
                brand.url or "",
                official_name=official,
            )
    if not picked:
        return False
    prop_id, account_id = picked
    brand.ga4_property_id = prop_id
    brand.ga4_account_id = account_id or None
    brand.ga4_property_id_target = prop_id
    db.add(brand)
    db.commit()
    return True
