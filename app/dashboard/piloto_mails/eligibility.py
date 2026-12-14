"""Elegibilidad Mail 1: solo plan Profesional (persistido), conexiones web+GA4+GSC."""
from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.auth.models import User
from app.plans import PLAN_PROFESIONAL, stored_plan
from app.setup.brand_access import brand_owner_user
from app.setup.models import Brand


def owner_is_profesional(user: Optional[User]) -> bool:
    """Solo plan Profesional exacto (no Agencia/Admin)."""
    return bool(user) and stored_plan(user) == PLAN_PROFESIONAL


def brand_connections(brand: Brand) -> Dict[str, Any]:
    url = (brand.url or "").strip()
    ga4 = bool(brand.ga4_property_id or brand.ga4_refresh_token_enc)
    gsc = bool((brand.gsc_site_url or "").strip())
    return {
        "web": bool(url),
        "web_url": url,
        "ga4": ga4,
        "gsc": gsc,
        "gsc_site_url": (brand.gsc_site_url or "").strip() or None,
        "all_ready": bool(url) and ga4 and gsc,
    }


def brand_mail1_eligible(db: Session, brand: Brand) -> Dict[str, Any]:
    owner = brand_owner_user(db, brand)
    conns = brand_connections(brand)
    profesional = owner_is_profesional(owner)
    return {
        "eligible": profesional and conns["all_ready"],
        "profesional": profesional,
        "owner_email": (owner.email or "").strip() if owner else "",
        "owner_id": owner.id if owner else None,
        "plan": stored_plan(owner) if owner else "",
        "connections": conns,
        "blockers": [
            *([] if profesional else ["plan_not_profesional"]),
            *([] if conns["web"] else ["web_missing"]),
            *([] if conns["ga4"] else ["ga4_missing"]),
            *([] if conns["gsc"] else ["gsc_missing"]),
        ],
    }
