"""
Tokens firmados para registro por email (enlace mágico).
"""
import os
from typing import Any, Dict, Optional

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


def _serializer() -> URLSafeTimedSerializer:
    secret = os.getenv("SECRET_KEY", "change-me-in-production-min-32-chars")
    return URLSafeTimedSerializer(secret, salt="crecerank-email-signup-v1")


def make_signup_token(
    email: str,
    name: Optional[str] = None,
    utm_source: Optional[str] = None,
    utm_medium: Optional[str] = None,
    utm_campaign: Optional[str] = None,
    utm_content: Optional[str] = None,
    referrer: Optional[str] = None,
    referral_code: Optional[str] = None,
    max_age_seconds: int = 60 * 60 * 24 * 7,
) -> str:
    """Genera token (el max_age se valida al decodificar)."""
    payload: Dict[str, Any] = {
        "email": email.lower().strip(),
        "name": (name or "").strip(),
        "utm_source": (utm_source or "").strip(),
        "utm_medium": (utm_medium or "").strip(),
        "utm_campaign": (utm_campaign or "").strip(),
        "utm_content": (utm_content or "").strip(),
        "referrer": (referrer or "").strip(),
        "referral_code": (referral_code or "").strip(),
    }
    return _serializer().dumps(payload)


def load_signup_token(token: str, max_age_seconds: int = 60 * 60 * 24 * 7) -> Dict[str, Any]:
    """Decodifica token. Raises BadSignature / SignatureExpired."""
    return _serializer().loads(token, max_age=max_age_seconds)
