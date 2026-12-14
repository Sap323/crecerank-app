"""
Acceso a marcas: dueño (`brands.user_id`) o miembro (`brand_members`).
Roles miembro: co_owner (dueño invitado), viewer (solo lectura).
Los límites de plan / ejecución de análisis aplican al usuario dueño de la marca.
El dueño invitado (co_owner) puede ejecutar análisis nuevos y agregar prompts; no puede eliminar análisis históricos ni gestionar invitaciones.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Literal, Optional, Tuple

from sqlalchemy.orm import Session

from app.auth.models import User
from app.setup.models import Brand, BrandMember

ROLE_OWNER = "owner"
ROLE_CO_OWNER = "co_owner"
ROLE_VIEWER = "viewer"

BrandRole = Literal["owner", "co_owner", "viewer"]


@dataclass(frozen=True)
class AccessibleBrand:
    brand: Brand
    role: BrandRole


def brand_owner_user(db: Session, brand: Brand) -> Optional[User]:
    return db.query(User).filter(User.id == brand.user_id).first()


def list_brand_access_emails(db: Session, brand: Brand) -> List[str]:
    """Emails de quienes pueden entrar a la marca: dueño y miembros invitados, sin duplicar."""
    emails: List[str] = []
    seen: set[str] = set()

    def _add(raw: Optional[str]) -> None:
        email = (raw or "").strip().lower()
        if not email or "@" not in email or email in seen:
            return
        seen.add(email)
        emails.append(email)

    owner = brand_owner_user(db, brand)
    if owner:
        _add(owner.email)
    rows = (
        db.query(User.email)
        .join(BrandMember, BrandMember.user_id == User.id)
        .filter(BrandMember.brand_id == brand.id)
        .order_by(BrandMember.created_at.asc(), User.email.asc())
        .all()
    )
    for (email,) in rows:
        _add(email)
    return emails


def brand_role_for_user(db: Session, user_id: str, brand_id: str) -> Optional[BrandRole]:
    b = db.query(Brand).filter(Brand.id == brand_id).first()
    if not b:
        return None
    if b.user_id == user_id:
        return ROLE_OWNER
    m = (
        db.query(BrandMember)
        .filter(BrandMember.brand_id == brand_id, BrandMember.user_id == user_id)
        .first()
    )
    if not m:
        return None
    r = (m.role or "").strip()
    if r == ROLE_CO_OWNER:
        return ROLE_CO_OWNER
    if r == ROLE_VIEWER:
        return ROLE_VIEWER
    return None


def list_owned_brands(db: Session, user_id: str) -> List[Brand]:
    return (
        db.query(Brand)
        .filter(Brand.user_id == user_id)
        .order_by(Brand.created_at.asc())
        .all()
    )


def list_accessible_brands_with_roles(db: Session, user_id: str) -> List[AccessibleBrand]:
    """
    Marcas propias primero (rol owner), luego compartidas (co_owner / viewer), orden estable por creación de marca.
    """
    out: List[AccessibleBrand] = []
    seen: set[str] = set()
    for b in list_owned_brands(db, user_id):
        if b.id in seen:
            continue
        seen.add(b.id)
        out.append(AccessibleBrand(brand=b, role=ROLE_OWNER))
    rows = (
        db.query(Brand, BrandMember.role)
        .join(BrandMember, BrandMember.brand_id == Brand.id)
        .filter(BrandMember.user_id == user_id)
        .order_by(Brand.created_at.asc())
        .all()
    )
    for b, role in rows:
        if b.id in seen:
            continue
        seen.add(b.id)
        r = ROLE_CO_OWNER if role == ROLE_CO_OWNER else ROLE_VIEWER
        out.append(AccessibleBrand(brand=b, role=r))
    return out


def get_accessible_brand(db: Session, user_id: str, brand_id: str) -> Optional[AccessibleBrand]:
    role = brand_role_for_user(db, user_id, brand_id)
    if not role:
        return None
    b = db.query(Brand).filter(Brand.id == brand_id).first()
    if not b:
        return None
    return AccessibleBrand(brand=b, role=role)


def user_for_plan_limits(db: Session, member_user: User, brand: Brand) -> User:
    """Usuario cuyo plan aplica a cupos y flags de plan para esta marca (siempre el dueño)."""
    owner = brand_owner_user(db, brand)
    return owner or member_user


def can_edit_brand_config(role: BrandRole) -> bool:
    return role in (ROLE_OWNER, ROLE_CO_OWNER)


def can_manage_members(role: BrandRole) -> bool:
    return role == ROLE_OWNER


def can_run_scans(role: BrandRole) -> bool:
    """Análisis completo o agregar prompts al último análisis. Borrar scans históricos: solo owner (`can_manage_members`)."""
    return role in (ROLE_OWNER, ROLE_CO_OWNER)


def user_has_shared_brand_access(db: Session, user_id: str) -> bool:
    """True si fue invitado a al menos una marca ajena (sin ser dueño de esa marca)."""
    return (
        db.query(BrandMember.id)
        .filter(BrandMember.user_id == user_id)
        .limit(1)
        .first()
        is not None
    )
