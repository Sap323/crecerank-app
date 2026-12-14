"""Fingerprint estable para deduplicar proyectos."""
from __future__ import annotations

import hashlib
from typing import Iterable, Optional, Sequence
from urllib.parse import urlparse


def normalize_target(url_or_domain: Optional[str]) -> str:
    raw = (url_or_domain or "").strip().lower()
    if not raw:
        return ""
    if "://" not in raw and "/" not in raw:
        host = raw[4:] if raw.startswith("www.") else raw
        return host
    try:
        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        host = (parsed.netloc or "").lower().split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        path = (parsed.path or "").rstrip("/").lower()
        if path in ("", "/"):
            return host
        return f"{host}{path}"
    except Exception:
        return raw


def project_fingerprint(
    project_type: str,
    *,
    target: Optional[str] = None,
    prompt_ids: Optional[Sequence[str]] = None,
    check_id: Optional[str] = None,
) -> str:
    """
    hash(tipo + objetivo normalizado + prompts ordenados [+ check_id]).
    Misma brecha → mismo fingerprint aunque cambie el título.
    """
    prompts = sorted({str(p).strip() for p in (prompt_ids or []) if str(p).strip()})
    parts = [
        (project_type or "").strip().lower(),
        normalize_target(target),
        "|".join(prompts),
        (check_id or "").strip().lower(),
    ]
    payload = "\n".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def fingerprint_matches_any(fp: str, existing: Iterable[str]) -> bool:
    return fp in set(existing or [])
