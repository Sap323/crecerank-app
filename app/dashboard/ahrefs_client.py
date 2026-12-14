"""
Cliente Ahrefs API v3 (Site Explorer): DR, historial, keywords top 50 branded / no branded.
Requiere AHREFS_API_KEY y plan con API habilitada.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import date
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.dashboard.scan_api_costs import record_ahrefs_http_request

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.dashboard.models import Scan
    from app.setup.models import Brand

AHREFS_BASE = "https://api.ahrefs.com/v3/site-explorer"
AHREFS_KEYWORDS_EXPLORER_BASE = "https://api.ahrefs.com/v3/keywords-explorer"

# DR por competidor se persiste en scan.summary al completar el análisis; el panel no vuelve a llamar Ahrefs por fila.
_DR_RATING_LOCK = threading.Lock()
_DR_RATING_CACHE: Dict[str, Tuple[float, Optional[float]]] = {}


def count_prior_completed_scans(db: "Session", brand_id: str, current_scan_id: Optional[str] = None) -> int:
    """Análisis completed de la marca anteriores al scan actual (o todos si no se pasa id)."""
    from app.dashboard.models import Scan

    q = db.query(Scan).filter(
        Scan.brand_id == brand_id,
        Scan.execution_status == "completed",
    )
    if current_scan_id:
        q = q.filter(Scan.id != current_scan_id)
    return int(q.count() or 0)


def should_skip_ahrefs_for_trial_auto_scan(
    db: "Session",
    brand: "Brand",
    scan: "Scan",
) -> bool:
    """
    Cuentas prueba + análisis automático (cron): Ahrefs solo en el 1.er completed de la marca.
    En el 2.º / 3.º (y siguientes) auto-scan no se vuelve a gastar créditos (DR marca,
    competidores, historial ni keywords).
    """
    from app.auth.models import User
    from app.dashboard.daily_auto_scan import DAILY_CRON_SOURCE
    from app.plans import PLAN_PRUEBA, effective_plan, stored_plan

    if (getattr(scan, "source", None) or "").strip() != DAILY_CRON_SOURCE:
        return False
    owner = db.query(User).filter(User.id == getattr(brand, "user_id", None)).first()
    if not owner:
        return False
    if stored_plan(owner) != PLAN_PRUEBA or effective_plan(owner) != PLAN_PRUEBA:
        return False
    prior = count_prior_completed_scans(db, brand.id, getattr(scan, "id", None))
    return prior >= 1


def ahrefs_bundle_from_brand_cache(brand: "Brand") -> Dict[str, Any]:
    """Reusa el snapshot ya guardado en la marca (sin llamar a la API)."""
    cache = brand.ahrefs_cache if isinstance(getattr(brand, "ahrefs_cache", None), dict) else {}
    if not cache:
        return {
            "configured": ahrefs_api_configured(),
            "pending_refresh": True,
            "message": "Ahrefs reutilizado omitido: sin caché previo en la marca.",
            "skipped_trial_auto": True,
        }
    out = dict(cache)
    out["skipped_trial_auto"] = True
    out["configured"] = True
    return out


def _organic_keywords_api_limit() -> int:
    """
    Filas pedidas a organic-keywords. Antes: 10_000 → respuestas JSON enormes en RAM (OOM en instancias 512MB).
    Solo usamos filas con best_position ≤ 50; 2500 suele alcanzar; subí con AHREFS_ORGANIC_KEYWORDS_LIMIT si hace falta.
    """
    try:
        raw = (os.getenv("AHREFS_ORGANIC_KEYWORDS_LIMIT") or "2500").strip()
        return max(500, min(10000, int(raw)))
    except ValueError:
        return 2500


def _api_key() -> str:
    raw = (os.getenv("AHREFS_API_KEY") or "").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        raw = raw[1:-1].strip()
    return raw


def ahrefs_api_configured() -> bool:
    return bool(_api_key())


def _domain_rating_cache_ttl_seconds() -> float:
    raw = (os.getenv("AHREFS_DOMAIN_RATING_CACHE_SECONDS") or "900").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 900.0


def _domain_rating_cache_key(target: str, on_date: str) -> str:
    d = (target or "").strip().lower()
    if d.startswith("www."):
        d = d[4:]
    d = d.split("/")[0]
    return f"{d}|{on_date}"


def domain_from_brand_url(url: str) -> str:
    if not url:
        return ""
    u = url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    p = urlparse(u)
    host = (p.netloc or p.path or "").split("/")[0].lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {_api_key()}",
        "Accept": "application/json",
    }


def _get(path: str, params: dict, *, timeout_s: Optional[float] = None) -> Optional[dict]:
    if not _api_key():
        return None
    try:
        # Panel del front espera este bundle; 90s por llamada dejaba la SPA en "Cargando" minutos.
        timeout = timeout_s if timeout_s is not None else float(os.getenv("AHREFS_HTTP_TIMEOUT", "25"))
        with httpx.Client(timeout=timeout) as client:
            r = client.get(f"{AHREFS_BASE}/{path}", headers=_headers(), params=params)
            if r.status_code == 429:
                logger.warning("Ahrefs rate limit")
                return None
            if r.status_code >= 400:
                logger.warning("Ahrefs %s %s: %s", path, r.status_code, r.text[:500])
            r.raise_for_status()
            record_ahrefs_http_request()
            return r.json()
    except Exception as e:
        logger.warning("Ahrefs request failed %s: %s", path, e)
        return None


def _ahrefs_units_from_headers(headers: Any) -> Optional[float]:
    if headers is None:
        return None
    try:
        items = headers.multi_items() if hasattr(headers, "multi_items") else list(headers.items())
    except Exception:
        return None
    keys = (
        "x-api-units-cost-total",
        "x-api-units-cost",
        "x-units-cost-total",
        "x-ahrefs-units-cost",
    )
    for want in keys:
        for k, v in items:
            if str(k or "").lower() == want:
                try:
                    return float(str(v).split(",")[0].strip())
                except (TypeError, ValueError):
                    continue
    return None


def fetch_keywords_explorer_overview(
    keywords: List[str],
    country: str,
    *,
    select: str = "keyword,volume,cpc",
    timeout_s: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Ahrefs Keywords Explorer overview (volume + CPC).
    CPC is returned in USD cents by the API; we convert to USD.
    Units come from x-api-units-cost-total when present.
    """
    cleaned: List[str] = []
    seen: set[str] = set()
    for raw in keywords or []:
        k = " ".join(str(raw or "").split()).strip()
        if not k:
            continue
        key = k.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(k[:80])
    if not cleaned:
        return {"items": [], "units": 0.0, "error": None}
    if not ahrefs_api_configured():
        return {"items": [], "units": 0.0, "error": "Ahrefs no configurado"}

    cc = (country or "US").strip().lower()[:2] or "us"
    timeout = float(timeout_s if timeout_s is not None else os.getenv("AHREFS_KEYWORDS_EXPLORER_TIMEOUT", "40"))
    chunk_size = max(1, min(int(os.getenv("AHREFS_KEYWORDS_EXPLORER_CHUNK", "40")), 200))
    items_out: List[Dict[str, Any]] = []
    units_total = 0.0
    errors: List[str] = []
    for i in range(0, len(cleaned), chunk_size):
        chunk = cleaned[i : i + chunk_size]
        try:
            with httpx.Client(timeout=timeout) as client:
                r = client.get(
                    f"{AHREFS_KEYWORDS_EXPLORER_BASE}/overview",
                    headers=_headers(),
                    params={
                        "select": select,
                        "country": cc,
                        "keywords": ",".join(chunk),
                        "output": "json",
                    },
                )
            record_ahrefs_http_request()
            units = _ahrefs_units_from_headers(r.headers)
            if units is not None:
                units_total += units
            if r.status_code == 429:
                errors.append(f"chunk {i // chunk_size + 1}: rate limit")
                logger.warning("Ahrefs Keywords Explorer rate limit")
                continue
            if r.status_code >= 400:
                errors.append(f"chunk {i // chunk_size + 1}: HTTP {r.status_code}")
                logger.warning(
                    "Ahrefs keywords-explorer/overview %s: %s",
                    r.status_code,
                    (r.text or "")[:400],
                )
                continue
            data = r.json() if r.content else {}
        except Exception as e:
            errors.append(f"chunk {i // chunk_size + 1}: {e}")
            logger.warning("Ahrefs Keywords Explorer failed: %s", e)
            continue
        rows = data.get("keywords") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            kw = str(row.get("keyword") or "").strip()
            if not kw:
                continue
            vol = row.get("volume")
            try:
                vol_i = int(vol) if vol is not None else None
            except (TypeError, ValueError):
                vol_i = None
            cpc_cents = row.get("cpc")
            cpc_usd: Optional[float] = None
            try:
                if cpc_cents is not None:
                    cpc_usd = round(float(cpc_cents) / 100.0, 4)
            except (TypeError, ValueError):
                cpc_usd = None
            item: Dict[str, Any] = {"keyword": kw, "volume": vol_i, "cpc": cpc_usd}
            if "difficulty" in row:
                kd = row.get("difficulty")
                item["difficulty"] = int(kd) if isinstance(kd, (int, float)) else None
            items_out.append(item)
    per_kw_units = (units_total / len(items_out)) if items_out and units_total else 0.0
    if items_out and per_kw_units:
        for it in items_out:
            it["units"] = round(per_kw_units, 4)
    return {
        "items": items_out,
        "units": round(units_total, 4),
        "error": "; ".join(errors) if errors else None,
    }


def fetch_referring_domains(target: str, *, limit: int = 1000, timeout_s: Optional[float] = None) -> Dict[str, Any]:
    """
    Ahrefs Site Explorer refdomains (dominios que enlazan al target, modo subdomains).
    {items: [{domain, links_to_target, first_seen}], units, error}
    """
    tgt = (target or "").strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")
    if not tgt:
        return {"items": [], "units": 0.0, "error": None}
    if not ahrefs_api_configured():
        return {"items": [], "units": 0.0, "error": "Ahrefs no configurado"}
    timeout = float(timeout_s if timeout_s is not None else os.getenv("AHREFS_HTTP_TIMEOUT", "25"))
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.get(
                f"{AHREFS_BASE}/refdomains",
                headers=_headers(),
                params={
                    "target": tgt,
                    "mode": "subdomains",
                    "select": "domain,links_to_target,first_seen",
                    "limit": max(1, min(int(limit), 1000)),
                    "date": date.today().isoformat(),
                    "output": "json",
                },
            )
        record_ahrefs_http_request()
        units = _ahrefs_units_from_headers(r.headers) or 0.0
        if r.status_code >= 400:
            logger.warning("Ahrefs refdomains %s: %s", r.status_code, (r.text or "")[:300])
            return {"items": [], "units": units, "error": f"HTTP {r.status_code}"}
        data = r.json() if r.content else {}
    except Exception as e:
        logger.warning("Ahrefs refdomains failed: %s", e)
        return {"items": [], "units": 0.0, "error": str(e)}
    rows = data.get("refdomains") if isinstance(data, dict) else None
    items: List[Dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        dom = str(row.get("domain") or "").strip().lower()
        if dom:
            items.append({"domain": dom, "links_to_target": row.get("links_to_target"), "first_seen": row.get("first_seen")})
    return {"items": items, "units": units, "error": None}


def _extract_keyword_text(row: dict) -> str:
    if not isinstance(row, dict):
        return ""
    k = row.get("keyword")
    if isinstance(k, str):
        return k.strip()
    if isinstance(k, dict):
        return str(k.get("keyword") or k.get("name") or "").strip()
    return ""


def _dr_value_from_history_row(r: dict) -> Optional[float]:
    """Extrae DR numérico de una fila del endpoint domain-rating-history (variantes de forma Ahrefs v3)."""
    if not isinstance(r, dict):
        return None
    for key in ("domain_rating", "rating", "dr"):
        v = r.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
        if isinstance(v, str) and v.strip():
            try:
                return float(v.strip())
            except ValueError:
                pass
        if isinstance(v, dict):
            inner = v.get("domain_rating") or v.get("rating") or v.get("value")
            if isinstance(inner, (int, float)) and not isinstance(inner, bool):
                return float(inner)
    for nest in ("metrics", "stats", "values"):
        m = r.get(nest)
        if isinstance(m, dict):
            inner = m.get("domain_rating") or m.get("rating")
            if isinstance(inner, (int, float)) and not isinstance(inner, bool):
                return float(inner)
    return None


def _normalize_domain_rating_history_rows(data: Any) -> list:
    if not data:
        return []
    if isinstance(data, dict):
        if data.get("error"):
            return []
        raw = (
            data.get("domain_ratings")
            or data.get("domain_rating_history")
            or (data.get("data") or {}).get("domain_ratings")
        )
        if isinstance(raw, dict):
            raw = raw.get("rows") or raw.get("data") or raw.get("domain_ratings")
        if isinstance(raw, list):
            return raw
        return []
    if isinstance(data, list):
        return data
    return []


def _keyword_rows_from_response(data: dict) -> list:
    if not data:
        return []
    if isinstance(data, dict) and data.get("error"):
        return []
    for key in ("keywords", "rows", "data"):
        v = data.get(key)
        if isinstance(v, list):
            return v
        if isinstance(v, dict) and isinstance(v.get("rows"), list):
            return v["rows"]
    return []


def enrich_competitors_domain_ratings(
    competitors: List[dict],
    brand_dr_from_cache: Optional[float],
) -> None:
    """
    Enriquece in-place cada fila con domain_rating (Ahrefs DR actual).
    La marca propia usa brand_dr_from_cache (mismo valor que el panel Ahrefs de la marca).
    Competidores: una petición por dominio único en esta respuesta (deduplicado).
    """
    if not competitors:
        return
    brand_dr: Optional[float] = None
    if brand_dr_from_cache is not None:
        try:
            brand_dr = round(float(brand_dr_from_cache), 1)
        except (TypeError, ValueError):
            brand_dr = None

    host_cache: Dict[str, Optional[float]] = {}
    api_ok = ahrefs_api_configured()

    def dr_for_host(host: str) -> Optional[float]:
        key = (host or "").strip().lower()
        if key.startswith("www."):
            key = key[4:]
        key = key.split("/")[0]
        if not key:
            return None
        if key in host_cache:
            return host_cache[key]
        if not api_ok:
            host_cache[key] = None
            return None
        raw = fetch_current_domain_rating(key)
        if raw is not None:
            try:
                val = round(float(raw), 1)
            except (TypeError, ValueError):
                val = None
        else:
            val = None
        host_cache[key] = val
        return val

    for c in competitors:
        if c.get("is_own_brand"):
            c["domain_rating"] = brand_dr
            continue
        dom = (c.get("domain") or "").strip()
        c["domain_rating"] = dr_for_host(dom) if dom else None


def persist_scan_summary_competitor_domain_ratings(
    db: "Session",
    scan: "Scan",
    brand: "Brand",
) -> None:
    """
    Tras ``refresh_ahrefs_cache_for_brand``: rellena ``domain_rating`` en ``competitors`` y
    ``competitors_by_prompt`` del scan y hace commit. Así GET /dashboard/panel solo lee summary.
    """
    from sqlalchemy.orm.attributes import flag_modified

    if should_skip_ahrefs_for_trial_auto_scan(db, brand, scan):
        logger.info(
            "Ahrefs competitor DR omitido (trial auto-scan) brand=%s scan=%s",
            getattr(brand, "id", "?"),
            getattr(scan, "id", "?"),
        )
        # Sin API: solo DR propio desde caché de marca (si existe).
        db.refresh(brand)
        ahrefs = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
        brand_dr: Optional[float] = None
        v = ahrefs.get("domain_rating")
        if v is not None:
            try:
                brand_dr = round(float(v), 1)
            except (TypeError, ValueError):
                brand_dr = None
        if brand_dr is None:
            return
        summary = dict(scan.summary or {})
        changed = False
        for key in ("competitors",):
            comps = summary.get(key)
            if isinstance(comps, list) and comps:
                for c in comps:
                    if isinstance(c, dict) and c.get("is_own_brand"):
                        c["domain_rating"] = brand_dr
                        changed = True
        by_p = summary.get("competitors_by_prompt")
        if isinstance(by_p, dict):
            for rows in by_p.values():
                if isinstance(rows, list):
                    for c in rows:
                        if isinstance(c, dict) and c.get("is_own_brand"):
                            c["domain_rating"] = brand_dr
                            changed = True
        if not changed:
            return
        scan.summary = summary
        flag_modified(scan, "summary")
        db.add(scan)
        try:
            db.commit()
        except Exception as e:
            logger.warning(
                "No se pudo persistir domain_rating propio sin Ahrefs (scan=%s): %s",
                getattr(scan, "id", None),
                e,
            )
            try:
                db.rollback()
            except Exception:
                pass
        return

    db.refresh(brand)
    ahrefs = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
    brand_dr: Optional[float] = None
    v = ahrefs.get("domain_rating")
    if v is not None:
        try:
            brand_dr = round(float(v), 1)
        except (TypeError, ValueError):
            brand_dr = None

    summary = dict(scan.summary or {})
    changed = False
    comps = summary.get("competitors")
    if isinstance(comps, list) and comps:
        enrich_competitors_domain_ratings(comps, brand_dr)
        changed = True
    by_p = summary.get("competitors_by_prompt")
    if isinstance(by_p, dict):
        for rows in by_p.values():
            if isinstance(rows, list) and rows:
                enrich_competitors_domain_ratings(rows, brand_dr)
                changed = True
    if not changed:
        return
    scan.summary = summary
    flag_modified(scan, "summary")
    db.add(scan)
    try:
        db.commit()
    except Exception as e:
        logger.warning(
            "No se pudo persistir domain_rating en scan.summary (scan=%s): %s",
            getattr(scan, "id", None),
            e,
        )
        try:
            db.rollback()
        except Exception:
            pass


def parse_ahrefs_domain_snapshot(dr_payload: Any, metrics_payload: Any) -> Optional[Dict[str, Any]]:
    """DR, rank y keywords/tráfico orgánicos de domain-rating + metrics."""
    if not isinstance(dr_payload, dict) or not isinstance(metrics_payload, dict):
        return None
    dr = dr_payload.get("domain_rating")
    raw_rank = None
    if isinstance(dr, dict):
        raw_dr = dr.get("domain_rating")
        raw_rank = dr.get("ahrefs_rank")
    elif isinstance(dr, (int, float)):
        raw_dr = dr
    else:
        return None
    metrics = metrics_payload.get("metrics")
    if not isinstance(metrics, dict) or raw_dr is None:
        return None
    try:
        domain_rating = float(raw_dr)
        org_keywords = int(round(float(metrics.get("org_keywords") or 0)))
        org_traffic = int(round(float(metrics.get("org_traffic") or 0)))
    except (TypeError, ValueError):
        return None
    rank: Optional[int] = None
    if raw_rank is not None:
        try:
            rank = int(raw_rank)
        except (TypeError, ValueError):
            rank = None
    return {
        "domain_rating": domain_rating,
        "ahrefs_rank": rank,
        "org_keywords": org_keywords,
        "org_traffic": org_traffic,
    }


def fetch_domain_snapshot(target: str, on_date: str, *, timeout_s: float = 12.0) -> Optional[Dict[str, Any]]:
    """Snapshot del día para crecerank.com: una llamada de DR y otra de métricas orgánicas."""
    if not target or not _api_key():
        return None
    params = {"target": target, "date": on_date, "output": "json"}
    dr_payload = _get("domain-rating", params, timeout_s=timeout_s)
    metrics_payload = _get(
        "metrics",
        {**params, "mode": "domain", "volume_mode": "monthly"},
        timeout_s=timeout_s,
    )
    return parse_ahrefs_domain_snapshot(dr_payload, metrics_payload)


def fetch_current_domain_rating(target: str, on_date: Optional[str] = None) -> Optional[float]:
    if not target:
        return None
    d = on_date or date.today().isoformat()
    ttl = _domain_rating_cache_ttl_seconds()
    key = _domain_rating_cache_key(target, d)
    now = time.monotonic()
    if ttl > 0:
        with _DR_RATING_LOCK:
            hit = _DR_RATING_CACHE.get(key)
            if hit is not None and (now - hit[0]) < ttl:
                return hit[1]
    data = _get(
        "domain-rating",
        {"target": target, "date": d, "output": "json", "protocol": "both"},
    )
    parsed: Optional[float] = None
    if data:
        dr = data.get("domain_rating")
        if isinstance(dr, dict):
            val = dr.get("domain_rating")
        else:
            val = dr if isinstance(dr, (int, float)) else data.get("domain_rating")
        try:
            parsed = float(val) if val is not None else None
        except (TypeError, ValueError):
            parsed = None
    if ttl > 0:
        with _DR_RATING_LOCK:
            _DR_RATING_CACHE[key] = (now, parsed)
    return parsed


def _month_add_first(d: date, delta_months: int) -> date:
    m0 = d.month - 1 + delta_months
    y = d.year + m0 // 12
    m = m0 % 12 + 1
    return date(y, m, 1)


def _parse_history_date_str(raw_date) -> Optional[str]:
    if raw_date is None:
        return None
    if isinstance(raw_date, str):
        return raw_date[:10] if len(raw_date) >= 10 else raw_date
    return None


def fetch_domain_rating_history(target: str, months: int = 24) -> List[Dict[str, Any]]:
    if not target or not _api_key():
        return []
    months = max(1, min(36, months))
    end = date.today()
    start = _month_add_first(date(end.year, end.month, 1), -(months - 1))
    data = _get(
        "domain-rating-history",
        {
            "target": target,
            "date_from": start.isoformat(),
            "date_to": end.isoformat(),
            "history_grouping": "monthly",
            "output": "json",
            "protocol": "both",
        },
    )
    if not data:
        return []
    rows = _normalize_domain_rating_history_rows(data)
    if not rows:
        logger.warning(
            "Ahrefs domain-rating-history: sin filas parseables, keys=%s",
            list(data.keys()) if isinstance(data, dict) else type(data),
        )
        return []

    today_str = end.isoformat()
    parsed: List[Dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        dr = _dr_value_from_history_row(r)
        raw_date = r.get("date") or r.get("snapshot_date") or r.get("time")
        date_str = _parse_history_date_str(raw_date)
        if date_str and date_str > today_str:
            continue
        if dr is None and date_str is None:
            continue
        parsed.append({"date": date_str or (str(raw_date) if raw_date else None), "domain_rating": dr})

    by_month: Dict[str, Dict[str, Any]] = {}
    for item in parsed:
        d = item.get("date")
        if isinstance(d, str) and len(d) >= 7:
            key = d[:7]
        else:
            key = str(d)
        prev = by_month.get(key)
        if prev is None or (isinstance(d, str) and isinstance(prev.get("date"), str) and d > prev["date"]):
            by_month[key] = item

    return sorted(by_month.values(), key=lambda x: (x.get("date") or ""))


def fetch_top50_branded_stats(target: str, country: str) -> Optional[Dict[str, Any]]:
    if not target or not _api_key():
        return None
    ds = date.today().isoformat()
    cc_requested = ((country or "us").strip() or "us").lower()[:2]
    cc_used = cc_requested

    def _count_and_nonbranded(rows: list, max_list: int = 50) -> tuple:
        branded = non_branded = 0
        non_branded_kw: List[str] = []
        seen: set = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            pos = row.get("best_position")
            if pos is None or pos > 50:
                continue
            if row.get("is_branded") is True:
                branded += 1
            else:
                non_branded += 1
                kw = _extract_keyword_text(row)
                if kw and kw not in seen and len(non_branded_kw) < max_list:
                    seen.add(kw)
                    non_branded_kw.append(kw)
        return branded, non_branded, non_branded_kw

    def _response_ok(d: Any) -> bool:
        if not d or (isinstance(d, dict) and d.get("error")):
            return False
        return bool(_keyword_rows_from_response(d))

    # Sin `where`: la API a veces rechaza filtros; filtramos posición ≤50 en Python (_count_and_nonbranded).
    okw_lim = _organic_keywords_api_limit()
    params = {
        "target": target,
        "date": ds,
        "output": "json",
        "mode": "domain",
        "limit": okw_lim,
        "select": "keyword,best_position,is_branded",
        "country": cc_requested,
    }
    data = _get("organic-keywords", params)
    last_err = None
    if isinstance(data, dict) and data.get("error"):
        last_err = str(data.get("error"))

    if not _response_ok(data):
        p_us = {
            "target": target,
            "date": ds,
            "output": "json",
            "mode": "domain",
            "limit": okw_lim,
            "select": "keyword,best_position,is_branded",
            "country": "us",
        }
        data2 = _get("organic-keywords", p_us)
        if isinstance(data2, dict) and data2.get("error"):
            last_err = str(data2.get("error"))
        if _response_ok(data2):
            data = data2
            cc_used = "us"
        elif data2 and not (isinstance(data2, dict) and data2.get("error")):
            data = data2
            cc_used = "us"

    empty = {
        "top50_keywords_total": 0,
        "branded_top50_count": 0,
        "non_branded_top50_count": 0,
        "branded_top50_pct": None,
        "non_branded_top50_pct": None,
        "non_branded_keywords": [],
        "api_error": last_err or "Sin respuesta de organic-keywords (revisá plan Ahrefs o target).",
        "organic_keywords_country_requested": cc_requested,
        "organic_keywords_country_used": cc_used,
    }

    if not data:
        return empty

    rows = _keyword_rows_from_response(data)
    if not rows:
        return {
            **empty,
            "api_error": last_err
            or "Respuesta sin filas. En Ahrefs → Site Explorer → Organic keywords comprobá datos.",
        }

    branded, non_branded, non_branded_keywords = _count_and_nonbranded(rows)
    del rows
    del data
    total = branded + non_branded
    pct_branded = round(100.0 * branded / total, 1) if total else None
    pct_non_branded = round(100.0 * non_branded / total, 1) if total else None
    return {
        "top50_keywords_total": total,
        "branded_top50_count": branded,
        "non_branded_top50_count": non_branded,
        "branded_top50_pct": pct_branded,
        "non_branded_top50_pct": pct_non_branded,
        "non_branded_keywords": non_branded_keywords,
        "api_error": None,
        "organic_keywords_country_requested": cc_requested,
        "organic_keywords_country_used": cc_used,
    }


def ahrefs_placeholder_until_scan(brand_url: str) -> Dict[str, Any]:
    """Panel sin caché: no llama a la API; los datos se cargan al terminar un análisis."""
    target = domain_from_brand_url(brand_url or "")
    return {
        "configured": True,
        "pending_refresh": True,
        "message": "El análisis SEO se actualiza al completar un nuevo análisis.",
        "target": target or None,
    }


def refresh_ahrefs_cache_for_brand(db, brand, *, scan: Optional["Scan"] = None) -> None:
    """
    Persiste en la marca el bundle Ahrefs (tras análisis completado).
    Falla sin propagar: el scan ya quedó guardado.
    Si ``scan`` es auto-cron de cuenta prueba y ya hubo un completed, no llama a la API.
    """
    from sqlalchemy.orm.attributes import flag_modified

    try:
        if scan is not None and should_skip_ahrefs_for_trial_auto_scan(db, brand, scan):
            prior = count_prior_completed_scans(db, brand.id, getattr(scan, "id", None))
            logger.info(
                "Ahrefs omitido (trial auto-scan, prior_completed=%s) brand=%s scan=%s",
                prior,
                getattr(brand, "id", "?"),
                getattr(scan, "id", "?"),
            )
            return
        bundle = fetch_ahrefs_bundle_for_brand(brand.url, brand.country_iso or "us")
        prev = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
        # No pisar datos de producto guardados en el mismo JSON (p. ej. plan de contenidos cacheado).
        preserved = {}
        for _k in ("content_plan_demo_cache",):
            if _k in prev:
                preserved[_k] = prev[_k]
        brand.ahrefs_cache = {**bundle, **preserved}
        flag_modified(brand, "ahrefs_cache")
        db.add(brand)
        db.commit()
    except Exception as e:
        logger.warning("Ahrefs cache post-scan no guardado (brand=%s): %s", getattr(brand, "id", "?"), e)


def fetch_ahrefs_bundle_for_brand(url: str, country_iso: str) -> Dict[str, Any]:
    if not _api_key():
        return {
            "configured": False,
            "message": "Configurá AHREFS_API_KEY en el servidor para ver DR y keywords.",
        }
    target = domain_from_brand_url(url)
    if not target:
        return {"configured": True, "error": "URL de marca inválida"}

    dr = fetch_current_domain_rating(target)
    history_months = int(os.getenv("AHREFS_DR_HISTORY_MONTHS", "12"))
    history = fetch_domain_rating_history(target, months=history_months)
    cc_arg = ((country_iso or "us").strip() or "us").lower()[:2]
    kw_stats = fetch_top50_branded_stats(target, cc_arg) or {}

    return {
        "configured": True,
        "target": target,
        "domain_rating": dr,
        "domain_rating_history": history,
        "keyword_stats": kw_stats,
        "ahrefs_country_iso": cc_arg,
    }
