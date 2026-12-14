"""Admin content-studio: auto content-gap for top 10 keywords, then full article generation."""
from __future__ import annotations

import logging
import os
import re
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set

from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard import dataforseo_client as dfs
from app.dashboard.ahrefs_client import (
    ahrefs_api_configured,
    domain_from_brand_url,
    fetch_current_domain_rating,
    fetch_keywords_explorer_overview,
)
from app.dashboard.content_gap_extract import (
    DEFAULT_MAX_CANDIDATES,
    content_gap_output_english,
    extract_candidates_for_brand,
    fold_keyword,
)
from app.dashboard.content_gap_scoring import apply_volume_metrics, rank_by_combined_volume
from app.dashboard.content_plan_page_context import (
    build_onpage_excerpt_for_prompt,
    home_url_from_brand_url,
)
from app.dashboard.content_studio_analyze import (
    PAGES_TO_PARSE,
    lookup_authority,
    pack_keyword_analysis,
    sanitize_justification,
)
from app.dashboard.content_studio_qa import sanitize_stored_article
from app.dashboard.content_studio_colors import extract_brand_palette_from_site
from app.dashboard.content_studio_generate import (
    attach_article_visuals,
    generate_keyword_article,
    openai_calls_for_article,
)
from app.dashboard.models import ContentStudioKeyword, ContentStudioRun
from app.setup.models import Brand, active_analysis_prompts

logger = logging.getLogger(__name__)

STATUS_ANALYZING = "analyzing"
STATUS_READY = "ready"
STATUS_GENERATING = "generating"
STATUS_FAILED = "failed"
RUNNING = frozenset({STATUS_ANALYZING, STATUS_GENERATING})
TOP_N = 10
_MAX_RUNS = 20
KW_PENDING = "pending"
KW_GENERATING = "generating"
KW_READY = "ready"
KW_FAILED = "failed"

_thread_guard = threading.Lock()
_active_run_ids: Set[str] = set()
_cancel_ids: Set[str] = set()
_job_token: Dict[str, int] = {}
_kw_job_token: Dict[str, int] = {}


class _Cancelled(Exception):
    pass


def _kw_job_key(run_id: str, keyword_id: str) -> str:
    return f"{run_id}:{keyword_id}"


def _next_job(run_id: str, *, cancel: bool = False) -> int:
    with _thread_guard:
        n = int(_job_token.get(run_id) or 0) + 1
        _job_token[run_id] = n
        if cancel:
            _cancel_ids.add(run_id)
            _active_run_ids.discard(run_id)
        else:
            _cancel_ids.discard(run_id)
            _active_run_ids.add(run_id)
        return n


def _next_kw_job(run_id: str, keyword_id: str) -> int:
    with _thread_guard:
        key = _kw_job_key(run_id, keyword_id)
        n = int(_kw_job_token.get(key) or 0) + 1
        _kw_job_token[key] = n
        _cancel_ids.discard(run_id)
        _active_run_ids.add(run_id)
        return n


def _job_aborted(run_id: str, token: int, *, keyword_id: str = "") -> bool:
    with _thread_guard:
        if run_id in _cancel_ids:
            return True
        if keyword_id:
            return int(_kw_job_token.get(_kw_job_key(run_id, keyword_id)) or 0) != int(token or 0)
        return int(_job_token.get(run_id) or 0) != int(token or 0)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _max_candidates() -> int:
    try:
        return max(10, min(int(os.getenv("CONTENT_STUDIO_MAX_CANDIDATES", str(DEFAULT_MAX_CANDIDATES))), 200))
    except ValueError:
        return DEFAULT_MAX_CANDIDATES


def empty_cost() -> Dict[str, Any]:
    return {
        "dfseo_usd": 0.0,
        "dfseo_volume_usd": 0.0,
        "dfseo_serp_usd": 0.0,
        "dfseo_parse_usd": 0.0,
        "dfseo_bulk_ranks_usd": 0.0,
        "ahrefs_units": 0.0,
        "openai_calls": 0,
    }


def _merge_cost(run: ContentStudioRun, patch: Dict[str, Any]) -> Dict[str, Any]:
    base = dict(empty_cost())
    if isinstance(run.cost_summary, dict):
        base.update(run.cost_summary)
    for k, v in patch.items():
        if isinstance(v, (int, float)):
            base[k] = round(float(base.get(k) or 0) + float(v), 6)
        else:
            base[k] = v
    base["dfseo_usd"] = round(
        float(base.get("dfseo_volume_usd") or 0)
        + float(base.get("dfseo_serp_usd") or 0)
        + float(base.get("dfseo_parse_usd") or 0)
        + float(base.get("dfseo_bulk_ranks_usd") or 0),
        6,
    )
    return base


def _index_by_fold(items: Sequence[Dict[str, Any]], key_field: str = "keyword") -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for it in items:
        k = fold_keyword(str(it.get(key_field) or ""))
        if k and k not in out:
            out[k] = it
    return out


def _trim_old_runs(db: Session, brand_id: str) -> None:
    rows = (
        db.query(ContentStudioRun.id)
        .filter(ContentStudioRun.brand_id == brand_id)
        .order_by(ContentStudioRun.created_at.desc().nullslast())
        .offset(_MAX_RUNS)
        .all()
    )
    ids = [r[0] for r in rows]
    if ids:
        db.query(ContentStudioRun).filter(ContentStudioRun.id.in_(ids)).delete(synchronize_session=False)


def _load_run(db: Session, run_id: str) -> Optional[ContentStudioRun]:
    return (
        db.query(ContentStudioRun)
        .options(selectinload(ContentStudioRun.keywords))
        .filter(ContentStudioRun.id == (run_id or "").strip())
        .first()
    )


def _require_run(db: Session, run_id: str) -> ContentStudioRun:
    run = _load_run(db, run_id)
    if not run:
        raise ValueError("Corrida no encontrada")
    return run


def _cancelled(run_id: str) -> bool:
    with _thread_guard:
        return run_id in _cancel_ids


def _raise_if_cancelled(run_id: str, token: int = 0, *, keyword_id: str = "") -> None:
    if _job_aborted(run_id, token, keyword_id=keyword_id) or _cancelled(run_id):
        raise _Cancelled()


def _request_cancel(run_id: str) -> None:
    with _thread_guard:
        _cancel_ids.add(run_id)


def _clear_cancel(run_id: str) -> None:
    with _thread_guard:
        _cancel_ids.discard(run_id)


_VOLUME_ZERO_HTML = re.compile(
    r"(Volumen(?:\s+estimado)?(?:\s*[:=])?\s*0\b|Volume(?:\s+estimated)?(?:\s*[:=])?\s*0\b|"
    r"unas 0 búsquedas(?: al mes)?|about 0 monthly searches)",
    re.I,
)


def _sanitize_article_volume(article: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(article)
    html_doc = str(out.get("html") or "")
    if html_doc and _VOLUME_ZERO_HTML.search(html_doc):
        out["html"] = _VOLUME_ZERO_HTML.sub("Estimado desde 50 búsquedas al mes", html_doc)
    return out


def _brand_domain_rating(brand: Optional[Brand]) -> Optional[float]:
    if brand is None:
        return None
    host = domain_from_brand_url(getattr(brand, "url", "") or "")
    if not host:
        return None
    try:
        return fetch_current_domain_rating(host)
    except Exception:
        logger.info("content-studio brand DR lookup failed")
        return None


def serialize_keyword(
    kw: ContentStudioKeyword,
    *,
    include_article: bool = True,
    brand_dr: Optional[float] = None,
) -> Dict[str, Any]:
    article = kw.article if isinstance(kw.article, dict) else None
    if article and include_article:
        article = sanitize_stored_article(
            _sanitize_article_volume(article),
            english=bool(article.get("english")),
        )
    if article and not include_article:
        article = {
            "title": article.get("title"),
            "word_count": article.get("word_count"),
            "target_word_count": article.get("target_word_count"),
            "content_type": article.get("content_type"),
            "has_cover": bool(article.get("cover")),
            "carousel_count": len(article.get("carousel") or []) if isinstance(article.get("carousel"), list) else 0,
        }
    return {
        "id": kw.id,
        "keyword": kw.keyword,
        "keyword_norm": kw.keyword_norm,
        "rank": kw.rank,
        "volume": kw.volume,
        "status": kw.status,
        "error_message": kw.error_message,
        "analysis": sanitize_justification(
            kw.analysis if isinstance(kw.analysis, dict) else {},
            brand_dr=brand_dr,
        ),
        "article": article,
        "generated_at": _iso(kw.generated_at),
    }


def serialize_run(run: ContentStudioRun, *, brand: Optional[Brand] = None, include_article: bool = True) -> Dict[str, Any]:
    kws = sorted(list(run.keywords or []), key=lambda k: (k.rank or 99, k.keyword or ""))
    brand_dr = _brand_domain_rating(brand)
    return {
        "id": run.id,
        "brand_id": run.brand_id,
        "brand_label": (getattr(brand, "official_name", None) or getattr(brand, "url", None) or "") if brand else None,
        "country_iso": run.country_iso,
        "status": run.status,
        "error_message": run.error_message,
        "cost_summary": run.cost_summary if isinstance(run.cost_summary, dict) else empty_cost(),
        "progress": run.progress if isinstance(run.progress, dict) else {},
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
        "keywords": [serialize_keyword(k, include_article=include_article, brand_dr=brand_dr) for k in kws],
        "running": run.status in RUNNING,
        "providers": {
            "dataforseo": dfs.configured(),
            "ahrefs": ahrefs_api_configured(),
            "openai": bool((os.getenv("OPENAI_API_KEY") or "").strip()),
        },
    }


def list_runs(db: Session, brand_id: str, *, limit: int = 10) -> List[Dict[str, Any]]:
    rows = (
        db.query(ContentStudioRun)
        .filter(ContentStudioRun.brand_id == brand_id)
        .order_by(ContentStudioRun.created_at.desc())
        .limit(max(1, min(int(limit), 30)))
        .all()
    )
    return [
        {
            "id": r.id,
            "status": r.status,
            "country_iso": r.country_iso,
            "created_at": _iso(r.created_at),
            "keyword_count": len(r.keywords or []),
            "running": r.status in RUNNING,
        }
        for r in rows
    ]


def _is_stopping_message(msg: Optional[str]) -> bool:
    text = (msg or "").strip()
    return text.startswith("Deteniendo") or text in {"Detenido.", "Detenido"}


def _recover_stale_stop(db: Session, run: ContentStudioRun) -> ContentStudioRun:
    if not _is_stopping_message(run.error_message):
        return run
    _next_job(run.id, cancel=True)
    _finalize_stopped(run)
    db.commit()
    return run


def _persist_sanitized_articles(db: Session, run: ContentStudioRun) -> ContentStudioRun:
    changed = False
    for kw in run.keywords or []:
        if not isinstance(kw.article, dict) or not kw.article.get("html"):
            continue
        cleaned = sanitize_stored_article(kw.article, english=bool(kw.article.get("english")))
        if cleaned.get("html") != kw.article.get("html"):
            kw.article = cleaned
            flag_modified(kw, "article")
            changed = True
    if changed:
        db.commit()
    return run


def get_run_payload(db: Session, run_id: str, brand: Optional[Brand] = None) -> Dict[str, Any]:
    run = _require_run(db, run_id)
    run = _recover_stale_stop(db, run)
    run = _recover_dead_generate(db, run)
    run = _persist_sanitized_articles(db, run)
    if brand is None:
        brand = db.query(Brand).filter(Brand.id == run.brand_id).first()
    return serialize_run(run, brand=brand)


def latest_for_brand(db: Session, brand_id: str, brand: Optional[Brand] = None) -> Optional[Dict[str, Any]]:
    run = (
        db.query(ContentStudioRun)
        .options(selectinload(ContentStudioRun.keywords))
        .filter(ContentStudioRun.brand_id == brand_id)
        .order_by(ContentStudioRun.created_at.desc())
        .first()
    )
    if not run:
        return None
    run = _recover_stale_stop(db, run)
    run = _recover_dead_generate(db, run)
    run = _persist_sanitized_articles(db, run)
    return serialize_run(run, brand=brand)


def _touch(run: ContentStudioRun, payload: Dict[str, Any]) -> None:
    prog = dict(run.progress or {}) if isinstance(run.progress, dict) else {}
    prog.update(payload)
    prog["updated_at"] = _now().isoformat()
    run.progress = prog
    flag_modified(run, "progress")
    run.updated_at = _now()


def _spawn(run_id: str, target) -> None:
    token = _next_job(run_id)

    def _wrapped(rid: str) -> None:
        try:
            target(rid, token)
        finally:
            with _thread_guard:
                if int(_job_token.get(rid) or 0) == token:
                    _active_run_ids.discard(rid)
                    _cancel_ids.discard(rid)

    t = threading.Thread(target=_wrapped, args=(run_id,), daemon=True, name=f"content-studio-{run_id[:8]}")
    t.start()


def _release_generating(run: ContentStudioRun, *, keep_id: str = "") -> None:
    for other in run.keywords or []:
        if keep_id and other.id == keep_id:
            continue
        if other.status != KW_GENERATING:
            continue
        has_article = isinstance(other.article, dict) and bool(other.article.get("html"))
        other.status = KW_READY if has_article else KW_PENDING
        other.error_message = None


def _job_is_live(run_id: str) -> bool:
    with _thread_guard:
        return run_id in _active_run_ids and run_id not in _cancel_ids


def _job_age_seconds(run: ContentStudioRun) -> float:
    started = run.updated_at
    if started is None:
        return 10_000.0
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return max(0.0, (_now() - started).total_seconds())


def _recover_dead_generate(db: Session, run: ContentStudioRun) -> ContentStudioRun:
    generating = [k for k in (run.keywords or []) if k.status == KW_GENERATING]
    if run.status != STATUS_GENERATING and not generating:
        return run
    if _job_is_live(run.id):
        return run
    # Another request may have landed on a worker that does not own the thread.
    if _job_age_seconds(run) < 180:
        return run
    _finalize_stopped(run)
    db.commit()
    return run


def start_analyze(
    db: Session,
    brand: Brand,
    *,
    admin_user_id: str,
    country_iso: Optional[str] = None,
) -> Dict[str, Any]:
    live = (
        db.query(ContentStudioRun)
        .filter(ContentStudioRun.brand_id == brand.id, ContentStudioRun.status.in_(list(RUNNING)))
        .first()
    )
    if live:
        return serialize_run(live, brand=brand)
    cc = (country_iso or brand.country_iso or "US").strip().upper()[:2]
    run = ContentStudioRun(
        brand_id=brand.id,
        admin_user_id=admin_user_id,
        country_iso=cc,
        status=STATUS_ANALYZING,
        cost_summary=empty_cost(),
        progress={"phase": "extract", "done": 0, "total": TOP_N},
    )
    db.add(run)
    db.flush()
    _trim_old_runs(db, brand.id)
    db.commit()
    _spawn(run.id, _execute_analyze)
    return serialize_run(run, brand=brand)


def start_generate(db: Session, run: ContentStudioRun, keyword_id: str) -> Dict[str, Any]:
    if run.status == STATUS_ANALYZING:
        raise ValueError("Esperá a que termine el análisis")
    kw = next((k for k in (run.keywords or []) if k.id == keyword_id), None)
    if not kw:
        raise ValueError("Keyword no encontrada")
    _release_generating(run, keep_id=keyword_id)
    kw.status = KW_GENERATING
    kw.error_message = None
    run.status = STATUS_GENERATING
    run.error_message = None
    _touch(run, {"phase": "generate", "keyword": kw.keyword})
    db.commit()
    try:
        _spawn(run.id, lambda rid, token: _execute_generate(rid, keyword_id, images=False, token=token))
    except ValueError as e:
        kw.status = KW_PENDING
        run.status = STATUS_READY
        db.commit()
        raise ValueError(str(e))
    return serialize_run(run)


def start_generate_images(db: Session, run: ContentStudioRun, keyword_id: str) -> Dict[str, Any]:
    if run.status == STATUS_ANALYZING:
        raise ValueError("Esperá a que termine el análisis")
    kw = next((k for k in (run.keywords or []) if k.id == keyword_id), None)
    if not kw:
        raise ValueError("Keyword no encontrada")
    if not isinstance(kw.article, dict) or not kw.article.get("html"):
        raise ValueError("Primero generá el artículo")
    _release_generating(run, keep_id=keyword_id)
    kw.status = KW_GENERATING
    kw.error_message = None
    run.status = STATUS_GENERATING
    run.error_message = None
    _touch(run, {"phase": "images", "keyword": kw.keyword})
    db.commit()
    try:
        _spawn(run.id, lambda rid, token: _execute_generate(rid, keyword_id, images=True, token=token))
    except ValueError as e:
        kw.status = KW_READY
        run.status = STATUS_READY
        db.commit()
        raise ValueError(str(e))
    return serialize_run(run)


def _finalize_stopped(run: ContentStudioRun) -> None:
    run.status = STATUS_READY
    run.error_message = None
    _touch(run, {"phase": "ready"})
    for kw in run.keywords or []:
        if kw.status != KW_GENERATING:
            continue
        has_article = isinstance(kw.article, dict) and bool(kw.article.get("html"))
        kw.status = KW_READY if has_article else KW_PENDING
        kw.error_message = None


def stop_run(db: Session, run: ContentStudioRun) -> Dict[str, Any]:
    if run.status not in RUNNING and not any(k.status == KW_GENERATING for k in (run.keywords or [])):
        if run.error_message == "Deteniendo…":
            run.error_message = None
            _finalize_stopped(run)
            db.commit()
        return serialize_run(run)
    _next_job(run.id, cancel=True)
    _finalize_stopped(run)
    db.commit()
    return serialize_run(run)


def _brand_writing_sample(brand: Brand) -> str:
    return _brand_context(brand)[0]


def _brand_context(brand: Brand) -> tuple[str, dict, List[str]]:
    home = home_url_from_brand_url(getattr(brand, "url", "") or "")
    md = ""
    html_doc = ""
    if home:
        try:
            html_doc = str((dfs.fetch_home_html_via_dataforseo(home) or {}).get("html") or "")
        except Exception:
            logger.exception("content-studio homepage html failed")
        if not html_doc.strip():
            try:
                from app.dashboard.geo_recommendations import fetch_home_html

                _status, html_doc = fetch_home_html(home)
                html_doc = html_doc or ""
            except Exception:
                logger.exception("content-studio homepage html fallback failed")
        try:
            md = dfs.fetch_page_text_content_parsing_live(home)
        except Exception:
            logger.exception("content-studio homepage parse failed")
    excerpt = build_onpage_excerpt_for_prompt(md, max_chars=2600) if md else ""
    prompts = [str(p.text).strip() for p in active_analysis_prompts(brand) if getattr(p, "text", None)]
    prompts = [p for p in prompts if p]
    kws = [getattr(k, "keyword", "") for k in (getattr(brand, "keywords", None) or [])]
    extra = " ".join(x for x in (kws + prompts) if x)[:400]
    sample = (excerpt + ("\n" + extra if extra else "")).strip()
    return sample, extract_brand_palette_from_site(home, html_doc), prompts


def _execute_analyze(run_id: str, token: int = 0) -> None:
    from app.database import SessionLocal
    from app.dashboard.scan_api_costs import pricing_config

    db = SessionLocal()
    try:
        run = _require_run(db, run_id)
        brand = db.query(Brand).filter(Brand.id == run.brand_id).first()
        if not brand:
            raise ValueError("Marca no encontrada")
        _touch(run, {"phase": "extract"})
        db.commit()
        _raise_if_cancelled(run_id, token)
        rows, stats = extract_candidates_for_brand(
            brand, [], max_candidates=_max_candidates(), country_iso=run.country_iso
        )
        texts = [r["keyword"] for r in rows]
        _touch(run, {"phase": "volume", "extract_stats": stats, "candidates": len(texts)})
        db.commit()
        _raise_if_cancelled(run_id, token)
        dfs_out = dfs.fetch_google_ads_search_volume(texts, run.country_iso) if texts else {"items": [], "cost_usd": 0}
        _raise_if_cancelled(run_id, token)
        ah_out = fetch_keywords_explorer_overview(texts, run.country_iso) if texts else {"items": [], "units": 0}
        dfs_map = _index_by_fold(dfs_out.get("items") or [])
        ah_map = _index_by_fold(ah_out.get("items") or [])
        ranked_payload = []
        for row in rows:
            d = dfs_map.get(row["keyword_norm"]) or {}
            a = ah_map.get(row["keyword_norm"]) or {}
            metrics = apply_volume_metrics(
                {"dfseo_volume": d.get("search_volume"), "ahrefs_volume": a.get("volume")}
            )
            ranked_payload.append(
                {
                    **row,
                    "dfseo_volume": metrics["dfseo_volume"],
                    "ahrefs_volume": metrics["ahrefs_volume"],
                    "combined_volume": metrics["combined_volume"],
                }
            )
        ranked = rank_by_combined_volume(ranked_payload)[:TOP_N]
        run.cost_summary = _merge_cost(
            run,
            {
                "dfseo_volume_usd": float(dfs_out.get("cost_usd") or 0),
                "ahrefs_units": float(ah_out.get("units") or 0),
            },
        )
        flag_modified(run, "cost_summary")
        _touch(run, {"phase": "serp", "total": len(ranked), "done": 0})
        db.commit()

        loc, lang = dfs.ads_location_language(run.country_iso)
        brand_host = domain_from_brand_url(getattr(brand, "url", "") or "")
        brand_name = getattr(brand, "official_name", None) or brand_host or "marca"
        english = content_gap_output_english(run.country_iso, [r["keyword"] for r in ranked])
        brand_dr = None
        if brand_host:
            try:
                brand_dr = fetch_current_domain_rating(brand_host)
            except Exception:
                brand_dr = None
        dr_cache: Dict[str, Any] = {}
        serp_price = float(pricing_config().get("dataforseo_serp_usd_per_request") or 0.002)
        parse_price = float(os.getenv("CONTENT_STUDIO_PARSE_USD", "0.0001") or 0)

        existing = {k.keyword_norm: k for k in (run.keywords or [])}
        for i, row in enumerate(ranked):
            _raise_if_cancelled(run_id, token)
            serp = dfs.serp_google_organic(
                row["keyword"],
                loc,
                lang,
                depth=10,
                timeout_s=float(os.getenv("CONTENT_STUDIO_SERP_TIMEOUT", "90")),
            )
            urls = dfs.extract_organic_top10(serp)
            page_texts: Dict[str, str] = {}
            for item in urls[:PAGES_TO_PARSE]:
                url = str(item.get("url") or "")
                if not url:
                    continue
                try:
                    page_texts[url] = dfs.fetch_page_text_content_parsing_live(url) or ""
                except Exception:
                    page_texts[url] = ""
            domains = [str(u.get("domain") or "") for u in urls if u.get("domain")]
            bulk = dfs.fetch_bulk_ranks(domains) if domains else {"ranks": {}, "cost_usd": 0}
            ranks = {str(k).lower(): v for k, v in (bulk.get("ranks") or {}).items()}
            ahrefs_drs = []
            auths = []
            for u in urls:
                domain = str(u.get("domain") or "")
                if domain and domain not in dr_cache:
                    try:
                        dr_cache[domain] = fetch_current_domain_rating(domain)
                    except Exception:
                        dr_cache[domain] = None
                dr = dr_cache.get(domain)
                ahrefs_drs.append(dr)
                auths.append({"dr": dr, "dfs_rank": lookup_authority(ranks, domain)})
            analysis = pack_keyword_analysis(
                keyword=row["keyword"],
                brand_host=brand_host,
                brand_name=brand_name,
                english=english,
                volume=row.get("combined_volume"),
                urls=urls,
                page_texts=page_texts,
                authorities=auths,
                ahrefs_drs=ahrefs_drs,
                brand_dr=brand_dr,
            )
            rec = existing.get(row["keyword_norm"])
            if rec is None:
                rec = ContentStudioKeyword(
                    run_id=run.id,
                    keyword=row["keyword"],
                    keyword_norm=row["keyword_norm"],
                )
                db.add(rec)
            rec.rank = i + 1
            rec.volume = row.get("combined_volume")
            rec.analysis = analysis
            rec.status = KW_PENDING
            rec.error_message = None
            run.cost_summary = _merge_cost(
                run,
                {
                    "dfseo_serp_usd": serp_price if serp is not None else 0,
                    "dfseo_parse_usd": parse_price * len(page_texts),
                    "dfseo_bulk_ranks_usd": float(bulk.get("cost_usd") or 0),
                },
            )
            flag_modified(run, "cost_summary")
            _touch(run, {"phase": "serp", "total": len(ranked), "done": i + 1, "keyword": row["keyword"]})
            db.commit()

        _raise_if_cancelled(run_id, token)
        run.status = STATUS_READY
        run.error_message = None
        _touch(run, {"phase": "ready", "total": len(ranked), "done": len(ranked)})
        db.commit()
    except _Cancelled:
        logger.info("content-studio analyze stopped run=%s", run_id)
        try:
            run = db.query(ContentStudioRun).filter(ContentStudioRun.id == run_id).first()
            if run and not _job_aborted(run_id, token):
                _finalize_stopped(run)
                db.commit()
        except Exception:
            db.rollback()
    except Exception as e:
        logger.exception("content-studio analyze failed run=%s", run_id)
        db.rollback()
        try:
            if _job_aborted(run_id, token):
                return
            run = db.query(ContentStudioRun).filter(ContentStudioRun.id == run_id).first()
            if run:
                run.status = STATUS_FAILED
                run.error_message = str(e)[:800]
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def _execute_generate(run_id: str, keyword_id: str, images: bool = False, token: int = 0) -> None:
    from app.database import SessionLocal
    from app.dashboard.content_gap_extract import content_gap_output_english

    db = SessionLocal()
    try:
        run = _require_run(db, run_id)
        brand = db.query(Brand).filter(Brand.id == run.brand_id).first()
        kw = next((k for k in (run.keywords or []) if k.id == keyword_id), None)
        if not brand or not kw:
            raise ValueError("Marca o keyword no encontrada")
        _raise_if_cancelled(run_id, token)
        logger.info("content-studio generate start run=%s kw=%s images=%s", run_id, kw.keyword, images)
        _touch(run, {"phase": "write", "keyword": kw.keyword})
        db.commit()
        sample, palette, prompts = _brand_context(brand)
        _raise_if_cancelled(run_id, token)
        _touch(run, {"phase": "write", "keyword": kw.keyword})
        db.commit()
        brand_name = getattr(brand, "official_name", None) or domain_from_brand_url(brand.url or "") or "marca"
        if images:
            english = content_gap_output_english(run.country_iso, [kw.keyword, sample])
            article = attach_article_visuals(
                kw.article if isinstance(kw.article, dict) else {},
                keyword=kw.keyword,
                palette=palette,
                english=english,
                country_iso=run.country_iso or "",
            )
        else:
            from app.dashboard.content_studio_article import fetch_site_authors

            site_authors = fetch_site_authors(brand.url or "")
            article = generate_keyword_article(
                keyword=kw.keyword,
                brand_name=brand_name,
                brand_url=brand.url or "",
                country_iso=run.country_iso,
                writing_sample=sample,
                analysis=sanitize_justification(kw.analysis if isinstance(kw.analysis, dict) else {}),
                palette=palette,
                brand_prompts=prompts,
                site_authors=site_authors,
            )
        _raise_if_cancelled(run_id, token)
        kw.article = article
        flag_modified(kw, "article")
        kw.status = KW_READY
        kw.generated_at = _now()
        kw.error_message = None
        openai_calls = 0 if images else openai_calls_for_article(article)
        run.cost_summary = _merge_cost(run, {"openai_calls": openai_calls})
        flag_modified(run, "cost_summary")
        run.status = STATUS_READY
        run.error_message = None
        _touch(run, {"phase": "ready", "keyword": kw.keyword})
        db.commit()
        logger.info("content-studio generate done run=%s kw=%s", run_id, kw.keyword)
    except _Cancelled:
        return
    except Exception as e:
        logger.exception("content-studio generate failed run=%s kw=%s", run_id, keyword_id)
        db.rollback()
        try:
            if _job_aborted(run_id, token):
                return
            run = _load_run(db, run_id)
            kw = next((k for k in (run.keywords or []) if k.id == keyword_id), None) if run else None
            if kw:
                kw.status = KW_FAILED
                kw.error_message = str(e)[:800]
            if run:
                run.status = STATUS_READY
                run.error_message = None
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
