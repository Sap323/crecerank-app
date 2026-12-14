"""
Google Search Console: permiso de solo lectura, en una segunda pantalla, y propiedad de la marca.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse

import httpx

logger = logging.getLogger(__name__)

# Solo lectura. El de escritura (webmasters) no se pide: la app no modifica Search Console.
GSC_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
# Conexiones hechas antes de acotar el permiso. Sigue sirviendo para leer.
GSC_SCOPE_LEGACY = "https://www.googleapis.com/auth/webmasters"
_SITES_URL = "https://www.googleapis.com/webmasters/v3/sites"
_DOMAIN_PREFIX = "sc-domain:"


def gsc_scope_granted(scope: object) -> bool:
    """El usuario puede destildar permisos en el consentimiento de Google."""
    granted = set(str(scope or "").split())
    return GSC_SCOPE in granted or GSC_SCOPE_LEGACY in granted


def _host(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def fetch_gsc_sites(access_token: str) -> List[Dict[str, Any]]:
    with httpx.Client(timeout=30.0) as client:
        r = client.get(_SITES_URL, headers={"Authorization": f"Bearer {access_token}"})
    if r.status_code != 200:
        logger.warning("GSC sites HTTP %s: %s", r.status_code, r.text[:300])
        raise ValueError(f"Search Console API HTTP {r.status_code}")
    rows = (r.json() or {}).get("siteEntry")
    return rows if isinstance(rows, list) else []


def pick_gsc_site(entries: object, brand_url: str) -> Optional[str]:
    """
    Propiedad verificada que cubre el sitio de la marca.
    Prefiere la de dominio; si no hay, la de prefijo de URL con el mismo host (https antes que http).
    """
    host = _host(brand_url)
    if not host or not isinstance(entries, list):
        return None
    domain_hits: List[str] = []
    prefix_hits: List[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("permissionLevel") or "") == "siteUnverifiedUser":
            continue
        site = str(entry.get("siteUrl") or "").strip()
        if site.startswith(_DOMAIN_PREFIX):
            domain = site[len(_DOMAIN_PREFIX):].lower().strip(".")
            if domain and (host == domain or host.endswith(f".{domain}")):
                domain_hits.append(site)
        elif _host(site) == host:
            prefix_hits.append(site)
    if domain_hits:
        # Con varias, la más específica: blog.marca.com antes que marca.com.
        return max(domain_hits, key=len)
    if prefix_hits:
        return min(prefix_hits, key=lambda s: (not s.startswith("https://"), len(s)))
    return None


def fetch_gsc_search_totals(
    access_token: str,
    site_url: str,
    start_date: str,
    end_date: str,
) -> Dict[str, Any]:
    """
    Totales de la búsqueda web en el mismo periodo que Analytics.
    AI Overviews y AI Mode van dentro de este total: la API no los separa.
    """
    site = (site_url or "").strip()
    if not site:
        raise ValueError("Falta la propiedad de Search Console")
    url = f"{_SITES_URL}/{quote(site, safe='')}/searchAnalytics/query"
    body = {
        "startDate": start_date,
        "endDate": end_date,
        "type": "web",
    }
    with httpx.Client(timeout=30.0) as client:
        r = client.post(url, headers={"Authorization": f"Bearer {access_token}"}, json=body)
    if r.status_code != 200:
        logger.warning("GSC search analytics HTTP %s: %s", r.status_code, r.text[:300])
        raise ValueError(f"Search Console API HTTP {r.status_code}")
    rows = (r.json() or {}).get("rows")
    row = rows[0] if isinstance(rows, list) and rows else {}
    return {
        "clicks": int(row.get("clicks") or 0),
        "impressions": int(row.get("impressions") or 0),
        "ctr": float(row.get("ctr") or 0),
        "position": float(row.get("position") or 0),
    }


def resolve_gsc_site_on_connect(access_token: str, brand_url: str) -> Optional[str]:
    try:
        return pick_gsc_site(fetch_gsc_sites(access_token), brand_url)
    except (ValueError, httpx.HTTPError):
        logger.exception("GSC site lookup failed")
        return None
