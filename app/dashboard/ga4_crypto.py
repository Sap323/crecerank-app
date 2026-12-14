"""Cifrado local del refresh token GA4 (derivado de SECRET_KEY)."""
import base64
import hashlib
import os

from cryptography.fernet import Fernet


def _fernet() -> Fernet:
    raw = (os.getenv("SECRET_KEY") or "change-me-in-production-min-32-chars") + "|ga4"
    key = hashlib.sha256(raw.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_ga4_refresh_token(plain: str) -> str:
    if not plain:
        return ""
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_ga4_refresh_token(enc: str) -> str:
    if not enc:
        return ""
    try:
        return _fernet().decrypt(enc.encode("ascii")).decode("utf-8")
    except Exception:
        return ""
