"""
Consultas GA4: sesiones últimos 30 días, sesiones con fuentes tipo LLM/IA, top páginas.
Requiere OAuth scope analytics.readonly y property id GA4.
"""
from __future__ import annotations

import logging
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

GA4_SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
GA4_DEFAULT_PERIOD_DAYS = 30
GA4_MAX_RANGE_DAYS = 366


def _parse_ga4_iso_date(raw: Optional[str]) -> Optional[date]:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def normalize_ga4_date_range(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    *,
    period_days: Optional[int] = None,
) -> Tuple[str, str]:
    today = date.today()
    end_d = _parse_ga4_iso_date(end_date) or today
    if end_d > today:
        end_d = today

    start_d = _parse_ga4_iso_date(start_date)
    if start_d is None:
        fallback_days = period_days if isinstance(period_days, int) and period_days > 0 else GA4_DEFAULT_PERIOD_DAYS
        start_d = end_d - timedelta(days=fallback_days)

    if start_d > end_d:
        start_d = end_d - timedelta(days=GA4_DEFAULT_PERIOD_DAYS)

    if (end_d - start_d).days > GA4_MAX_RANGE_DAYS:
        start_d = end_d - timedelta(days=GA4_MAX_RANGE_DAYS)

    return start_d.isoformat(), end_d.isoformat()


def _shift_date_one_year_back(value: date) -> date:
    try:
        return value.replace(year=value.year - 1)
    except ValueError:
        # 29 feb → 28 feb en año no bisiesto
        return value.replace(year=value.year - 1, day=28)


def shift_ga4_date_range_one_year(start_iso: str, end_iso: str) -> Tuple[str, str]:
    start_d = _parse_ga4_iso_date(start_iso)
    end_d = _parse_ga4_iso_date(end_iso)
    if start_d is None or end_d is None:
        return start_iso, end_iso
    return _shift_date_one_year_back(start_d).isoformat(), _shift_date_one_year_back(end_d).isoformat()

# Subcadenas en sessionSource (GA4) asociadas a tráfico desde asistentes / búsqueda IA.
# CONTAINS en Data API suele ser case-insensitive.
AI_SESSION_SOURCE_SUBSTRINGS: Tuple[str, ...] = (
    "ai assistant",
    "ai-assistant",
    "openai",
    "chatgpt",
    "chat.openai",
    "perplexity",
    "claude",
    "anthropic",
    "gemini",
    "bard.google",
    "copilot",
    "bing.com",
    "edgeservices.bing",
    "you.com",
    "phind",
    "character.ai",
    "poe.com",
    "mistral",
    "grok",
    "x.ai",
    "meta.ai",
    "kagi",
    "deepseek",
    "cursor",
    "llama",
    "cohere",
    "huggingface",
    "hugging face",
    "pi.ai",
    "jasper",
    "writesonic",
    "copy.ai",
    "duck.ai",
)


def _google_oauth_client() -> Tuple[str, str]:
    cid = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    return cid, secret


def ga4_oauth_configured() -> bool:
    cid, secret = _google_oauth_client()
    return bool(cid and secret)


def exchange_code_for_tokens(code: str, redirect_uri: str) -> Dict[str, Any]:
    cid, secret = _google_oauth_client()
    if not cid or not secret:
        raise ValueError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET no configurados")
    with httpx.Client(timeout=30.0) as client:
        r = client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": cid,
                "client_secret": secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        r.raise_for_status()
        return r.json()


def _brand_hostname(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    try:
        p = urlparse(u if u.startswith(("http://", "https://")) else f"https://{u}")
        h = (p.hostname or "").lower()
        if h.startswith("www."):
            h = h[4:]
        return h
    except Exception:
        return ""


def _hostname_from_stream_uri(uri: str) -> str:
    """Host normalizado de defaultUri del stream WEB (GA4 a veces guarda dominio sin esquema)."""
    u = (uri or "").strip()
    if not u:
        return ""
    try:
        if not u.startswith(("http://", "https://")):
            u = f"https://{u}"
        p = urlparse(u)
        h = (p.hostname or "").lower()
        if h.startswith("www."):
            h = h[4:]
        return h
    except Exception:
        return ""


def _stream_matches_brand_host(default_uri: str, brand_host: str) -> bool:
    if not brand_host:
        return False
    stream_host = _hostname_from_stream_uri(default_uri)
    if stream_host and stream_host == brand_host:
        return True
    raw = (default_uri or "").lower().replace("www.", "")
    return brand_host in raw


def _fetch_all_account_summaries(access_token: str) -> List[dict]:
    """
    Todas las filas de accountSummaries (la API pagina; por defecto ~50 por página, máx 200).
    Sin paginar, muchas cuentas no aparecían en el dropdown.
    """
    headers = {"Authorization": f"Bearer {access_token}"}
    out: List[dict] = []
    page_token: Optional[str] = None
    with httpx.Client(timeout=60.0) as client:
        while True:
            params: Dict[str, str] = {"pageSize": "200"}
            if page_token:
                params["pageToken"] = page_token
            r = client.get(
                "https://analyticsadmin.googleapis.com/v1beta/accountSummaries",
                headers=headers,
                params=params,
            )
            if r.status_code != 200:
                logger.warning("GA4 accountSummaries HTTP %s: %s", r.status_code, r.text[:300])
                raise ValueError(f"Admin API HTTP {r.status_code}")
            data = r.json() or {}
            batch = data.get("accountSummaries") or []
            out.extend(batch)
            page_token = (data.get("nextPageToken") or "").strip() or None
            if not page_token:
                break
    return out


def session_source_llm_key(session_source: str) -> str:
    """Clave estable para i18n / etiqueta amigable (minúsculas)."""
    s = (session_source or "").lower()
    if "ai assistant" in s or "ai-assistant" in s:
        return "ai_assistant"
    if "perplexity" in s:
        return "perplexity"
    if "chatgpt" in s or "openai" in s or "chat.openai" in s:
        return "chatgpt"
    if "claude" in s or "anthropic" in s:
        return "claude"
    if "gemini" in s or "bard.google" in s:
        return "gemini"
    if "copilot" in s or "edgeservices.bing" in s or ("bing" in s and ".com" in s):
        return "copilot_bing"
    if "mistral" in s:
        return "mistral"
    if "grok" in s or "x.ai" in s:
        return "grok"
    if "deepseek" in s:
        return "deepseek"
    if "you.com" in s:
        return "you_com"
    if "phind" in s:
        return "phind"
    if "poe.com" in s:
        return "poe"
    if "character.ai" in s:
        return "character_ai"
    if "meta.ai" in s:
        return "meta_ai"
    if "kagi" in s:
        return "kagi"
    if "huggingface" in s or "hugging face" in s:
        return "huggingface"
    if "cursor" in s:
        return "cursor"
    return "other"


def _ga4_property_account_pairs(summaries: List[dict]) -> List[Tuple[str, str]]:
    """Lista (property_numeric_id, account_numeric_id) en el orden del Admin API."""
    pairs: List[Tuple[str, str]] = []
    for acc in summaries:
        acc_res = (acc.get("account") or "").strip()
        aid = acc_res.split("/", 1)[1] if acc_res.startswith("accounts/") else ""
        for ps in acc.get("propertySummaries") or []:
            prop = (ps.get("property") or "").strip()
            if prop.startswith("properties/"):
                pairs.append((prop.split("/", 1)[1], aid))
    return pairs


def _single_property_from_summaries(summaries: List[dict]) -> Optional[Tuple[str, str]]:
    pairs = _ga4_property_account_pairs(summaries)
    if len(pairs) == 1:
        return pairs[0]
    return None


def _fetch_streams_for_property(client: httpx.Client, headers: dict, pid: str) -> List[dict]:
    rr = client.get(
        f"https://analyticsadmin.googleapis.com/v1beta/properties/{pid}/dataStreams",
        headers=headers,
    )
    if rr.status_code != 200:
        return []
    return (rr.json().get("dataStreams") or [])


def _normalized_brand_label(value: str) -> str:
    return "".join(ch for ch in (value or "").lower() if ch.isalnum())


def _property_matches_brand(display_name: str, brand_url: str, official_name: str) -> bool:
    dn = _normalized_brand_label(display_name)
    on = _normalized_brand_label(official_name)
    host = _brand_hostname(brand_url)
    host_label = _normalized_brand_label(host.split(".")[0] if host else "")
    if on and len(on) >= 3 and (on in dn or dn in on):
        return True
    if host_label and len(host_label) >= 3 and host_label in dn:
        return True
    return False


def _pick_property_from_summaries_by_brand(
    summaries: List[dict],
    brand_url: str,
    official_name: str = "",
) -> Optional[Tuple[str, str]]:
    """Empareja propiedad GA4 por nombre visible o dominio de la marca (sin consultar streams)."""
    for acc in summaries:
        acc_res = (acc.get("account") or "").strip()
        aid = acc_res.split("/", 1)[1] if acc_res.startswith("accounts/") else ""
        for ps in acc.get("propertySummaries") or []:
            prop = (ps.get("property") or "").strip()
            if not prop.startswith("properties/"):
                continue
            pname = (ps.get("displayName") or "").strip()
            if _property_matches_brand(pname, brand_url, official_name):
                return (prop.split("/", 1)[1], aid)
    return None


def resolve_ga4_property_on_connect(
    access_token: str,
    brand_url: str,
    target_property_id: str = "",
    official_name: str = "",
) -> Optional[Tuple[str, str]]:
    """
    Resolución rápida al conectar OAuth: sin barrer streams de todas las propiedades.
    Si hay varias cuentas/propiedades, devuelve None y el usuario elige en el picker.
    """
    target = (target_property_id or "").strip()
    if target:
        found = find_ga4_property_and_account(access_token, target)
        if found:
            return found
    try:
        summaries = _fetch_all_account_summaries(access_token)
    except ValueError:
        return None
    single = _single_property_from_summaries(summaries)
    if single:
        return single
    return _pick_property_from_summaries_by_brand(summaries, brand_url, official_name)


def pick_ga4_property_and_account(
    access_token: str,
    brand_url: str,
    official_name: str = "",
) -> Optional[Tuple[str, str]]:
    """
    Elige (property_id, account_id) numéricos: primero stream WEB cuya defaultUri contiene el host;
    si no, primera propiedad con stream web; si no, primera propiedad listada.
    """
    host = _brand_hostname(brand_url)
    try:
        summaries = _fetch_all_account_summaries(access_token)
    except ValueError:
        return None
    pairs = _ga4_property_account_pairs(summaries)
    if not pairs:
        return None

    by_brand = _pick_property_from_summaries_by_brand(summaries, brand_url, official_name)
    if by_brand:
        return by_brand

    headers = {"Authorization": f"Bearer {access_token}"}
    max_scan = 24

    def match_in_streams(pid: str, aid: str) -> Optional[Tuple[str, str]]:
        with httpx.Client(timeout=30.0) as client:
            for stream in _fetch_streams_for_property(client, headers, pid):
                if stream.get("type") != "WEB_DATA_STREAM":
                    continue
                web = stream.get("webStreamData") or {}
                default_uri = web.get("defaultUri") or ""
                if host and _stream_matches_brand_host(default_uri, host):
                    return (pid, aid)
        return None

    if host:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {
                pool.submit(match_in_streams, pid, aid): (pid, aid)
                for pid, aid in pairs[:max_scan]
            }
            for fut in as_completed(futures):
                hit = fut.result()
                if hit:
                    return hit

    with httpx.Client(timeout=45.0) as client:
        for pid, aid in pairs[:max_scan]:
            for stream in _fetch_streams_for_property(client, headers, pid):
                if stream.get("type") == "WEB_DATA_STREAM":
                    return (pid, aid)
    return (pairs[0][0], pairs[0][1])


def fetch_ga4_account_property_tree(access_token: str) -> List[Dict[str, Any]]:
    """
    Cuentas y propiedades visibles con el token (accountSummaries, todas las páginas).
    Cada cuenta: { id, name, properties: [{ id, name }] }.
    """
    summaries = _fetch_all_account_summaries(access_token)
    out: List[Dict[str, Any]] = []
    for acc in summaries:
        acc_res = (acc.get("account") or "").strip()
        aid = acc_res.split("/", 1)[1] if acc_res.startswith("accounts/") else ""
        aname = (acc.get("displayName") or "").strip() or (f"Account {aid}" if aid else "Account")
        props: List[Dict[str, str]] = []
        for ps in acc.get("propertySummaries") or []:
            prop = (ps.get("property") or "").strip()
            if not prop.startswith("properties/"):
                continue
            pid = prop.split("/", 1)[1]
            pname = (ps.get("displayName") or "").strip() or f"Property {pid}"
            props.append({"id": pid, "name": pname})
        if aid:
            out.append({"id": aid, "name": aname, "properties": props})
    out.sort(key=lambda x: (x.get("name") or "").lower())
    for acc in out:
        acc["properties"].sort(key=lambda p: (p.get("name") or "").lower())
    return out


def find_ga4_property_and_account(access_token: str, property_numeric_id: str) -> Optional[Tuple[str, str]]:
    """Busca (property_id, account_id) si esa propiedad está en accountSummaries."""
    want = (property_numeric_id or "").strip()
    if not want.isdigit():
        return None
    try:
        summaries = _fetch_all_account_summaries(access_token)
    except ValueError:
        return None
    pairs = _ga4_property_account_pairs(summaries)
    for pid, aid in pairs:
        if pid == want:
            return (pid, aid)
    return None


def access_token_from_ga4_refresh(refresh_token: str, scopes: Optional[List[str]] = None) -> str:
    from google.auth.transport.requests import Request as GoogleAuthRequest

    creds = _ga_credentials(refresh_token, scopes)
    creds.refresh(GoogleAuthRequest())
    tok = (creds.token or "").strip()
    if not tok:
        raise ValueError("Token de acceso vacío tras renovar con Google")
    return tok


def _ga_credentials(refresh_token: str, scopes: Optional[List[str]] = None):
    from google.oauth2.credentials import Credentials

    cid, secret = _google_oauth_client()
    return Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=secret,
        scopes=list(scopes) if scopes else [GA4_SCOPE],
    )


def _ai_traffic_filter():
    from google.analytics.data_v1beta.types import Filter, FilterExpression, FilterExpressionList

    mt_contains = Filter.StringFilter.MatchType.CONTAINS
    mt_exact = Filter.StringFilter.MatchType.EXACT
    exprs = []

    for sub in AI_SESSION_SOURCE_SUBSTRINGS:
        exprs.append(
            FilterExpression(
                filter=Filter(
                    field_name="sessionSource",
                    string_filter=Filter.StringFilter(match_type=mt_contains, value=sub),
                )
            )
        )

    # Canal nativo GA4 "AI Assistant" (medium ai-assistant / channel group AI Assistant).
    exprs.append(
        FilterExpression(
            filter=Filter(
                field_name="sessionMedium",
                string_filter=Filter.StringFilter(match_type=mt_exact, value="ai-assistant"),
            )
        )
    )
    exprs.append(
        FilterExpression(
            filter=Filter(
                field_name="sessionDefaultChannelGroup",
                string_filter=Filter.StringFilter(match_type=mt_exact, value="AI Assistant"),
            )
        )
    )
    exprs.append(
        FilterExpression(
            filter=Filter(
                field_name="sessionCampaignName",
                string_filter=Filter.StringFilter(match_type=mt_exact, value="(ai-assistant)"),
            )
        )
    )

    return FilterExpression(or_group=FilterExpressionList(expressions=exprs))


def _fetch_ga4_session_totals(client, prop: str, start_iso: str, end_iso: str, ai_filter) -> Tuple[int, int]:
    from google.analytics.data_v1beta.types import DateRange, Metric, RunReportRequest

    dr = [DateRange(start_date=start_iso, end_date=end_iso)]

    total_resp = client.run_report(
        RunReportRequest(
            property=prop,
            date_ranges=dr,
            metrics=[Metric(name="sessions")],
        )
    )
    total_sessions = 0
    if total_resp.rows:
        try:
            total_sessions = int(total_resp.rows[0].metric_values[0].value or 0)
        except (TypeError, ValueError):
            total_sessions = 0

    ai_resp = client.run_report(
        RunReportRequest(
            property=prop,
            date_ranges=dr,
            metrics=[Metric(name="sessions")],
            dimension_filter=ai_filter,
        )
    )
    ai_sessions = 0
    if ai_resp.rows:
        try:
            ai_sessions = int(ai_resp.rows[0].metric_values[0].value or 0)
        except (TypeError, ValueError):
            ai_sessions = 0

    return total_sessions, ai_sessions


_GA4_UNSET_LABELS = {"(not set)", "(not provided)", "(other)", "(none)", ""}


def _clean_ga4_label(value: str) -> str:
    return (value or "").strip()


def page_url_from_ga4_host(host: str, path: str) -> Optional[str]:
    """URL real de la vista. El host de GA4 no es el dominio guardado en la marca."""
    raw_path = _clean_ga4_label(path)
    if raw_path.lower().startswith(("http://", "https://")):
        return raw_path
    host_name = _clean_ga4_label(host).lower()
    if host_name in _GA4_UNSET_LABELS or " " in host_name or "/" in host_name:
        return None
    if raw_path.lower() in _GA4_UNSET_LABELS:
        return None
    path_part = raw_path if raw_path.startswith("/") else f"/{raw_path}"
    return f"https://{host_name}{path_part}"


def accumulate_ai_top_pages(
    hits: List[Tuple[str, str, str, str, int]],
    *,
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """
    hits: (host, path, title, session_source, views).

    Una fila por host + ruta. En una SPA el <title> es el de la home en casi
    todas las rutas; agrupar por título las partía y el enlace se armaba con
    el dominio de la marca, que en la app abre un 404.
    """
    page_acc: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for host, path, title, src, views in hits:
        if views <= 0:
            continue
        host_key = _clean_ga4_label(host).lower()
        raw_path = _clean_ga4_label(path) or "/"
        if raw_path.lower().startswith(("http://", "https://")):
            parsed = urlparse(raw_path)
            host_key = (parsed.hostname or host_key or "").lower()
            raw_path = parsed.path or "/"
        path_key = raw_path if raw_path.startswith("/") else f"/{raw_path}"
        title_clean = _clean_ga4_label(title) or path_key
        src_clean = _clean_ga4_label(src) or "(not set)"
        key = (host_key, path_key)
        slot = page_acc.get(key)
        if slot is None:
            slot = {
                "views": 0,
                "title": title_clean,
                "title_views": 0,
                "sources": defaultdict(int),
            }
            page_acc[key] = slot
        slot["views"] += int(views)
        slot["sources"][src_clean] += int(views)
        if int(views) >= slot["title_views"] and title_clean and title_clean != path_key:
            slot["title"] = title_clean
            slot["title_views"] = int(views)

    ranked = sorted(page_acc.items(), key=lambda item: -item[1]["views"])[:limit]
    top_pages: List[Dict[str, Any]] = []
    for (host_key, path_key), info in ranked:
        src_list = sorted(info["sources"].items(), key=lambda item: -item[1])
        top_pages.append(
            {
                "host": host_key,
                "path": path_key,
                "title": info["title"],
                "url": page_url_from_ga4_host(host_key, path_key),
                "views": info["views"],
                "by_source": [
                    {
                        "session_source": source,
                        "views": count,
                        "llm_key": session_source_llm_key(source),
                    }
                    for source, count in src_list
                ],
            }
        )
    return top_pages


def fetch_ga4_traffic_summary(
    property_numeric_id: str,
    refresh_token: str,
    *,
    start_date: str,
    end_date: str,
) -> Dict[str, Any]:
    """
    Sesiones totales e IA en el periodo elegido, serie diaria, % y top 3 páginas.
    """
    from google.analytics.data_v1beta import BetaAnalyticsDataClient
    from google.analytics.data_v1beta.types import (
        DateRange,
        Dimension,
        Metric,
        OrderBy,
        RunReportRequest,
    )

    start_iso, end_iso = normalize_ga4_date_range(start_date, end_date)
    prop = f"properties/{property_numeric_id.strip()}"
    creds = _ga_credentials(refresh_token)
    client = BetaAnalyticsDataClient(credentials=creds)
    dr = [DateRange(start_date=start_iso, end_date=end_iso)]
    ai_filter = _ai_traffic_filter()
    date_order = [OrderBy(dimension=OrderBy.DimensionOrderBy(dimension_name="date"))]

    total_sessions, ai_sessions = _fetch_ga4_session_totals(client, prop, start_iso, end_iso, ai_filter)

    sources_resp = client.run_report(
        RunReportRequest(
            property=prop,
            date_ranges=dr,
            dimensions=[Dimension(name="sessionSource")],
            metrics=[Metric(name="sessions")],
            dimension_filter=ai_filter,
            limit=50,
        )
    )
    ai_traffic_by_source: List[Dict[str, Any]] = []
    for row in sources_resp.rows or []:
        src = (row.dimension_values[0].value or "").strip() or "(not set)"
        try:
            n = int(row.metric_values[0].value or 0)
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            ai_traffic_by_source.append(
                {
                    "session_source": src,
                    "sessions": n,
                    "llm_key": session_source_llm_key(src),
                }
            )
    ai_traffic_by_source.sort(key=lambda x: -x["sessions"])
    # Agrupar por llm_key (p. ej. chat.openai.com + openai → un solo ChatGPT).
    by_llm: Dict[str, Dict[str, Any]] = {}
    for row in ai_traffic_by_source:
        key = (row.get("llm_key") or "other").strip() or "other"
        n = int(row.get("sessions") or 0)
        if n <= 0:
            continue
        if key not in by_llm:
            by_llm[key] = {
                "llm_key": key,
                "sessions": 0,
                "session_source": row.get("session_source") or key,
                "_best": 0,
            }
        by_llm[key]["sessions"] += n
        if n >= by_llm[key]["_best"]:
            by_llm[key]["session_source"] = row.get("session_source") or key
            by_llm[key]["_best"] = n
    ai_traffic_by_source = sorted(
        (
            {k: v for k, v in item.items() if k != "_best"}
            for item in by_llm.values()
        ),
        key=lambda x: -x["sessions"],
    )[:15]

    ts_total: Dict[str, int] = {}
    ts_resp = client.run_report(
        RunReportRequest(
            property=prop,
            date_ranges=dr,
            dimensions=[Dimension(name="date")],
            metrics=[Metric(name="sessions")],
            order_bys=date_order,
            limit=400,
        )
    )
    for row in ts_resp.rows or []:
        raw_date = (row.dimension_values[0].value or "").strip()
        try:
            n = int(row.metric_values[0].value or 0)
        except (TypeError, ValueError):
            n = 0
        if raw_date:
            ts_total[raw_date] = n

    ts_ai: Dict[str, int] = {}
    ai_ts_resp = client.run_report(
        RunReportRequest(
            property=prop,
            date_ranges=dr,
            dimensions=[Dimension(name="date")],
            metrics=[Metric(name="sessions")],
            dimension_filter=ai_filter,
            order_bys=date_order,
            limit=400,
        )
    )
    for row in ai_ts_resp.rows or []:
        raw_date = (row.dimension_values[0].value or "").strip()
        try:
            n = int(row.metric_values[0].value or 0)
        except (TypeError, ValueError):
            n = 0
        if raw_date:
            ts_ai[raw_date] = n

    sessions_timeseries: List[Dict[str, Any]] = []
    for raw_date in sorted(ts_total.keys() | ts_ai.keys()):
        iso = (
            f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
            if len(raw_date) == 8 and raw_date.isdigit()
            else raw_date
        )
        sessions_timeseries.append(
            {
                "date": iso,
                "total_sessions": ts_total.get(raw_date, 0),
                "ai_sessions": ts_ai.get(raw_date, 0),
            }
        )

    pages_resp = client.run_report(
        RunReportRequest(
            property=prop,
            date_ranges=dr,
            dimensions=[
                Dimension(name="hostName"),
                Dimension(name="pagePath"),
                Dimension(name="pageTitle"),
                Dimension(name="sessionSource"),
            ],
            metrics=[Metric(name="screenPageViews")],
            dimension_filter=ai_filter,
            limit=1000,
        )
    )
    page_hits: List[Tuple[str, str, str, str, int]] = []
    for row in pages_resp.rows or []:
        try:
            views = int(row.metric_values[0].value or 0)
        except (TypeError, ValueError):
            views = 0
        page_hits.append(
            (
                row.dimension_values[0].value or "",
                row.dimension_values[1].value or "",
                row.dimension_values[2].value or "",
                row.dimension_values[3].value or "",
                views,
            )
        )
    top_pages = accumulate_ai_top_pages(page_hits)

    pct = round(100.0 * ai_sessions / total_sessions, 1) if total_sessions else 0.0

    start_d = _parse_ga4_iso_date(start_iso) or date.today()
    end_d = _parse_ga4_iso_date(end_iso) or date.today()
    period_days = max(1, (end_d - start_d).days + 1)

    yoy_start, yoy_end = shift_ga4_date_range_one_year(start_iso, end_iso)
    yoy_total, yoy_ai = _fetch_ga4_session_totals(client, prop, yoy_start, yoy_end, ai_filter)
    yoy_pct = round(100.0 * yoy_ai / yoy_total, 1) if yoy_total else 0.0

    return {
        "total_sessions": total_sessions,
        "ai_sessions": ai_sessions,
        "ai_sessions_pct": pct,
        "top_pages": top_pages,
        "ai_traffic_by_source": ai_traffic_by_source[:15],
        "sessions_timeseries": sessions_timeseries,
        "start_date": start_iso,
        "end_date": end_iso,
        "period_days": period_days,
        "yoy": {
            "start_date": yoy_start,
            "end_date": yoy_end,
            "total_sessions": yoy_total,
            "ai_sessions": yoy_ai,
            "ai_sessions_pct": yoy_pct,
            "total_sessions_delta": total_sessions - yoy_total,
            "ai_sessions_delta": ai_sessions - yoy_ai,
            "ai_sessions_pct_delta": round(pct - yoy_pct, 1),
        },
    }
