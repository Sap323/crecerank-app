"""Admin UGC mention opportunities: pick cited URLs, draft comments, persist."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.dashboard.content_plan_reddit_serp import commentable_reddit_urls
from app.dashboard.geo_playbook import citation_sources_for_brand
from app.dashboard.models import UgcMentionItem, UgcMentionJob
from app.dashboard.ugc_mention_context import fetch_ugc_context
from app.dashboard.ugc_mention_copy import comments_look_robotic, comments_overlap, generate_ugc_copy
from app.dashboard.ugc_mention_urls import (
    CHANNELS,
    citation_relevance,
    classify_ugc_url,
    display_ugc_title,
    fold_ugc_title,
    is_generic_channel_title,
    is_removed_ugc_text,
    normalize_ugc_url,
    clamp_ugc_datetime,
    parse_ugc_datetime,
    pick_balanced_ugc,
    source_providers,
)
from app.dashboard.ahrefs_client import domain_from_brand_url
from app.setup.models import Brand

logger = logging.getLogger(__name__)

STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
BATCH_N = 12
JOB_STALE_SEC = 900

_active: set[str] = set()
_guard = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def serialize_item(row: UgcMentionItem) -> Dict[str, Any]:
    return {
        "id": row.id,
        "brand_id": row.brand_id,
        "channel": row.channel,
        "url": row.url,
        "title": row.title or "",
        "why_it_matters": row.why_it_matters or "",
        "content_summary": row.content_summary or "",
        "existing_comments": list(row.existing_comments or []),
        "suggested_comments": list(row.suggested_comments or []),
        "relevance_score": row.relevance_score,
        "citation_count": row.citation_count,
        "providers": list(row.providers or []),
        "commented": bool(row.commented),
        "commented_at": _iso(row.commented_at),
        "source_published_at": _iso(row.source_published_at),
        "created_at": _iso(row.created_at),
    }


def serialize_job(job: Optional[UgcMentionJob]) -> Optional[Dict[str, Any]]:
    if not job:
        return None
    return {
        "id": job.id,
        "status": job.status,
        "error_message": job.error_message,
        "created_count": job.created_count or 0,
        "running": job.status == STATUS_RUNNING,
        "created_at": _iso(job.created_at),
        "updated_at": _iso(job.updated_at),
    }


def _reap_job(db: Session, job: UgcMentionJob) -> UgcMentionJob:
    if job.status != STATUS_RUNNING:
        return job
    with _guard:
        alive = job.id in _active
    age = 0.0
    if job.updated_at:
        age = max(0.0, (_now() - job.updated_at).total_seconds())
    if alive or age < JOB_STALE_SEC:
        return job
    job.status = STATUS_FAILED
    job.error_message = "El proceso se reinició o quedó colgado. Volvé a generar."
    job.updated_at = _now()
    db.commit()
    db.refresh(job)
    return job


def _drop_closed_reddit_rows(rows: List[UgcMentionItem]) -> List[UgcMentionItem]:
    reddit_urls = [str(r.url or "").strip() for r in rows if str(r.channel or "") == "reddit"]
    open_urls = commentable_reddit_urls(reddit_urls)
    return [
        r
        for r in rows
        if str(r.channel or "") != "reddit" or str(r.url or "").strip() in open_urls
    ]


def list_items(db: Session, brand: Brand, *, sort: str = "relevance") -> Dict[str, Any]:
    job = (
        db.query(UgcMentionJob)
        .filter(UgcMentionJob.brand_id == brand.id)
        .order_by(UgcMentionJob.created_at.desc())
        .first()
    )
    if job:
        job = _reap_job(db, job)
    q = db.query(UgcMentionItem).filter(UgcMentionItem.brand_id == brand.id)
    if sort == "created_at":
        q = q.order_by(UgcMentionItem.source_published_at.desc().nullslast(), UgcMentionItem.created_at.desc())
    else:
        q = q.order_by(
            UgcMentionItem.relevance_score.desc().nullslast(),
            UgcMentionItem.source_published_at.desc().nullslast(),
        )
    rows = _drop_closed_reddit_rows(q.limit(200).all())
    return {
        "brand_id": brand.id,
        "country_iso": brand.country_iso,
        "sort": "created_at" if sort == "created_at" else "relevance",
        "job": serialize_job(job),
        "items": [serialize_item(r) for r in rows],
        "counts": {ch: sum(1 for r in rows if r.channel == ch) for ch in CHANNELS},
    }


def set_commented(db: Session, brand: Brand, item_id: str, commented: bool) -> Dict[str, Any]:
    row = (
        db.query(UgcMentionItem)
        .filter(UgcMentionItem.id == item_id, UgcMentionItem.brand_id == brand.id)
        .first()
    )
    if not row:
        raise ValueError("Recomendación no encontrada")
    row.commented = bool(commented)
    row.commented_at = _now() if row.commented else None
    row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return serialize_item(row)


def clear_items(db: Session, brand: Brand) -> Dict[str, Any]:
    current = (
        db.query(UgcMentionJob)
        .filter(UgcMentionJob.brand_id == brand.id)
        .order_by(UgcMentionJob.created_at.desc())
        .first()
    )
    if current:
        current = _reap_job(db, current)
        if current.status == STATUS_RUNNING:
            raise ValueError("Hay una generación en curso")
    db.query(UgcMentionItem).filter(UgcMentionItem.brand_id == brand.id).delete(synchronize_session=False)
    db.query(UgcMentionJob).filter(UgcMentionJob.brand_id == brand.id).delete(synchronize_session=False)
    db.commit()
    return list_items(db, brand)


def _pick_new_sources(db: Session, brand: Brand) -> List[Dict[str, Any]]:
    existing = {
        r[0]
        for r in db.query(UgcMentionItem.url_norm).filter(UgcMentionItem.brand_id == brand.id).all()
    }
    seen_titles = {
        fold_ugc_title(r[0] or "")
        for r in db.query(UgcMentionItem.title).filter(UgcMentionItem.brand_id == brand.id).all()
        if fold_ugc_title(r[0] or "")
    }
    ranked: List[Dict[str, Any]] = []
    seen = set(existing)
    for src in citation_sources_for_brand(db, str(brand.id), max_scans=3):
        url = str(src.get("url") or "").strip()
        channel = classify_ugc_url(url)
        if not channel:
            continue
        norm = normalize_ugc_url(url)
        if not norm or norm in seen:
            continue
        title = display_ugc_title(
            channel,
            url,
            src.get("label"),
            src.get("title"),
        )
        title_key = fold_ugc_title(title)
        if title_key and title_key in seen_titles:
            continue
        seen.add(norm)
        if title_key:
            seen_titles.add(title_key)
        ranked.append(
            {
                "url": norm,
                "source_url": url,
                "channel": channel,
                "title": title,
                "relevance": citation_relevance(src),
                "citation_count": int(src.get("citation_count") or 0),
                "providers": source_providers(src),
            }
        )
    return pick_balanced_ugc(ranked, limit=max(BATCH_N * 3, 40))


def _execute_generate(job_id: str, brand_id: str) -> None:
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        job = db.query(UgcMentionJob).filter(UgcMentionJob.id == job_id).first()
        brand = db.query(Brand).filter(Brand.id == brand_id).first()
        if not job or not brand:
            return
        candidates = _pick_new_sources(db, brand)
        brand_name = (getattr(brand, "official_name", None) or "").strip() or domain_from_brand_url(
            getattr(brand, "url", "") or ""
        ) or "la marca"
        created = 0
        seen_titles = {
            fold_ugc_title(r[0] or "")
            for r in db.query(UgcMentionItem.title).filter(UgcMentionItem.brand_id == brand.id).all()
            if fold_ugc_title(r[0] or "")
        }
        used_comments: List[str] = []
        for prev in (
            db.query(UgcMentionItem.suggested_comments).filter(UgcMentionItem.brand_id == brand.id).all()
        ):
            used_comments.extend(str(c) for c in (prev[0] or []) if str(c).strip())
        for cand in candidates:
            if created >= BATCH_N:
                break
            ctx = fetch_ugc_context(cand["url"], cand["channel"], country_iso=brand.country_iso)
            title = display_ugc_title(
                cand["channel"],
                cand.get("source_url") or cand["url"],
                ctx.get("title"),
                cand.get("title"),
            )
            if ctx.get("removed") or is_removed_ugc_text(f"{title} {ctx.get('main') or ''}"):
                continue
            if not title or is_generic_channel_title(title, cand["channel"]):
                continue
            title_key = fold_ugc_title(title)
            if title_key in seen_titles:
                continue
            copy = generate_ugc_copy(
                brand_name=brand_name,
                country_iso=brand.country_iso,
                channel=cand["channel"],
                url=cand["url"],
                title=title,
                main=ctx.get("main") or "",
                comments=list(ctx.get("comments") or []),
                providers=list(cand.get("providers") or []),
                relevance=float(cand.get("relevance") or 0),
                avoid_comments=used_comments,
            )
            drafts = list(copy.get("comments") or [])[:3]
            if (
                len(drafts) < 3
                or comments_overlap(drafts, used_comments)
                or comments_look_robotic(
                    drafts,
                    title,
                    brand_name=brand_name,
                    channel=cand["channel"],
                    main=ctx.get("main") or "",
                    existing=list(ctx.get("comments") or []),
                )
            ):
                continue
            row = UgcMentionItem(
                brand_id=brand.id,
                job_id=job.id,
                channel=cand["channel"],
                url=cand["url"],
                url_norm=cand["url"],
                title=display_ugc_title(
                    cand["channel"],
                    cand.get("source_url") or cand["url"],
                    title,
                    copy.get("title"),
                )
                or title
                or cand["url"],
                why_it_matters=copy.get("why"),
                content_summary=copy.get("summary"),
                existing_comments=list(ctx.get("comments") or [])[:12],
                suggested_comments=drafts,
                relevance_score=cand.get("relevance"),
                citation_count=cand.get("citation_count"),
                providers=cand.get("providers"),
                source_published_at=clamp_ugc_datetime(
                    parse_ugc_datetime(ctx.get("published_at")) or ctx.get("published_at")
                ),
                model=copy.get("model"),
            )
            db.add(row)
            if title_key:
                seen_titles.add(title_key)
            used_comments.extend(drafts)
            created += 1
            job.created_count = created
            job.updated_at = _now()
            db.commit()
        job.status = STATUS_DONE
        job.created_count = created
        if created == 0:
            job.error_message = (
                "No hay hilos de Reddit, videos de YouTube, posts de LinkedIn "
                "o Instagram comentables en los últimos análisis con citas de esta marca."
            )
        job.updated_at = _now()
        db.commit()
    except Exception as e:
        logger.exception("ugc mentions generate failed job=%s", job_id)
        db.rollback()
        try:
            job = db.query(UgcMentionJob).filter(UgcMentionJob.id == job_id).first()
            if job:
                job.status = STATUS_FAILED
                job.error_message = str(e)[:800]
                job.updated_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _guard:
            _active.discard(job_id)


def start_generate(db: Session, brand: Brand, *, admin_user_id: Optional[str] = None) -> Dict[str, Any]:
    current = (
        db.query(UgcMentionJob)
        .filter(UgcMentionJob.brand_id == brand.id)
        .order_by(UgcMentionJob.created_at.desc())
        .first()
    )
    if current:
        current = _reap_job(db, current)
        if current.status == STATUS_RUNNING:
            raise ValueError("Ya hay una generación en curso")
    job = UgcMentionJob(
        brand_id=brand.id,
        admin_user_id=admin_user_id,
        status=STATUS_RUNNING,
        created_count=0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    with _guard:
        _active.add(job.id)
    t = threading.Thread(
        target=_execute_generate,
        args=(job.id, brand.id),
        daemon=True,
        name=f"ugc-mentions-{job.id[:8]}",
    )
    t.start()
    return list_items(db, brand)
