"""Marca activa del usuario (multi-marca + marcas compartidas)."""
from typing import List, Optional, Set

from sqlalchemy.orm import Session

from app.auth.models import User
from app.setup.models import Brand, BrandVariation
from app.setup.brand_access import (
    AccessibleBrand,
    get_accessible_brand,
    list_accessible_brands_with_roles,
    list_owned_brands,
)


def list_user_brands(db: Session, user_id: str) -> List[Brand]:
    """Solo marcas creadas por el usuario (dueño). Cron y límites de creación de marcas."""
    return list_owned_brands(db, user_id)


def list_accessible_brands(db: Session, user_id: str) -> List[AccessibleBrand]:
    return list_accessible_brands_with_roles(db, user_id)


def get_active_brand(db: Session, user: User) -> Optional[Brand]:
    accessible = list_accessible_brands_with_roles(db, user.id)
    if not accessible:
        return None
    brands = [x.brand for x in accessible]
    aid = getattr(user, "active_brand_id", None)
    if aid:
        for ab in accessible:
            if ab.brand.id == aid:
                return ab.brand
    first = brands[0]
    if getattr(user, "active_brand_id", None) != first.id:
        user.active_brand_id = first.id
        db.commit()
        db.refresh(user)
    return first


def ensure_brand_owned(db: Session, user_id: str, brand_id: str) -> Optional[Brand]:
    """La marca pertenece al usuario como dueño (creador)."""
    return db.query(Brand).filter(Brand.id == brand_id, Brand.user_id == user_id).first()


def ensure_brand_accessible(db: Session, user_id: str, brand_id: str) -> Optional[Brand]:
    """Cualquier rol: owner, co_owner o viewer."""
    ab = get_accessible_brand(db, user_id, brand_id)
    return ab.brand if ab else None


def list_variation_strings_for_brand_id(db: Session, brand_id: str) -> List[str]:
    """
    Variaciones actuales desde la tabla (evita lista ORM desactualizada en la misma sesión).
    Orden estable alfabético; sin duplicados.
    """
    rows = (
        db.query(BrandVariation.variation)
        .filter(BrandVariation.brand_id == brand_id)
        .order_by(BrandVariation.variation.asc())
        .all()
    )
    seen: Set[str] = set()
    out: List[str] = []
    for (v,) in rows:
        s = (v or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out
