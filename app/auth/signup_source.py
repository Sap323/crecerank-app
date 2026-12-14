"""
Fuente de registro para admin: UTM guardado + canal inferido (audit / perfil).
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional

from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.auth.models import User

_AUTH_SIGNUP_ACTIONS = (
    "auth.signup.password_set",
    "auth.login.oauth",
    "auth.login.password",
)

_CHANNEL_BY_ACTION = {
    "auth.login.oauth": "Google",
    "auth.signup.password_set": "Email (registro)",
    "auth.login.password": "Email",
}


def first_auth_action_by_user(db: Session, user_ids: Iterable[str]) -> Dict[str, str]:
    """Primer evento auth por actor (aprox. cómo entró al producto)."""
    ids = [x for x in user_ids if x]
    if not ids:
        return {}
    out: Dict[str, str] = {}
    rows = (
        db.query(AuditEvent.actor_user_id, AuditEvent.action)
        .filter(AuditEvent.actor_user_id.in_(ids))
        .filter(AuditEvent.category == "auth")
        .filter(AuditEvent.action.in_(_AUTH_SIGNUP_ACTIONS))
        .order_by(AuditEvent.actor_user_id.asc(), AuditEvent.created_at.asc())
        .all()
    )
    for uid, action in rows:
        if uid and uid not in out:
            out[uid] = action
    return out


def infer_signup_channel(user: User, first_auth_action: Optional[str]) -> str:
    if first_auth_action:
        return _CHANNEL_BY_ACTION.get(first_auth_action, first_auth_action.replace("auth.", ""))
    if getattr(user, "password_hash", None):
        return "Email"
    if getattr(user, "avatar_url", None):
        return "Google"
    return "Directo / desconocido"


def signup_source_payload(
    user: User,
    *,
    first_auth_action: Optional[str] = None,
) -> dict:
    utm = (getattr(user, "signup_utm_source", None) or "").strip() or None
    medium = (getattr(user, "signup_utm_medium", None) or "").strip() or None
    campaign = (getattr(user, "signup_utm_campaign", None) or "").strip() or None
    content = (getattr(user, "signup_utm_content", None) or "").strip() or None
    referrer = (getattr(user, "signup_referrer", None) or "").strip() or None
    channel = infer_signup_channel(user, first_auth_action)
    parts = []
    if channel:
        parts.append(channel)
    utm_bits = [x for x in (utm, medium, campaign) if x]
    if utm_bits:
        parts.append(f"utm: {' / '.join(utm_bits)}")
    display = " · ".join(parts) if parts else None
    return {
        "signup_utm_source": utm,
        "signup_utm_medium": medium,
        "signup_utm_campaign": campaign,
        "signup_utm_content": content,
        "signup_referrer": referrer,
        "signup_channel": channel,
        "signup_source_display": display,
        "signup_first_auth_action": first_auth_action,
    }
