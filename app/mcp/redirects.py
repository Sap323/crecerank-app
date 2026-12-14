"""Redirect URI matching for MCP OAuth (web exact + native loopback port-agnostic)."""
from __future__ import annotations

from typing import Iterable
from urllib.parse import urlparse


def _norm(uri: str) -> str:
    return (uri or "").strip()


def is_loopback_redirect(uri: str) -> bool:
    try:
        p = urlparse(uri)
    except Exception:
        return False
    if p.scheme != "http":
        return False
    host = (p.hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def loopback_key(uri: str) -> tuple[str, str, str]:
    p = urlparse(uri)
    host = (p.hostname or "").lower()
    if host in ("::1", "localhost"):
        host = "127.0.0.1"
    path = p.path or "/"
    return (p.scheme.lower(), host, path)


def redirect_uri_allowed(requested: str, registered: Iterable[str]) -> bool:
    req = _norm(requested)
    if not req:
        return False
    regs = [_norm(u) for u in registered if _norm(u)]
    if req in regs:
        return True
    if not is_loopback_redirect(req):
        return False
    req_key = loopback_key(req)
    for reg in regs:
        if is_loopback_redirect(reg) and loopback_key(reg) == req_key:
            return True
    return False
