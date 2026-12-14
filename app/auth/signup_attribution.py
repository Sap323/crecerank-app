"""First-touch UTM + referrer. El CTA del sitio (utm=crecerank) no pisa un UTM de ads."""

from __future__ import annotations

from typing import Any, Mapping, Optional
from urllib.parse import urlparse

from starlette.requests import Request

SITE_UTM_SOURCES = frozenset({"crecerank", "crecerank.com", "www.crecerank.com", "app.crecerank.com"})
SITE_HOSTS = frozenset({"crecerank.com", "app.crecerank.com", "localhost"})
_SESSION_KEY = "signup_attribution"

_ATTR_KEYS = ("source", "medium", "campaign", "content", "referrer")


def _clip(value: Optional[str], n: int) -> Optional[str]:
    t = (value or "").strip()
    return t[:n] if t else None


def normalize_attribution(
    *,
    source: Optional[str] = None,
    medium: Optional[str] = None,
    campaign: Optional[str] = None,
    content: Optional[str] = None,
    referrer: Optional[str] = None,
) -> dict[str, Optional[str]]:
    return {
        "source": _clip(source, 120),
        "medium": _clip(medium, 120),
        "campaign": _clip(campaign, 120),
        "content": _clip(content, 120),
        "referrer": _clip(referrer, 500),
    }


def _is_site_source(source: Optional[str]) -> bool:
    return (source or "").strip().lower() in SITE_UTM_SOURCES


def merge_attribution(existing: Mapping[str, Any] | None, incoming: Mapping[str, Any] | None) -> dict[str, Optional[str]]:
    """First-touch de adquisición. El CTA del sitio no pisa un UTM de ads; un ad sí pisa el CTA."""
    cur = normalize_attribution(**{k: (existing or {}).get(k) for k in _ATTR_KEYS})
    new = normalize_attribution(**{k: (incoming or {}).get(k) for k in _ATTR_KEYS})
    cur_src = (cur.get("source") or "").lower()
    new_src = (new.get("source") or "").lower()
    if cur_src and _is_site_source(cur_src) and new_src and not _is_site_source(new_src):
        return {
            "source": new.get("source"),
            "medium": new.get("medium") or cur.get("medium"),
            "campaign": new.get("campaign") or cur.get("campaign"),
            "content": new.get("content") or cur.get("content"),
            "referrer": cur.get("referrer") or new.get("referrer"),
        }
    site_overwrite = bool(cur_src) and _is_site_source(new_src) and not _is_site_source(cur_src)
    out = dict(cur)
    for key in _ATTR_KEYS:
        if out.get(key):
            continue
        if site_overwrite and key != "referrer":
            continue
        if new.get(key):
            out[key] = new[key]
    return out


def attribution_from_query(params: Mapping[str, str], *, referrer: Optional[str] = None) -> dict[str, Optional[str]]:
    source = params.get("utm_source") or params.get("source")
    medium = params.get("utm_medium") or params.get("medium")
    ref = referrer or params.get("utm_referrer") or params.get("referrer")
    site_hop = not (source or "").strip() or _is_site_source(source)
    if site_hop and params.get("gclid"):
        source, medium = "google", "cpc"
    elif site_hop and params.get("fbclid"):
        source, medium = "facebook", "paid"
    elif site_hop:
        host = (sanitize_referrer_host(ref) or "").removeprefix("www.")
        if host and host not in SITE_HOSTS:
            source = host
            medium = "organic" if host.endswith("google.com") else "referral"
    return normalize_attribution(
        source=source,
        medium=medium,
        campaign=params.get("utm_campaign") or params.get("campaign"),
        content=params.get("utm_content") or params.get("content"),
        referrer=ref,
    )


def attribution_from_request(request: Request) -> dict[str, Optional[str]]:
    q = {k: str(v) for k, v in request.query_params.items()}
    ref = (request.headers.get("referer") or request.headers.get("referrer") or "").strip()
    return attribution_from_query(q, referrer=ref or None)


def session_attribution(request: Request) -> dict[str, Optional[str]]:
    raw = request.session.get(_SESSION_KEY)
    if isinstance(raw, dict):
        return normalize_attribution(**{k: raw.get(k) for k in _ATTR_KEYS})
    source = (request.session.get("signup_utm_source") or "").strip() or None
    return normalize_attribution(source=source)


def remember_session_attribution(request: Request, incoming: Mapping[str, Any] | None) -> dict[str, Optional[str]]:
    merged = merge_attribution(session_attribution(request), incoming)
    request.session[_SESSION_KEY] = {k: v for k, v in merged.items() if v}
    if merged.get("source"):
        request.session["signup_utm_source"] = merged["source"]
    return merged


def apply_user_attribution(user, attrs: Mapping[str, Any] | None) -> None:
    """Escribe solo campos vacíos (first-touch)."""
    if not user or not attrs:
        return
    mapping = {
        "source": "signup_utm_source",
        "medium": "signup_utm_medium",
        "campaign": "signup_utm_campaign",
        "content": "signup_utm_content",
        "referrer": "signup_referrer",
    }
    for key, col in mapping.items():
        val = _clip(str(attrs.get(key) or ""), 500 if key == "referrer" else 120)
        if not val:
            continue
        current = (getattr(user, col, None) or "").strip()
        if current:
            continue
        setattr(user, col, val)


def sanitize_referrer_host(referrer: Optional[str]) -> Optional[str]:
    raw = (referrer or "").strip()
    if not raw:
        return None
    try:
        host = (urlparse(raw).hostname or "").lower()
    except Exception:
        return None
    return host or None
