"""PKCE S256 helpers (OAuth 2.1)."""
from __future__ import annotations

import base64
import hashlib
import re

_VERIFIER_RE = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")


def is_valid_code_verifier(verifier: str) -> bool:
    return bool(verifier and _VERIFIER_RE.match(verifier))


def s256_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def verify_s256(verifier: str, challenge: str) -> bool:
    if not is_valid_code_verifier(verifier) or not challenge:
        return False
    return s256_challenge(verifier) == challenge.strip()
