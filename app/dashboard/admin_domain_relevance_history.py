"""
Historial de relevancia de dominios como fuentes (admin testing).

Misma métrica que Fuentes: citas del dominio ÷ citas del dominio líder del análisis × 100.
No reconstruye el panel de sources (evita OpenAI / HTML / OOM): lee `raw_responses.sources`.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy.orm import Session

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.analytics import _normalize_provider
from app.dashboard.llm_scan_config import ADMIN_SCAN_PROVIDERS, CLORO_PROVIDERS_BASE, PAUSED_SCAN_PROVIDERS
from app.dashboard.models import RawResponse, Scan, ScanResult
from app.dashboard.source_insights import (
    _host,
    citation_share_pct,
    domain_relevance_vs_leader_pct,
    heuristic_url_category,
    normalize_page_key,
)
from app.setup.models import Brand

TOP_HISTORICAL_DOMAINS = 5
MAX_AVAILABLE_DOMAINS = 25
PROVIDER_ORDER = list(CLORO_PROVIDERS_BASE) + ["perplexity"] + list(PAUSED_SCAN_PROVIDERS) + list(ADMIN_SCAN_PROVIDERS)


def parse_view_providers(raw: Optional[str]) -> Optional[List[str]]:
    if not raw or not str(raw).strip():
        return None
    seen: Set[str] = set()
    out: List[str] = []
    for part in str(raw).split(","):
        p = _normalize_provider(part.strip())
        if not p or p in seen:
            continue
        seen.add(p)
        out.append(p)
    return out or None


def iter_citation_urls(sources: Any) -> Iterable[str]:
    if not isinstance(sources, list):
        return
    for item in sources:
        if not isinstance(item, dict):
            continue
        url = (item.get("url") or "").strip()
        if url:
            yield url


def accumulate_domain_stats(
    urls: Iterable[str],
) -> Tuple[Dict[str, int], Dict[str, Set[str]], int]:
    """Citas por dominio, páginas únicas (host+path) y total de citas."""
    by_domain: Dict[str, int] = defaultdict(int)
    urls_by_domain: Dict[str, Set[str]] = defaultdict(set)
    total = 0
    for url in urls:
        total += 1
        dom = _host(url)
        if not dom:
            continue
        by_domain[dom] += 1
        page_key = normalize_page_key(url)
        if page_key:
            urls_by_domain[dom].add(page_key)
    return dict(by_domain), dict(urls_by_domain), total


def metrics_for_scan(
    by_domain: Dict[str, int],
    urls_by_domain: Dict[str, Set[str]],
    total: int,
    *,
    brand_domain: str = "",
) -> Dict[str, Dict[str, Any]]:
    max_cites = max(by_domain.values()) if by_domain else 0
    out: Dict[str, Dict[str, Any]] = {}
    for dom, cites in by_domain.items():
        pages = urls_by_domain.get(dom) or set()
        out[dom] = {
            "domain": dom,
            "citations": int(cites),
            "url_count": len(pages),
            "domain_relevance_pct": domain_relevance_vs_leader_pct(cites, max_cites),
            "domain_citation_pct": citation_share_pct(cites, total),
            "url_category": heuristic_url_category(f"https://{dom}/", [], brand_domain),
        }
    return out


def top_domains_by_total_citations(
    scan_metrics: Sequence[Dict[str, Dict[str, Any]]],
    k: int = TOP_HISTORICAL_DOMAINS,
) -> List[str]:
    totals: Dict[str, int] = defaultdict(int)
    for metrics in scan_metrics:
        for dom, row in (metrics or {}).items():
            totals[str(dom)] += int((row or {}).get("citations") or 0)
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    return [dom for dom, _ in ranked[: max(0, int(k))]]


def _scan_failed(scan: Scan) -> bool:
    summary = scan.summary if isinstance(scan.summary, dict) else {}
    return bool(summary.get("error"))


def _iso(dt) -> Optional[str]:
    if dt is None:
        return None
    try:
        return dt.isoformat()
    except Exception:
        return None


def _ordered_providers(found: Iterable[str]) -> List[str]:
    uniq = {_normalize_provider(p) for p in found if _normalize_provider(p)}
    ordered = [p for p in PROVIDER_ORDER if p in uniq]
    extra = sorted(uniq - set(ordered))
    return ordered + extra


def build_domain_relevance_history(
    db: Session,
    brand: Brand,
    *,
    max_scans: int = 10,
    view_providers: Optional[Sequence[str]] = None,
    top_n: int = TOP_HISTORICAL_DOMAINS,
    prompt_set: str = "primary",
) -> Dict[str, Any]:
    cap = max(1, min(10, int(max_scans or 10)))
    k = max(1, min(10, int(top_n or TOP_HISTORICAL_DOMAINS)))
    wanted = [_normalize_provider(p) for p in (view_providers or []) if _normalize_provider(p)]
    wanted_set = set(wanted)

    from app.dashboard.prompt_sets import prompt_set_column_equals

    brand_domain = domain_from_brand_url(brand.url or "") or ""
    finished = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand.id,
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, prompt_set),
        )
        .order_by(Scan.finished_at.desc())
        .limit(cap + 8)
        .all()
    )
    skipped_error = 0
    selected: List[Scan] = []
    for scan in finished:
        if _scan_failed(scan):
            skipped_error += 1
            continue
        selected.append(scan)
        if len(selected) >= cap:
            break
    selected.reverse()

    scan_ids = [s.id for s in selected]
    available_providers: List[str] = []
    rows_by_scan: Dict[str, List[str]] = {sid: [] for sid in scan_ids}

    if scan_ids:
        available_providers = _ordered_providers(
            p for (p,) in db.query(ScanResult.provider).filter(ScanResult.scan_id.in_(scan_ids)).distinct().all()
        )
        raw_rows = (
            db.query(RawResponse.sources, ScanResult.scan_id, ScanResult.provider)
            .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
            .filter(ScanResult.scan_id.in_(scan_ids))
            .all()
        )
        for sources, scan_id, provider in raw_rows:
            if wanted_set and _normalize_provider(provider) not in wanted_set:
                continue
            rows_by_scan.setdefault(scan_id, []).extend(iter_citation_urls(sources))

    scan_payloads: List[Dict[str, Any]] = []
    metrics_list: List[Dict[str, Dict[str, Any]]] = []
    for scan in selected:
        urls = rows_by_scan.get(scan.id) or []
        by_domain, urls_by_domain, total = accumulate_domain_stats(urls)
        metrics = metrics_for_scan(by_domain, urls_by_domain, total, brand_domain=brand_domain)
        metrics_list.append(metrics)
        leader_domain = ""
        leader_citations = 0
        if by_domain:
            leader_domain, leader_citations = max(by_domain.items(), key=lambda kv: (kv[1], kv[0]))
        try:
            vis = round(float(scan.visibility_pct), 1) if scan.visibility_pct is not None else None
        except (TypeError, ValueError):
            vis = None
        scan_payloads.append(
            {
                "scan_id": scan.id,
                "started_at": _iso(scan.started_at),
                "finished_at": _iso(scan.finished_at),
                "visibility_pct": vis,
                "fast_scan": bool(scan.fast_scan),
                "total_citations": int(total),
                "leader_domain": leader_domain,
                "leader_citations": int(leader_citations),
                "domains": metrics,
            }
        )

    top_domains = top_domains_by_total_citations(metrics_list, k=k)
    totals: Dict[str, int] = defaultdict(int)
    categories: Dict[str, str] = {}
    for metrics in metrics_list:
        for dom, row in metrics.items():
            totals[dom] += int(row.get("citations") or 0)
            if dom not in categories:
                categories[dom] = str(row.get("url_category") or "other")
    available_domains = [
        {
            "domain": dom,
            "citations_total": cites,
            "url_category": categories.get(dom) or "other",
        }
        for dom, cites in sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_AVAILABLE_DOMAINS]
    ]

    keep = {row["domain"] for row in available_domains}
    for payload in scan_payloads:
        payload["domains"] = {
            dom: row for dom, row in (payload.get("domains") or {}).items() if dom in keep
        }

    return {
        "ok": True,
        "brand_id": brand.id,
        "brand_url": brand.url or "",
        "brand_name": (brand.official_name or "").strip() or (brand.url or ""),
        "max_scans": cap,
        "view_providers": wanted,
        "available_providers": available_providers,
        "scans_read": len(selected),
        "scans_skipped_error": skipped_error,
        "top_domains": top_domains,
        "available_domains": available_domains,
        "scans": scan_payloads,
    }
