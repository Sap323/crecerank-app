"""
Payload y cache persistente de GET /dashboard/sources (fuentes citadas + top acción por prompt).
Se precalienta al terminar un análisis para que /fuentes responda al instante.
"""
from __future__ import annotations

import ctypes
import gc
import hashlib
import json
import logging
import os
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import distinct, func
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.setup.context import list_variation_strings_for_brand_id
from app.setup.models import Brand
from app.dashboard.models import Scan, ScanResult, RawResponse
from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.citation_analysis import (
    citation_stable_key,
    get_or_build_citation_map_for_scan,
    merge_brand_mention,
    sources_panel_cache_fingerprint,
    stored_brand_mention,
)
from app.dashboard.source_actionability import select_top_actionable_sources_for_prompt
from app.dashboard.source_page_fetch import fetch_page_published_at, is_url_not_404, normalize_published_at
from app.dashboard.analytics import _enrich_competitor_domains
from app.dashboard.source_insights import (
    _host,
    build_insights_map_for_prompt,
    citation_counts_global,
    citation_share_pct,
    domain_citation_counts_for_prompt,
    domain_relevance_share_for_prompt,
    domain_relevance_vs_leader_pct,
    page_relevance_within_domain_pct,
    normalize_page_key,
    page_display_primary,
)
from app.setup.ai_logic import get_country_name
from app.database import SessionLocal

logger = logging.getLogger(__name__)

SOURCES_PANEL_LOGIC_VERSION = "sources_panel_v25"

_SOURCES_REBUILD_LOCK = threading.Lock()
_SOURCES_REBUILD_IN_PROGRESS: set[str] = set()

try:
    _LIBC = ctypes.CDLL("libc.so.6")
except Exception:
    _LIBC = None


def _stale_http_sources_rebuilding(has_usable_rows: bool) -> bool:
    """Si hay filas usables, no marcar rebuilding: el front deja de pollar y el rebuild sigue en segundo plano."""
    return not has_usable_rows


def _gc_after_sources_rebuild() -> None:
    try:
        gc.collect()
    except Exception:
        return
    if os.getenv("SCAN_MALLOC_TRIM", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    if _LIBC is None:
        return
    try:
        _LIBC.malloc_trim(0)
    except Exception:
        logger.debug("sources_panel malloc_trim omitido", exc_info=True)


def _usable_stale_sources_payload(sac: Any) -> Optional[Tuple[List[Any], List[Any]]]:
    """Listas guardadas en caché con al menos un ítem (fuentes o bloques por prompt)."""
    if not isinstance(sac, dict):
        return None
    src = sac.get("sources")
    bp = sac.get("by_prompt")
    src_list = src if isinstance(src, list) else []
    bp_list = bp if isinstance(bp, list) else []
    if len(src_list) == 0 and len(bp_list) == 0:
        return None
    return (list(src_list), list(bp_list))


def _schedule_sources_panel_rebuild(scan_id: str) -> None:
    sid = (scan_id or "").strip()
    if not sid:
        return
    with _SOURCES_REBUILD_LOCK:
        if sid in _SOURCES_REBUILD_IN_PROGRESS:
            return
        _SOURCES_REBUILD_IN_PROGRESS.add(sid)

    def _run() -> None:
        db = SessionLocal()
        try:
            scan = db.query(Scan).filter(Scan.id == sid).first()
            if not scan:
                return
            brand = (
                db.query(Brand)
                .options(joinedload(Brand.variations))
                .filter(Brand.id == scan.brand_id)
                .first()
            )
            if not brand:
                return
            load_or_build_sources_panel(db, brand, scan, http_stale_fast_path=False)
        except Exception:
            logger.exception("sources panel background rebuild falló scan_id=%s", sid)
        finally:
            try:
                db.close()
            except Exception:
                pass
            _gc_after_sources_rebuild()
            with _SOURCES_REBUILD_LOCK:
                _SOURCES_REBUILD_IN_PROGRESS.discard(sid)

    threading.Thread(
        target=_run,
        daemon=True,
        name=f"sources-rebuild-{sid[:8]}",
    ).start()


try:
    _SOURCES_PROMPT_WORKERS = max(1, min(8, int(os.getenv("SOURCES_PROMPT_WORKERS", "4") or "4")))
except (TypeError, ValueError):
    _SOURCES_PROMPT_WORKERS = 4

try:
    _SOURCES_DATE_WORKERS = max(1, min(12, int(os.getenv("SOURCES_DATE_WORKERS", "3") or "3")))
except (TypeError, ValueError):
    _SOURCES_DATE_WORKERS = 3

_SOURCE_PUBLICATION_DATE_KEYS = (
    "published_at",
    "publishedAt",
    "datePublished",
    "published_date",
    "publish_date",
    "publication_date",
)


def _source_explicit_published_at(source: Any) -> Optional[str]:
    if not isinstance(source, dict):
        return None
    for key in _SOURCE_PUBLICATION_DATE_KEYS:
        normalized = normalize_published_at(source.get(key))
        if normalized:
            return normalized
    return None


def _scan_raw_response_count(db: Session, scan: Scan) -> int:
    return int(
        db.query(func.count(RawResponse.id))
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan.id)
        .scalar()
        or 0
    )


def compute_sources_cache_token(db: Session, scan: Scan, brand: Brand) -> str:
    """
    Token barato para GET /sources: invalida solo si cambió el corpus del scan o contexto de marca.
    Evita cargar todos los RawResponse en cada request cuando la caché JSONB sigue vigente.
    """
    n_raw = _scan_raw_response_count(db, scan)
    n_prompts = (
        db.query(func.count(distinct(ScanResult.prompt_id)))
        .filter(ScanResult.scan_id == scan.id)
        .scalar()
    ) or 0
    vars_part = "|".join(
        sorted((v or "").strip().lower() for v in list_variation_strings_for_brand_id(db, brand.id) if (v or "").strip())
    )
    brand_dom = (domain_from_brand_url(brand.url or "") or "").strip().lower()
    if not scan.finished_at:
        return (
            f"pending:{scan.id}:{int(n_raw)}:{int(n_prompts)}|"
            f"{(brand.country_iso or '').strip().upper()}|{brand_dom}|{vars_part}|{SOURCES_PANEL_LOGIC_VERSION}"
        )
    finished = scan.finished_at.isoformat()
    raw = (
        f"{scan.id}|{finished}|{int(n_raw)}|{int(n_prompts)}|"
        f"{(brand.country_iso or '').strip().upper()}|{brand_dom}|{vars_part}|{SOURCES_PANEL_LOGIC_VERSION}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _sac_brand_mentions_pending(sac: Any) -> bool:
    if not isinstance(sac, dict):
        return False
    if sac.get("brand_mentions_pending") is True:
        return True
    if sac.get("enrichment_complete") is False:
        return True
    return False


def _panel_response(
    scan_id: str,
    sources: List[Any],
    by_prompt: List[Any],
    *,
    sources_rebuilding: bool,
    cache_token: Optional[str] = None,
    provider_source_urls: Optional[Dict[str, List[str]]] = None,
    brand_mentions_pending: bool = False,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "scan_id": scan_id,
        "sources": sources,
        "by_prompt": by_prompt,
        "sources_rebuilding": sources_rebuilding,
        "brand_mentions_pending": bool(brand_mentions_pending),
    }
    if cache_token:
        out["cache_token"] = cache_token
    if isinstance(provider_source_urls, dict):
        out["provider_source_urls"] = provider_source_urls
    return out


def _try_cached_sources_panel(
    db: Session,
    scan: Scan,
    brand: Brand,
    *,
    http_stale_fast_path: bool,
    accept_incomplete: bool = True,
) -> Optional[Dict[str, Any]]:
    """Respuesta instantánea desde JSONB si el token de invalidación coincide."""
    token = compute_sources_cache_token(db, scan, brand)
    sac = getattr(scan, "sources_analysis_cache", None)
    if not isinstance(sac, dict):
        return None
    stored_token = sac.get("cache_token")
    if stored_token != token:
        stale = _usable_stale_sources_payload(sac)
        if stale is not None and scan.finished_at and not stored_token:
            sources_stale, by_stale = stale
            sac["cache_token"] = token
            flag_modified(scan, "sources_analysis_cache")
            db.add(scan)
            try:
                db.commit()
            except Exception:
                logger.exception("sources_panel upgrade cache_token scan=%s", scan.id[:8])
            pending = _sac_brand_mentions_pending(sac)
            if pending:
                _schedule_sources_panel_rebuild(scan.id)
            return _panel_response(
                scan.id,
                sources_stale,
                by_stale,
                sources_rebuilding=False,
                cache_token=token,
                provider_source_urls=_provider_source_urls_from_sac(sac),
                brand_mentions_pending=pending,
            )
        if http_stale_fast_path:
            if stale is not None:
                sources_stale, by_stale = stale
                _schedule_sources_panel_rebuild(scan.id)
                return _panel_response(
                    scan.id,
                    sources_stale,
                    by_stale,
                    sources_rebuilding=_stale_http_sources_rebuilding(True),
                    cache_token=stored_token,
                    provider_source_urls=_provider_source_urls_from_sac(sac),
                    brand_mentions_pending=_sac_brand_mentions_pending(sac),
                )
            if _scan_raw_response_count(db, scan) > 0:
                return None
            _schedule_sources_panel_rebuild(scan.id)
            return _panel_response(scan.id, [], [], sources_rebuilding=True, cache_token=token)
        return None
    stale = _usable_stale_sources_payload(sac)
    if stale is None:
        # Caché vacía con respuestas ya persistidas: hay que armar el listado, no devolver “sin fuentes”.
        if _scan_raw_response_count(db, scan) > 0:
            return None
        if not scan.finished_at:
            return _panel_response(
                scan.id,
                [],
                [],
                sources_rebuilding=True,
                cache_token=token,
                brand_mentions_pending=True,
            )
        return None
    pending = _sac_brand_mentions_pending(sac)
    if pending and not accept_incomplete:
        return None
    if pending:
        _schedule_sources_panel_rebuild(scan.id)
    sources_stale, by_stale = stale
    return _panel_response(
        scan.id,
        sources_stale,
        by_stale,
        sources_rebuilding=False,
        cache_token=token,
        provider_source_urls=_provider_source_urls_from_sac(sac),
        brand_mentions_pending=pending,
    )


def _stable_hash(payload: Any) -> str:
    try:
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        raw = str(payload)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _provider_source_urls_from_sac(sac: Optional[dict]) -> Optional[Dict[str, List[str]]]:
    if not isinstance(sac, dict):
        return None
    raw = sac.get("provider_source_urls")
    return raw if isinstance(raw, dict) else None


def _build_provider_source_urls(raw_rows: list) -> Dict[str, List[str]]:
    from app.dashboard.analytics import _normalize_provider

    provider_source_urls: dict[str, set[str]] = defaultdict(set)
    for r in raw_rows:
        sr = getattr(r, "scan_result", None)
        if sr is None:
            continue
        prov = _normalize_provider(getattr(sr, "provider", "") or "")
        if not prov:
            continue
        src_list = r.sources if isinstance(r.sources, list) else []
        for s in src_list:
            if not isinstance(s, dict):
                continue
            url = (s.get("url") or "").strip().lower().rstrip("/")
            if url:
                provider_source_urls[prov].add(url)
    return {k: sorted(v) for k, v in provider_source_urls.items()}


def load_or_build_sources_panel(
    db: Session,
    brand: Brand,
    scan: Scan,
    *,
    http_stale_fast_path: bool = False,
    list_only: bool = False,
) -> Dict[str, Any]:
    """
    Devuelve el mismo JSON que GET /dashboard/sources.
    Usa scan.sources_analysis_cache si la huella coincide; si no, recalcula, persiste y hace commit.

    Con http_stale_fast_path=True (solo HTTP): si la huella no coincide pero hay caché previa,
    devuelve esa caché al instante (rebuilding solo si está vacía) y reconstruye en un hilo en segundo plano.
    Si no hay caché, arma solo el listado (list_only) y deja el análisis de menciones de marca en segundo plano.

    Con list_only=True: arma y muestra las URLs citadas sin esperar OpenAI/HTTP de “¿la marca aparece?”.
    Eso queda en segundo plano (brand_mentions_pending).
    """
    t0 = time.monotonic()
    db.refresh(scan)

    cached_fast = _try_cached_sources_panel(
        db,
        scan,
        brand,
        http_stale_fast_path=http_stale_fast_path,
        accept_incomplete=http_stale_fast_path or list_only,
    )
    if cached_fast is not None:
        logger.info(
            "sources_panel scan=%s cache_hit_fast elapsed_ms=%s rebuilding=%s mentions_pending=%s",
            scan.id[:8],
            int((time.monotonic() - t0) * 1000),
            cached_fast.get("sources_rebuilding"),
            cached_fast.get("brand_mentions_pending"),
        )
        return cached_fast

    # GET /sources no debe esperar HTTP/OpenAI de menciones: lista primero, enrich en hilo.
    if http_stale_fast_path:
        list_only = True

    cache_token = compute_sources_cache_token(db, scan, brand)
    raw = (
        db.query(RawResponse)
        .join(ScanResult, RawResponse.scan_result_id == ScanResult.id)
        .filter(ScanResult.scan_id == scan.id)
        .all()
    )
    variations = list_variation_strings_for_brand_id(db, brand.id)
    scan_country_iso = (brand.country_iso or "").strip()
    scan_country_name = get_country_name(scan_country_iso) if scan_country_iso else ""
    brand_dom = domain_from_brand_url(brand.url or "")

    agg: dict = {}
    for r in raw:
        excerpt = (r.response_text or "").strip()[:700]
        src_list = r.sources if isinstance(r.sources, list) else []
        for s in src_list:
            if not isinstance(s, dict):
                continue
            url, label = s.get("url"), s.get("label")
            sk = citation_stable_key(url, label)
            if sk == "|":
                continue
            if url and not list_only and not is_url_not_404(url):
                continue
            desc = (s.get("description") or "").strip()
            published_at = _source_explicit_published_at(s)
            if sk not in agg:
                agg[sk] = {
                    "stable_key": sk,
                    "url": url or "",
                    "label": label or "",
                    "description": desc,
                    "excerpt": excerpt,
                    "published_at": published_at,
                }
            else:
                if len(desc) > len(agg[sk]["description"]):
                    agg[sk]["description"] = desc
                if not agg[sk]["url"] and url:
                    agg[sk]["url"] = url
                if not agg[sk]["label"] and label:
                    agg[sk]["label"] = label
                if len(excerpt) > len(agg[sk]["excerpt"]):
                    agg[sk]["excerpt"] = excerpt
                if not agg[sk].get("published_at") and published_at:
                    agg[sk]["published_at"] = published_at

    prompt_ids_in_scan = sorted({r.scan_result.prompt_id for r in raw if r.scan_result})
    cache_fp = sources_panel_cache_fingerprint(
        source_stable_keys=sorted(agg.keys()),
        country_iso=scan_country_iso,
        brand_domain=brand_dom,
        variations=variations,
        scan_summary=scan.summary,
        prompt_ids_in_scan=prompt_ids_in_scan,
        logic_version=SOURCES_PANEL_LOGIC_VERSION,
    )
    sac = getattr(scan, "sources_analysis_cache", None)
    if isinstance(sac, dict) and sac.get("fingerprint") == cache_fp:
        pending = _sac_brand_mentions_pending(sac)
        src_cached = sac.get("sources") if isinstance(sac.get("sources"), list) else []
        bp_cached = sac.get("by_prompt") if isinstance(sac.get("by_prompt"), list) else []
        if not src_cached and not bp_cached and not scan.finished_at:
            pending = True
        if pending and not list_only and not http_stale_fast_path:
            pass
        else:
            if pending:
                _schedule_sources_panel_rebuild(scan.id)
            return _panel_response(
                scan.id,
                src_cached,
                bp_cached,
                sources_rebuilding=bool(pending and not src_cached and not bp_cached),
                cache_token=cache_token,
                provider_source_urls=_provider_source_urls_from_sac(sac),
                brand_mentions_pending=pending,
            )

    provider_source_urls = _build_provider_source_urls(raw)

    unique_items = list(agg.values())
    if list_only and not unique_items and not scan.finished_at:
        logger.info("sources_panel scan=%s stage=list_only empty while scan running", scan.id[:8])
        return _panel_response(
            scan.id,
            [],
            [],
            sources_rebuilding=True,
            cache_token=cache_token,
            brand_mentions_pending=True,
        )
    published_by_sk: Dict[str, Any] = {
        item["stable_key"]: item.get("published_at")
        for item in unique_items
        if item.get("published_at")
    }
    citation_map: Dict[str, bool] = {}
    if list_only:
        logger.info(
            "sources_panel scan=%s stage=list_only skip_dates_and_citation sources=%s",
            scan.id[:8],
            len(unique_items),
        )
    else:
        missing_dates = [
            item for item in unique_items if not item.get("published_at") and (item.get("url") or "").strip()
        ]
        if missing_dates:
            date_workers = min(_SOURCES_DATE_WORKERS, len(missing_dates))
            with ThreadPoolExecutor(max_workers=date_workers) as executor:
                futures = {
                    executor.submit(fetch_page_published_at, (item.get("url") or "").strip()): item
                    for item in missing_dates
                }
                for future in as_completed(futures):
                    item = futures[future]
                    try:
                        published_at = future.result()
                    except Exception:
                        logger.exception(
                            "source publication date failed scan=%s url=%s",
                            scan.id[:8],
                            (item.get("url") or "")[:120],
                        )
                        continue
                    if published_at:
                        item["published_at"] = published_at
        published_by_sk = {
            item["stable_key"]: item.get("published_at")
            for item in unique_items
            if item.get("published_at")
        }
        t_before_citation = time.monotonic()
        citation_map = get_or_build_citation_map_for_scan(
            db, scan, variations, unique_items, brand.url or ""
        )
        logger.info(
            "sources_panel scan=%s stage=citation_map elapsed_ms=%s",
            scan.id[:8],
            int((time.monotonic() - t_before_citation) * 1000),
        )

    by_prompt_sources = defaultdict(lambda: {"seen": {}, "no_mention_sources": []})
    for r in raw:
        sr = r.scan_result
        pid = sr.prompt_id
        src_list2 = r.sources if isinstance(r.sources, list) else []
        for s in src_list2:
            if not isinstance(s, dict):
                continue
            url, label = s.get("url"), s.get("label")
            tuple_key = (url, label)
            sk = citation_stable_key(url, label)
            mentions_src = stored_brand_mention(citation_map.get(sk)) if sk in citation_map else None
            entry = by_prompt_sources[pid]["seen"]
            if tuple_key not in entry:
                entry[tuple_key] = {
                    "url": s.get("url"),
                    "label": s.get("label"),
                    "description": s.get("description"),
                    "published_at": _source_explicit_published_at(s),
                    "mentions_brand": mentions_src,
                }
            else:
                entry[tuple_key]["mentions_brand"] = merge_brand_mention(
                    entry[tuple_key]["mentions_brand"], mentions_src
                )
            if not sr.brand_mentioned and (s.get("url") or s.get("label")):
                by_prompt_sources[pid]["no_mention_sources"].append(
                    (s.get("url"), s.get("label"), s.get("description"))
                )

    comp_rows = []
    if isinstance(scan.summary, dict) and isinstance(scan.summary.get("competitors"), list):
        comp_rows = [{**r} for r in scan.summary["competitors"] if isinstance(r, dict)]
    if comp_rows and not list_only:
        _enrich_competitor_domains(db, scan.id, comp_rows, brand.url or "")
    comp_domains_for_action: list[str] = []
    for r in comp_rows:
        d = (r.get("domain") or "").strip().lower().replace("www.", "").split("/")[0]
        if d and d not in comp_domains_for_action:
            comp_domains_for_action.append(d)

    excerpt_by_sk = {it["stable_key"]: (it.get("excerpt") or "") for it in unique_items}

    rel_by_prompt: Dict[str, Dict[str, float]] = {
        pid: domain_relevance_share_for_prompt(raw, pid) for pid in prompt_ids_in_scan
    }
    total_prompts_global = len(prompt_ids_in_scan)
    global_by_page, global_by_domain, global_citations_total = citation_counts_global(raw)
    max_domain_cites = max(global_by_domain.values()) if global_by_domain else 0
    prev_prompt_cache = sac.get("by_prompt_cache") if isinstance(sac, dict) else None
    prev_prompt_cache = prev_prompt_cache if isinstance(prev_prompt_cache, dict) else {}
    if list_only:
        prev_prompt_cache = {}

    prompts_sorted = sorted(brand.analysis_prompts, key=lambda p: p.order)
    by_prompt_map: Dict[str, Dict[str, Any]] = {}
    next_prompt_cache: Dict[str, Dict[str, Any]] = {}
    prompt_miss_work: List[Tuple[str, Dict[str, Any]]] = []

    def _build_prompt_base(prompt) -> Dict[str, Any]:
        pid = prompt.id
        data = by_prompt_sources.get(pid, {"seen": {}, "no_mention_sources": []})
        sources_list = list(data["seen"].values())
        rel_map = rel_by_prompt.get(pid, {})
        counts_by_dom, total_cites_prompt = domain_citation_counts_for_prompt(raw, pid)
        insight_items: list[dict] = []
        for s in sources_list:
            sk = citation_stable_key(s.get("url"), s.get("label"))
            url = (s.get("url") or "").strip()
            pk = normalize_page_key(url)
            dom_h = _host(url)
            s["stable_key"] = sk
            s["page_key"] = pk
            s["page_display"] = page_display_primary(url)
            ex = excerpt_by_sk.get(sk, "")
            s["excerpt"] = ex
            s["published_at"] = s.get("published_at") or published_by_sk.get(sk)
            s["relevance_score"] = float(rel_map.get(dom_h, 0.0) or 0.0)
            cd = int(counts_by_dom.get(dom_h, 0))
            unique_dom_n = len(counts_by_dom)
            page_cites = int(global_by_page.get(pk, 0)) if pk else 0
            domain_cites_global = int(global_by_domain.get(dom_h, 0)) if dom_h else 0
            s["relevance_meta"] = {
                "citations_domain": cd,
                "citations_total": int(total_cites_prompt),
                "unique_domains_cited": unique_dom_n,
                "citations_total_scan": int(global_citations_total),
                "citations_domain_scan": domain_cites_global,
                "citations_url_scan": page_cites,
                "domain_citation_pct": citation_share_pct(domain_cites_global, global_citations_total),
                "domain_relevance_pct": domain_relevance_vs_leader_pct(
                    domain_cites_global, max_domain_cites
                ),
            }
            insight_items.append(
                {
                    "stable_key": sk,
                    "url": url,
                    "label": s.get("label") or "",
                    "description": s.get("description") or "",
                    "excerpt": ex,
                }
            )
        counts = defaultdict(int)
        for url, label, _desc in data["no_mention_sources"]:
            counts[(url, label)] = counts[(url, label)] + 1
        action_candidates = []
        for (url, label), cnt in counts.items():
            rec = data["seen"].get((url, label), {})
            if not rec or not (url or label):
                continue
            action_candidates.append(
                {
                    "stable_key": citation_stable_key(url, label),
                    "url": rec.get("url") or "",
                    "label": rec.get("label") or "",
                    "description": (rec.get("description") or "")[:500],
                    "_count": cnt,
                }
            )
        action_candidates.sort(key=lambda x: -int(x.get("_count") or 0))

        fp_payload = {
            "prompt_id": pid,
            "prompt_text": (prompt.text or "").strip(),
            "brand_url": (brand.url or "").strip(),
            "variations": sorted(variations),
            "country_iso": scan_country_iso,
            "country_name": scan_country_name,
            "competitor_domains": comp_domains_for_action,
            "sources_base": [
                {
                    "stable_key": s.get("stable_key") or "",
                    "url": s.get("url") or "",
                    "label": s.get("label") or "",
                    "description": s.get("description") or "",
                    "published_at": s.get("published_at"),
                    "mentions_brand": stored_brand_mention(s.get("mentions_brand")),
                    "excerpt": s.get("excerpt") or "",
                    "relevance_score": float(s.get("relevance_score") or 0.0),
                    "relevance_meta": s.get("relevance_meta") or {},
                }
                for s in sources_list
            ],
            "action_candidates": [
                {
                    "stable_key": c.get("stable_key") or "",
                    "url": c.get("url") or "",
                    "label": c.get("label") or "",
                    "description": c.get("description") or "",
                    "_count": int(c.get("_count") or 0),
                }
                for c in action_candidates[:28]
            ],
        }
        prompt_fp = _stable_hash(fp_payload)
        cached_prompt = prev_prompt_cache.get(pid)
        if isinstance(cached_prompt, dict) and cached_prompt.get("fingerprint") == prompt_fp:
            block_cached = cached_prompt.get("block")
            if isinstance(block_cached, dict):
                by_prompt_map[pid] = block_cached
                next_prompt_cache[pid] = {"fingerprint": prompt_fp, "block": block_cached}
                return {"hit": True}

        return {
            "hit": False,
            "prompt_id": pid,
            "prompt_text": prompt.text,
            "sources_list": sources_list,
            "insight_items": insight_items,
            "action_candidates": action_candidates,
            "fingerprint": prompt_fp,
        }

    def _compute_prompt_block(work: Dict[str, Any]) -> Dict[str, Any]:
        insights_map = build_insights_map_for_prompt(
            (work.get("prompt_text") or "").strip(),
            brand.url or "",
            comp_domains_for_action,
            work["insight_items"],
        )
        for s in work["sources_list"]:
            ins = insights_map.get(s.get("stable_key") or "") or {}
            s["url_category"] = str(ins.get("url_category") or "other")[:32]
        top_3_action = select_top_actionable_sources_for_prompt(
            brand_url=brand.url or "",
            brand_variations=variations,
            candidates=work["action_candidates"][:28],
            limit=3,
            market_country_iso=scan_country_iso,
            market_country_name=scan_country_name,
            competitor_domains=comp_domains_for_action or None,
        )
        return {
            "prompt_id": work["prompt_id"],
            "prompt_text": work["prompt_text"],
            "sources": work["sources_list"],
            "top_3_action": top_3_action,
        }

    for prompt in prompts_sorted:
        base = _build_prompt_base(prompt)
        if not base.get("hit"):
            prompt_miss_work.append((prompt.id, base))

    t_before_prompt_work = time.monotonic()
    if list_only:
        for pid, work in prompt_miss_work:
            sources_list = work.get("sources_list") or []
            for s in sources_list:
                if isinstance(s, dict) and not s.get("url_category"):
                    s["url_category"] = "other"
            block = {
                "prompt_id": pid,
                "prompt_text": work.get("prompt_text") or "",
                "sources": sources_list,
                "top_3_action": [],
            }
            by_prompt_map[pid] = block
        logger.info(
            "sources_panel scan=%s stage=prompt_blocks list_only prompts=%s",
            scan.id[:8],
            len(prompt_miss_work),
        )
    elif prompt_miss_work:
        workers = min(_SOURCES_PROMPT_WORKERS, len(prompt_miss_work))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_compute_prompt_block, w): (pid, w) for pid, w in prompt_miss_work}
            for fut in as_completed(futs):
                pid, work = futs[fut]
                try:
                    block = fut.result()
                except Exception:
                    logger.exception("sources_panel prompt block failed scan=%s prompt=%s", scan.id[:8], pid[:8])
                    block = {
                        "prompt_id": pid,
                        "prompt_text": work.get("prompt_text") or "",
                        "sources": work.get("sources_list") or [],
                        "top_3_action": [],
                    }
                by_prompt_map[pid] = block
                next_prompt_cache[pid] = {"fingerprint": work["fingerprint"], "block": block}
        logger.info(
            "sources_panel scan=%s stage=prompt_blocks elapsed_ms=%s prompts=%s cache_hits=%s cache_miss=%s",
            scan.id[:8],
            int((time.monotonic() - t_before_prompt_work) * 1000),
            len(prompt_ids_in_scan),
            max(0, len(prompt_ids_in_scan) - len(prompt_miss_work)),
            len(prompt_miss_work),
        )
    else:
        logger.info(
            "sources_panel scan=%s stage=prompt_blocks elapsed_ms=%s prompts=%s cache_hits=%s cache_miss=%s",
            scan.id[:8],
            int((time.monotonic() - t_before_prompt_work) * 1000),
            len(prompt_ids_in_scan),
            max(0, len(prompt_ids_in_scan) - len(prompt_miss_work)),
            len(prompt_miss_work),
        )

    by_prompt_list = [by_prompt_map[p.id] for p in prompts_sorted if p.id in by_prompt_map]

    # Fuentes globales: agregación sobre todos los prompts del scan (separado del detalle por prompt).
    seen_flat: Dict[Tuple[Any, Any], Dict[str, Any]] = {}
    for block in by_prompt_list:
        for s in (block.get("sources") or []):
            if not isinstance(s, dict):
                continue
            key = (s.get("url"), s.get("label"))
            sk = citation_stable_key(s.get("url"), s.get("label"))
            mb = (
                stored_brand_mention(citation_map.get(sk))
                if sk in citation_map
                else stored_brand_mention(s.get("mentions_brand"))
            )
            if key not in seen_flat:
                seen_flat[key] = {**s, "mentions_brand": mb}
            else:
                prev = seen_flat[key]
                prev["mentions_brand"] = merge_brand_mention(prev["mentions_brand"], mb)
                if len((s.get("description") or "")) > len((prev.get("description") or "")):
                    prev["description"] = s.get("description")
                if not (prev.get("url") or "").strip() and (s.get("url") or "").strip():
                    prev["url"] = s.get("url")
                if not (prev.get("label") or "").strip() and (s.get("label") or "").strip():
                    prev["label"] = s.get("label")

    for _key, rec in seen_flat.items():
        dom = _host(rec.get("url") or "")
        pk = normalize_page_key((rec.get("url") or "").strip())
        page_cites = int(global_by_page.get(pk, 0)) if pk else 0
        domain_cites = int(global_by_domain.get(dom, 0)) if dom else 0
        rec["relevance_score"] = page_relevance_within_domain_pct(page_cites, domain_cites)
        rec["relevance_meta"] = {
            "prompts_in_scan": total_prompts_global,
            "citations_total_scan": int(global_citations_total),
            "citations_url": page_cites,
            "citations_domain_scan": domain_cites,
            "domain_citation_pct": citation_share_pct(domain_cites, global_citations_total),
            "domain_relevance_pct": domain_relevance_vs_leader_pct(domain_cites, max_domain_cites),
            "page_relevance_within_domain_pct": rec["relevance_score"],
        }

    mentions_pending = bool(list_only) and len(unique_items) > 0
    payload = _panel_response(
        scan.id,
        list(seen_flat.values()),
        by_prompt_list,
        sources_rebuilding=False,
        cache_token=cache_token,
        provider_source_urls=provider_source_urls,
        brand_mentions_pending=mentions_pending,
    )
    prev_src = sac.get("sources") if isinstance(sac, dict) and isinstance(sac.get("sources"), list) else []
    if list_only and len(prev_src) > len(payload["sources"]):
        logger.info(
            "sources_panel scan=%s skip list_only downgrade cached=%s new=%s",
            scan.id[:8],
            len(prev_src),
            len(payload["sources"]),
        )
        pending_prev = _sac_brand_mentions_pending(sac)
        if pending_prev:
            _schedule_sources_panel_rebuild(scan.id)
        return _panel_response(
            scan.id,
            prev_src,
            sac.get("by_prompt") if isinstance(sac.get("by_prompt"), list) else [],
            sources_rebuilding=False,
            cache_token=cache_token,
            provider_source_urls=_provider_source_urls_from_sac(sac),
            brand_mentions_pending=pending_prev,
        )
    scan.sources_analysis_cache = {
        "fingerprint": cache_fp,
        "cache_token": cache_token,
        "sources": payload["sources"],
        "by_prompt": payload["by_prompt"],
        # list_only no guarda bloques por prompt: el enrich no debe reutilizar fingerprints incompletos.
        "by_prompt_cache": {} if mentions_pending else next_prompt_cache,
        "provider_source_urls": provider_source_urls,
        "brand_mentions_pending": mentions_pending,
        "enrichment_complete": not mentions_pending,
    }
    flag_modified(scan, "sources_analysis_cache")
    db.add(scan)
    db.commit()
    if mentions_pending:
        _schedule_sources_panel_rebuild(scan.id)
    logger.info(
        "sources_panel scan=%s stage=total elapsed_ms=%s sources=%s prompts=%s list_only=%s mentions_pending=%s",
        scan.id[:8],
        int((time.monotonic() - t0) * 1000),
        len(payload["sources"]),
        len(payload["by_prompt"]),
        list_only,
        mentions_pending,
    )
    return payload
