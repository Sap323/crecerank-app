"""Admin testing: backlinks compartidos, sitemaps, lectura Jev y listados."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

import httpx
from sqlalchemy import inspect
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard import dataforseo_client as dfs
from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    domain_from_brand_url,
    fetch_current_domain_rating,
)
from app.dashboard.competitor_intel_logic import (
    apply_authority,
    category_for_brand,
    cluster_keywords,
    common_content_types,
    count_content_types,
    coverage_blob,
    host_of,
    interpret_jev,
    jev_questions,
    jev_state,
    page_signals,
    readable_text,
    reconcile_gap,
    listicle_queries,
    listing_targets,
    load_competitor_sitemap,
    long_tail_gaps,
    outreach_email,
    phrase_from_url,
    repeated_phrases,
    select_top_competitors,
    shared_referring_domains,
    suggestion_seeds,
)
from app.dashboard.models import CompetitorIntelRun, ContentGapKeyword, ContentGapRun, ContentGapSerpAnalysis, Scan
from app.dashboard.scan_api_costs import pricing_config
from app.setup.models import Brand

logger = logging.getLogger(__name__)

STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUS_STOPPED = "stopped"
RUNNING = frozenset({STATUS_RUNNING})

_MAX_RUNS = 15
_REF_LIMIT = 120
_SITEMAP_XML_CHARS = 25_000_000
_DR_CALLS = 20
_GAP_KEYWORDS = 5
_PAGES_PER_KEYWORD = 4
_MIN_PAGE_CHARS = 250

_thread_guard = threading.Lock()
_active_run_ids: Set[str] = set()
_cancel_ids: Set[str] = set()


class _Cancelled(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _ahrefs_usd(units: float) -> float:
    cfg = pricing_config()
    credits = float(cfg.get("ahrefs_plan_credits") or 0) or 1.0
    plan = float(cfg.get("ahrefs_plan_usd") or 0)
    return round((plan / credits) * max(0.0, float(units or 0)), 6)


def empty_cost() -> Dict[str, Any]:
    return {"dfseo_usd": 0.0, "ahrefs_units": 0.0, "ahrefs_usd_est": 0.0, "jev_calls": 0}


def empty_result(category: str) -> Dict[str, Any]:
    return {
        "category": category,
        "competitors": [],
        "shared_backlinks": [],
        "sitemap": {"sites": [], "common_types": [], "clusters": [], "long_tail_gaps": []},
        "content_gap_reads": [],
        "listings": [],
        "warnings": [],
    }


def _require_run(db: Session, run_id: str) -> CompetitorIntelRun:
    run = db.query(CompetitorIntelRun).filter(CompetitorIntelRun.id == run_id).first()
    if not run:
        raise ValueError("Corrida no encontrada")
    return run


def providers_status() -> Dict[str, bool]:
    from app.dashboard import jev_client

    return {
        "dataforseo": dfs.configured(),
        "ahrefs": ahrefs_api_configured(),
        "jev": jev_client.configured(),
    }


def serialize_run(run: CompetitorIntelRun, brand: Optional[Brand] = None) -> Dict[str, Any]:
    return {
        "id": run.id,
        "brand_id": run.brand_id,
        "brand_label": (
            (getattr(brand, "official_name", None) or getattr(brand, "url", None) or "") if brand else ""
        ),
        "country_iso": run.country_iso,
        "category": run.category or "",
        "status": run.status,
        "running": run.status in RUNNING,
        "error_message": run.error_message,
        "progress": run.progress or {},
        "result": run.result or empty_result(run.category or ""),
        "cost_summary": run.cost_summary or empty_cost(),
        "providers": providers_status(),
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
    }


def _save(
    db: Session,
    run: CompetitorIntelRun,
    result: Dict[str, Any],
    *,
    progress: Optional[Dict[str, Any]] = None,
) -> None:
    """Reasigna el JSON antes de flag_modified.

    El commit anterior expira los atributos. flag_modified sobre uno vencido
    tira "it's not present in the object state".
    """
    run.result = result
    flag_modified(run, "result")
    if progress is not None:
        run.progress = progress
        flag_modified(run, "progress")
    loaded = inspect(run).dict
    if isinstance(loaded.get("cost_summary"), dict):
        flag_modified(run, "cost_summary")
    run.updated_at = _now()
    db.commit()


def _warn(result: Dict[str, Any], message: str) -> None:
    warnings = result.setdefault("warnings", [])
    if message and message not in warnings:
        warnings.append(message[:400])


def _raise_if_cancelled(run_id: str) -> None:
    with _thread_guard:
        if run_id in _cancel_ids:
            raise _Cancelled()


def _latest_competitors(db: Session, brand_id: str) -> List[Dict[str, Any]]:
    scans = (
        db.query(Scan)
        .filter(Scan.brand_id == brand_id, Scan.finished_at.isnot(None))
        .order_by(Scan.finished_at.desc())
        .limit(6)
        .all()
    )
    for scan in scans:
        summary = scan.summary if isinstance(scan.summary, dict) else {}
        rows = summary.get("competitors")
        if isinstance(rows, list) and rows:
            return [r for r in rows if isinstance(r, dict)]
    return []


def _fetch_html(url: str) -> str:
    try:
        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            response = client.get(url, headers={"User-Agent": "CreceRankCompetitorIntel/1.0"})
        if response.status_code != 200:
            return ""
        ctype = (response.headers.get("content-type") or "").lower()
        if "html" not in ctype and "text" not in ctype and ctype:
            return ""
        return (response.text or "")[:200_000]
    except Exception:
        logger.info("competitor-intel html fetch failed %s", url[:120])
        return ""


def _add_cost(run: CompetitorIntelRun, *, dfseo: float = 0, ahrefs_calls: int = 0, jev: int = 0) -> None:
    cost = dict(empty_cost())
    if isinstance(run.cost_summary, dict):
        cost.update(run.cost_summary)
    cost["dfseo_usd"] = round(float(cost.get("dfseo_usd") or 0) + float(dfseo or 0), 6)
    units = float(cost.get("ahrefs_units") or 0) + ahrefs_calls * float(
        pricing_config().get("ahrefs_credits_per_request") or 50
    )
    cost["ahrefs_units"] = round(units, 4)
    cost["ahrefs_usd_est"] = _ahrefs_usd(units)
    cost["jev_calls"] = int(cost.get("jev_calls") or 0) + int(jev or 0)
    run.cost_summary = cost


def _section_backlinks(
    run: CompetitorIntelRun,
    result: Dict[str, Any],
    competitors: List[Dict[str, Any]],
    brand_domain: str,
) -> None:
    if len(competitors) < 2:
        _warn(result, "Hacen falta al menos 2 competidores con dominio para ver backlinks repetidos.")
        return
    if not dfs.configured():
        _warn(result, "DataForSEO no está configurado: no pudimos leer backlinks.")
        return
    per: Dict[str, List[Any]] = {}
    for comp in competitors:
        _raise_if_cancelled(run.id)
        payload = dfs.fetch_one_backlink_per_domain(comp["domain"], limit=_REF_LIMIT)
        _add_cost(run, dfseo=float(payload.get("cost_usd") or 0))
        per[comp["domain"]] = payload.get("items") or []
    shared = shared_referring_domains(per, competitors, brand_domain)
    ranks_payload = dfs.fetch_bulk_ranks([row["domain"] for row in shared])
    _add_cost(run, dfseo=float(ranks_payload.get("cost_usd") or 0))
    ranks = {k.lower(): v for k, v in (ranks_payload.get("ranks") or {}).items()}
    dr_map: Dict[str, Optional[float]] = {}
    if ahrefs_api_configured():
        calls = 0
        for row in shared:
            if calls >= _DR_CALLS:
                break
            _raise_if_cancelled(run.id)
            dr_map[row["domain"]] = fetch_current_domain_rating(row["domain"])
            calls += 1
        _add_cost(run, ahrefs_calls=calls)
    elif shared:
        _warn(result, "Sin Ahrefs, el DR es el rank 0–100 de DataForSEO.")
    result["shared_backlinks"] = apply_authority(shared, ranks, dr_map)[:10]


def _load_sitemap(origin: str) -> Dict[str, Any]:
    """El tope de HTML del resto del producto corta un sitemap grande. Acá se lee el XML entero."""
    oversized = False
    try:
        with httpx.Client(
            timeout=40.0,
            follow_redirects=True,
            headers={"User-Agent": "CreceRankCompetitorIntel/1.0"},
        ) as client:
            def fetch(url: str):
                nonlocal oversized
                try:
                    response = client.get(url)
                except Exception:
                    logger.info("sitemap fetch failed %s", url[:120])
                    return 0, ""
                text = response.text or ""
                if len(text) > _SITEMAP_XML_CHARS:
                    oversized = True
                    text = text[:_SITEMAP_XML_CHARS]
                return response.status_code, text

            loaded = load_competitor_sitemap(origin, fetch)
    except Exception as exc:
        logger.warning("sitemap %s: %s", origin, exc)
        return {"urls": [], "sitemap_url": "", "truncated": False}
    if oversized:
        loaded["truncated"] = True
    return loaded


def _section_sitemaps(
    run: CompetitorIntelRun,
    result: Dict[str, Any],
    competitors: List[Dict[str, Any]],
    category: str,
    country_iso: str,
) -> None:
    sites: List[Dict[str, Any]] = []
    type_map: Dict[str, Dict[str, int]] = {}
    phrases: Dict[str, List[str]] = {}
    blobs: List[str] = []
    for comp in competitors:
        _raise_if_cancelled(run.id)
        fetched = _load_sitemap(f"https://{comp['domain']}")
        urls = [u for u in (fetched.get("urls") or []) if isinstance(u, str)]
        counts = count_content_types(urls)
        type_map[comp["domain"]] = counts
        site_phrases = []
        for url in urls:
            phrase = phrase_from_url(url)
            if phrase:
                site_phrases.append(phrase)
        phrases[comp["domain"]] = site_phrases
        blobs.append(coverage_blob(urls))
        sites.append(
            {
                "domain": comp["domain"],
                "name": comp["name"],
                "sitemap_url": fetched.get("sitemap_url") or "",
                "url_count": len(urls),
                "truncated": bool(fetched.get("truncated")),
                "types": counts,
            }
        )
        if not urls:
            _warn(result, f"No leímos el sitemap de {comp['domain']}.")
    repeated = repeated_phrases(phrases)
    clusters = cluster_keywords(repeated)
    suggestions: List[Dict[str, Any]] = []
    if dfs.configured():
        for seed in suggestion_seeds(category, clusters):
            _raise_if_cancelled(run.id)
            payload = dfs.fetch_keyword_suggestions(seed, country_iso, limit=30)
            _add_cost(run, dfseo=float(payload.get("cost_usd") or 0))
            suggestions.extend(payload.get("items") or [])
    else:
        _warn(result, "Sin DataForSEO no hay sugerencias de cola larga fuera de los sitemaps.")
    gaps = long_tail_gaps(suggestions, blobs)
    result["sitemap"] = {
        "sites": sites,
        "common_types": common_content_types(type_map),
        "repeated_keywords": repeated[:15],
        "clusters": clusters[:12],
        "long_tail_gaps": cluster_keywords(gaps)[:8],
    }


def _section_gaps(db: Session, run: CompetitorIntelRun, result: Dict[str, Any], brand: Brand) -> None:
    from app.dashboard import jev_client
    from app.dashboard.content_gap_scoring import IDEA_OPPORTUNITIES

    cg = (
        db.query(ContentGapRun)
        .filter(ContentGapRun.brand_id == brand.id)
        .order_by(ContentGapRun.created_at.desc())
        .first()
    )
    if not cg:
        _warn(result, "No hay un content gap para esta marca. Corré ese análisis y volvé a intentarlo.")
        return
    rows = (
        db.query(ContentGapKeyword)
        .join(ContentGapSerpAnalysis, ContentGapSerpAnalysis.keyword_id == ContentGapKeyword.id)
        .filter(
            ContentGapKeyword.run_id == cg.id,
            ContentGapSerpAnalysis.opportunity_status.in_(list(IDEA_OPPORTUNITIES)),
        )
        .all()
    )
    rows.sort(
        key=lambda kw: (
            0 if getattr(kw.serp, "opportunity_status", None) == "easy" else 1,
            -(kw.combined_volume or 0),
            kw.keyword or "",
        )
    )
    rows = rows[:_GAP_KEYWORDS]
    if not rows:
        _warn(result, "El último content gap no tiene oportunidades fáciles o medias.")
        return
    if not jev_client.configured():
        _warn(result, "Jev no está configurado: mostramos el top 10, sin leer por qué rankean.")
    reads: List[Dict[str, Any]] = []
    for kw in rows:
        _raise_if_cancelled(run.id)
        serp_rows = list((kw.serp.top_10_urls if kw.serp else None) or [])[:10]
        pages_meta = []
        texts = []
        for item in serp_rows:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            page = {
                "position": item.get("position"),
                "url": url,
                "domain": item.get("domain") or host_of(url),
                "title": str(item.get("title") or "")[:240],
                "dr": item.get("dr"),
            }
            pages_meta.append(page)
            if len(texts) >= _PAGES_PER_KEYWORD or not url or not jev_client.configured():
                continue
            html = _fetch_html(url)
            text = readable_text(html)
            if len(text) < _MIN_PAGE_CHARS:
                continue
            texts.append(
                {
                    "url": url,
                    "title": page["title"],
                    "text": text,
                    "signals": page_signals(html, text),
                }
            )
        why: List[str] = []
        missing: List[str] = []
        if texts and jev_client.configured():
            try:
                payload = jev_client.system_one(jev_state(kw.keyword, texts), jev_questions())
                _add_cost(run, jev=1)
                answers = payload.get("answers") if isinstance(payload, dict) else {}
                read = reconcile_gap(
                    interpret_jev(answers if isinstance(answers, dict) else {}),
                    [t.get("signals") or {} for t in texts],
                )
                why = read["why"]
                missing = read["missing"]
            except Exception:
                logger.warning("jev content-gap read failed keyword=%s", kw.keyword, exc_info=True)
                _warn(result, f"Jev no pudo leer las páginas de «{kw.keyword}».")
        reads.append(
            {
                "keyword": kw.keyword,
                "opportunity_status": kw.serp.opportunity_status if kw.serp else None,
                "combined_volume": kw.combined_volume,
                "content_gap_run_id": cg.id,
                "pages": pages_meta,
                "pages_read": len(texts),
                "why": why,
                "missing": missing,
            }
        )
    result["content_gap_reads"] = reads


def _section_listings(
    run: CompetitorIntelRun,
    result: Dict[str, Any],
    *,
    category: str,
    country_iso: str,
    lang: str,
    brand_name: str,
    brand_domain: str,
    competitors: List[Dict[str, Any]],
) -> None:
    queries = listicle_queries(category, lang, _now().year)
    if not queries:
        _warn(result, "Falta la categoría para buscar listados de «los mejores X».")
        return
    if not dfs.configured():
        _warn(result, "DataForSEO no está configurado: no buscamos listados.")
        return
    loc, language = dfs.ads_location_language(country_iso)
    organic: List[Dict[str, Any]] = []
    for query in queries[:2]:
        _raise_if_cancelled(run.id)
        serp = dfs.serp_google_organic(query, loc, language, depth=10, timeout_s=90)
        if serp is not None:
            _add_cost(run, dfseo=float(pricing_config().get("dataforseo_serp_usd_per_request") or 0.002))
        organic.extend(dfs.extract_organic_top10(serp))
    shared_domains = [row.get("domain") or "" for row in (result.get("shared_backlinks") or [])]
    targets = listing_targets(
        organic,
        competitor_domains=[c["domain"] for c in competitors],
        brand_domain=brand_domain,
        shared_domains=shared_domains,
    )
    ranks_payload = dfs.fetch_bulk_ranks([row["domain"] for row in targets])
    _add_cost(run, dfseo=float(ranks_payload.get("cost_usd") or 0))
    ranks = {k.lower(): v for k, v in (ranks_payload.get("ranks") or {}).items()}
    dr_map: Dict[str, Optional[float]] = {}
    if ahrefs_api_configured() and targets:
        calls = 0
        for row in targets[:_DR_CALLS]:
            _raise_if_cancelled(run.id)
            dr_map[row["domain"]] = fetch_current_domain_rating(row["domain"])
            calls += 1
        _add_cost(run, ahrefs_calls=calls)
    enriched = []
    for row in targets:
        dr = dr_map.get(row["domain"])
        source = "ahrefs" if isinstance(dr, (int, float)) else None
        if source is None:
            dr = ranks.get(row["domain"])
            source = "dataforseo" if isinstance(dr, (int, float)) else None
        enriched.append(
            {
                **row,
                "dr": round(float(dr), 1) if isinstance(dr, (int, float)) else None,
                "dr_source": source,
            }
        )
    enriched.sort(
        key=lambda r: (
            -(r["dr"] if isinstance(r.get("dr"), (int, float)) else -1),
            0 if r.get("links_competitors") else 1,
            r.get("position") or 99,
        )
    )
    kept = enriched[:12]
    for row in kept:
        mail = outreach_email(
            brand_name=brand_name,
            category=category,
            title=row.get("title") or "",
            url=row.get("url") or "",
            lang=lang,
        )
        row["email_subject"] = mail["subject"]
        row["email_body"] = mail["body"]
    result["listings"] = kept


def _execute(run_id: str) -> None:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        run = _require_run(db, run_id)
        brand = db.query(Brand).filter(Brand.id == run.brand_id).first()
        if not brand:
            run.status = STATUS_FAILED
            run.error_message = "Marca no encontrada"
            db.commit()
            return
        brand_domain = domain_from_brand_url(brand.url or "") or host_of(brand.url or "")
        keywords = [k.keyword for k in (brand.keywords or [])]
        category = category_for_brand(keywords, brand.official_name or "", brand.url or "", run.category or "")
        run.category = category
        result = empty_result(category)
        _save(db, run, result, progress={"phase": "competitors"})

        comps = select_top_competitors(_latest_competitors(db, brand.id), brand_domain)
        result["competitors"] = comps
        if not comps:
            run.status = STATUS_FAILED
            run.error_message = "El último análisis no tiene competidores con dominio."
            _save(db, run, result, progress={"phase": "done"})
            return

        _save(db, run, result, progress={"phase": "backlinks"})
        try:
            _section_backlinks(run, result, comps, brand_domain)
        except _Cancelled:
            raise
        except Exception:
            logger.exception("competitor-intel backlinks run=%s", run_id)
            _warn(result, "No pudimos cruzar los backlinks de los competidores.")
        _save(db, run, result, progress={"phase": "sitemaps"})

        _raise_if_cancelled(run_id)
        try:
            _section_sitemaps(run, result, comps, category, run.country_iso)
        except _Cancelled:
            raise
        except Exception:
            logger.exception("competitor-intel sitemaps run=%s", run_id)
            _warn(result, "No pudimos leer los sitemaps.")
        _save(db, run, result, progress={"phase": "gaps"})

        _raise_if_cancelled(run_id)
        try:
            _section_gaps(db, run, result, brand)
        except _Cancelled:
            raise
        except Exception:
            logger.exception("competitor-intel gaps run=%s", run_id)
            _warn(result, "No pudimos leer el top 10 de los huecos de content gap.")
        _save(db, run, result, progress={"phase": "listings"})

        _raise_if_cancelled(run_id)
        lang = dfs.ads_location_language(run.country_iso)[1]
        try:
            _section_listings(
                run,
                result,
                category=category,
                country_iso=run.country_iso,
                lang=lang,
                brand_name=(brand.official_name or brand_domain or "la marca"),
                brand_domain=brand_domain,
                competitors=comps,
            )
        except _Cancelled:
            raise
        except Exception:
            logger.exception("competitor-intel listings run=%s", run_id)
            _warn(result, "No pudimos buscar listados de la categoría.")

        run.status = STATUS_DONE
        run.error_message = None
        _save(db, run, result, progress={"phase": "done"})
    except _Cancelled:
        logger.info("competitor-intel stopped run=%s", run_id)
        try:
            run = db.query(CompetitorIntelRun).filter(CompetitorIntelRun.id == run_id).first()
            if run and run.status == STATUS_RUNNING:
                run.status = STATUS_STOPPED
                run.error_message = "Detenido."
                run.updated_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    except Exception as exc:
        logger.exception("competitor-intel failed run=%s", run_id)
        db.rollback()
        try:
            run = db.query(CompetitorIntelRun).filter(CompetitorIntelRun.id == run_id).first()
            if run:
                run.status = STATUS_FAILED
                run.error_message = str(exc)[:800]
                run.updated_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _thread_guard:
            _active_run_ids.discard(run_id)
            _cancel_ids.discard(run_id)


def _spawn(run_id: str) -> None:
    with _thread_guard:
        if run_id in _active_run_ids:
            raise ValueError("Esta corrida ya está en ejecución")
        _active_run_ids.add(run_id)
        _cancel_ids.discard(run_id)
    threading.Thread(target=_execute, args=(run_id,), daemon=True, name=f"competitor-intel-{run_id[:8]}").start()


def _trim(db: Session, brand_id: str) -> None:
    rows = (
        db.query(CompetitorIntelRun.id)
        .filter(CompetitorIntelRun.brand_id == brand_id)
        .order_by(CompetitorIntelRun.created_at.desc().nullslast())
        .offset(_MAX_RUNS)
        .all()
    )
    ids = [r[0] for r in rows]
    if ids:
        db.query(CompetitorIntelRun).filter(CompetitorIntelRun.id.in_(ids)).delete(synchronize_session=False)


def _age_seconds(run: CompetitorIntelRun) -> float:
    started = run.updated_at or run.created_at
    if started is None:
        return 10_000.0
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return max(0.0, (_now() - started).total_seconds())


def _reap_if_dead(db: Session, run: CompetitorIntelRun) -> CompetitorIntelRun:
    if run.status != STATUS_RUNNING or run.id in _active_run_ids:
        return run
    if _age_seconds(run) < 180:
        return run
    run.status = STATUS_FAILED
    run.error_message = "El análisis se interrumpió."
    run.updated_at = _now()
    db.commit()
    return run


def latest_for_brand(db: Session, brand_id: str, brand: Optional[Brand] = None) -> Optional[Dict[str, Any]]:
    run = (
        db.query(CompetitorIntelRun)
        .filter(CompetitorIntelRun.brand_id == brand_id)
        .order_by(CompetitorIntelRun.created_at.desc())
        .first()
    )
    if not run:
        return None
    return serialize_run(_reap_if_dead(db, run), brand=brand)


def get_run_payload(db: Session, run_id: str, brand: Optional[Brand] = None) -> Dict[str, Any]:
    return serialize_run(_reap_if_dead(db, _require_run(db, run_id)), brand=brand)


def start_analyze(
    db: Session,
    brand: Brand,
    *,
    admin_user_id: str,
    country_iso: Optional[str] = None,
    category: str = "",
) -> Dict[str, Any]:
    live = (
        db.query(CompetitorIntelRun)
        .filter(CompetitorIntelRun.brand_id == brand.id, CompetitorIntelRun.status == STATUS_RUNNING)
        .first()
    )
    if live:
        live = _reap_if_dead(db, live)
        if live.status == STATUS_RUNNING:
            return serialize_run(live, brand=brand)
    cc = (country_iso or brand.country_iso or "US").strip().upper()[:2] or "US"
    cat = category_for_brand(
        [k.keyword for k in (brand.keywords or [])],
        brand.official_name or "",
        brand.url or "",
        category,
    )
    run = CompetitorIntelRun(
        brand_id=brand.id,
        admin_user_id=admin_user_id,
        country_iso=cc,
        category=cat,
        status=STATUS_RUNNING,
        progress={"phase": "competitors"},
        result=empty_result(cat),
        cost_summary=empty_cost(),
    )
    db.add(run)
    db.flush()
    _trim(db, brand.id)
    db.commit()
    _spawn(run.id)
    return serialize_run(run, brand=brand)


def stop_run(db: Session, run: CompetitorIntelRun) -> Dict[str, Any]:
    if run.status != STATUS_RUNNING:
        return serialize_run(run)
    with _thread_guard:
        alive = run.id in _active_run_ids
        _cancel_ids.add(run.id)
    if not alive:
        run.status = STATUS_STOPPED
        run.error_message = "Detenido."
        run.updated_at = _now()
        db.commit()
    return serialize_run(run)
