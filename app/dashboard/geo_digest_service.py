"""
Digest GEO (admin testing → mail semanal): técnico básico + UGC + content gaps + directorios.

Un run por generación. Cada run guarda un snapshot (`sections`) listo para renderizar en el mail y
items editables (hecho / descartado / incluir en mail). El estado “hecho” se hereda entre runs por item_key.
"""
from __future__ import annotations

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.ahrefs_client import domain_from_brand_url
from app.dashboard.content_gap_extract import content_gap_output_english
from app.dashboard.geo_digest_content import STATUS_COVERED, STATUS_GAP, build_content_gaps
from app.dashboard.geo_digest_directories import (
    build_directory_recommendations,
    directory_payload_allowed,
    infer_brand_kind,
)
from app.dashboard.geo_playbook import _scan_finished_without_error, citation_sources_for_brand
from app.dashboard.geo_recommendations import (
    TECHNICAL_BASICS_ORDER,
    _serp_brand_match_clause,
    enrich_stored_geo_cache,
    technical_basics_for_url,
)
from app.dashboard.models import GeoDigestItem, GeoDigestRun, Scan, ScanResult, UgcMentionItem
from app.setup.models import Brand, active_analysis_prompts

logger = logging.getLogger(__name__)

STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
JOB_STALE_SEC = 1200
MAX_RUNS_STORED = 30
UGC_IN_DIGEST = 6
UGC_MAX_CHANNELS = 3
MAX_DIRECTORY_RECOMMENDATIONS = 3

KIND_TECHNICAL = "technical"
KIND_CONTENT = "content_gap"
KIND_DIRECTORY = "directory"
KIND_COMPETITOR = "competitor"
KIND_OPPORTUNITY = "opportunity"

_active: set = set()
_guard = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


# ---------------------------------------------------------------------------
# Serialización
# ---------------------------------------------------------------------------


def serialize_item(row: GeoDigestItem) -> Dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "kind": row.kind,
        "item_key": row.item_key,
        "title": row.title or "",
        "ok": bool(row.ok),
        "payload": dict(row.payload or {}),
        "done": bool(row.done),
        "done_at": _iso(row.done_at),
        "dismissed": bool(row.dismissed),
        "include_in_email": bool(row.include_in_email),
        "created_at": _iso(row.created_at),
    }


def serialize_run(run: GeoDigestRun, *, with_items: bool = True, previous: Optional[GeoDigestRun] = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "id": run.id,
        "brand_id": run.brand_id,
        "scan_id": run.scan_id,
        "status": run.status,
        "running": run.status == STATUS_RUNNING,
        "error_message": run.error_message,
        "country_iso": run.country_iso,
        "visibility_pct": run.visibility_pct,
        "previous_visibility_pct": previous.visibility_pct if previous else None,
        "visibility_delta": (
            round(float(run.visibility_pct) - float(previous.visibility_pct), 1)
            if previous is not None and run.visibility_pct is not None and previous.visibility_pct is not None
            else None
        ),
        "step_progress": dict(run.step_progress or {}),
        "cost_summary": dict(run.cost_summary or {}),
        "email_subject": run.email_subject,
        "email_to": run.email_to,
        "email_sent_at": _iso(run.email_sent_at),
        "email_test_sent_at": _iso(run.email_test_sent_at),
        "email_log": list(run.email_log or []),
        "email_subjects": dict((run.sections or {}).get("email_subjects") or {}),
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
    }
    if with_items:
        sections = dict(run.sections or {})
        ugc = sections.get("ugc")
        if isinstance(ugc, dict) and isinstance(ugc.get("items"), list):
            ugc = dict(ugc)
            ugc["items"] = _drop_closed_reddit_ugc(list(ugc.get("items") or []))
            sections["ugc"] = ugc
        out["sections"] = sections
        items = [serialize_item(i) for i in (run.items or [])]
        out["items"] = {
            KIND_TECHNICAL: sorted(
                [i for i in items if i["kind"] == KIND_TECHNICAL],
                key=lambda i: TECHNICAL_BASICS_ORDER.index(i["payload"].get("check_id"))
                if i["payload"].get("check_id") in TECHNICAL_BASICS_ORDER
                else 99,
            ),
            KIND_CONTENT: [i for i in items if i["kind"] == KIND_CONTENT],
            # No listados primero (conocidos y más citados arriba), después los que ya enlazan (más backlinks arriba).
            KIND_DIRECTORY: sorted(
                [
                    i
                    for i in items
                    if i["kind"] == KIND_DIRECTORY and directory_payload_allowed(i.get("payload") or {})
                ],
                key=lambda i: (
                    1 if i["payload"].get("listed") is True else 0,
                    0 if i["payload"].get("known") else 1,
                    -int(i["payload"].get("citation_count") or 0),
                    -int(i["payload"].get("backlinks") or 0),
                ),
            ),
            KIND_COMPETITOR: sorted(
                [i for i in items if i["kind"] == KIND_COMPETITOR],
                key=lambda i: (-float(i["payload"].get("visibility_pct") or 0), float(i["payload"].get("avg_position") or 99)),
            ),
            KIND_OPPORTUNITY: sorted(
                [i for i in items if i["kind"] == KIND_OPPORTUNITY],
                key=lambda i: (-int(i["payload"].get("relevance") or 0), -int(i["payload"].get("mention_count") or 0)),
            ),
        }
        out["summary"] = summarize_run(out)
    return out


_USER_DROP_KEYS = (
    "email_subject",
    "email_to",
    "email_sent_at",
    "email_test_sent_at",
    "email_log",
    "email_subjects",
    "cost_summary",
    "recipient",
)


def for_user_payload(payload: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Vista cliente: mismas 5 secciones, sin asunto/envío de mail ni costos internos."""
    if payload is None:
        return None
    out = {k: v for k, v in payload.items() if k not in _USER_DROP_KEYS}
    sections = dict(out.get("sections") or {})
    sections.pop("email_subjects", None)
    out["sections"] = sections
    items = out.get("items")
    if isinstance(items, dict):
        cleaned: Dict[str, Any] = {}
        for kind, lst in items.items():
            cleaned[kind] = []
            for it in lst or []:
                if isinstance(it, dict):
                    cleaned[kind].append({k: v for k, v in it.items() if k != "include_in_email"})
                else:
                    cleaned[kind].append(it)
        out["items"] = cleaned
    return out


def summarize_run(payload: Dict[str, Any]) -> Dict[str, Any]:
    items = payload.get("items") or {}
    tech = items.get(KIND_TECHNICAL) or []
    content = items.get(KIND_CONTENT) or []
    dirs = items.get(KIND_DIRECTORY) or []
    comps = items.get(KIND_COMPETITOR) or []
    opps = items.get(KIND_OPPORTUNITY) or []
    ugc = (payload.get("sections") or {}).get("ugc") or {}
    pending = [i for i in tech + content + dirs if not i["ok"] and not i["dismissed"] and not i["done"]]
    return {
        "technical_ok": sum(1 for i in tech if i["ok"] or i["done"]),
        "technical_total": len(tech),
        "content_gaps": sum(1 for i in content if (i["payload"].get("status") == STATUS_GAP)),
        "content_total": len(content),
        "directories_missing": sum(1 for i in dirs if i["payload"].get("listed") is False),
        "directories_total": len(dirs),
        "ugc_pending": len(ugc.get("items") or []),
        "competitors_above": len([i for i in comps if not i["dismissed"]]),
        "opportunities": len([i for i in opps if not i.get("dismissed")]),
        "actionables_pending": len(pending),
        "actionables_done": sum(1 for i in tech + content + dirs if i["done"]),
    }


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


def _reap(db: Session, run: GeoDigestRun) -> GeoDigestRun:
    if run.status != STATUS_RUNNING:
        return run
    with _guard:
        alive = run.id in _active
    age = (_now() - run.updated_at).total_seconds() if run.updated_at else 0.0
    if alive or age < JOB_STALE_SEC:
        return run
    run.status = STATUS_FAILED
    run.error_message = "El proceso se reinició o quedó colgado. Volvé a generar."
    run.updated_at = _now()
    db.commit()
    db.refresh(run)
    return run


def _previous_run(db: Session, brand_id: str, before: Optional[GeoDigestRun]) -> Optional[GeoDigestRun]:
    q = db.query(GeoDigestRun).filter(GeoDigestRun.brand_id == brand_id, GeoDigestRun.status == STATUS_DONE)
    if before is not None and before.created_at is not None:
        q = q.filter(GeoDigestRun.created_at < before.created_at)
    return q.order_by(GeoDigestRun.created_at.desc()).first()


def list_runs(db: Session, brand: Brand, *, limit: int = 12) -> Dict[str, Any]:
    rows = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand.id)
        .order_by(GeoDigestRun.created_at.desc())
        .limit(max(1, min(int(limit), 50)))
        .all()
    )
    out = []
    for r in rows:
        _reap(db, r)
        out.append(serialize_run(r, with_items=False))
    return {"runs": out, "stats": brand_stats(db, brand)}


def get_run(db: Session, brand: Brand, run_id: str) -> Dict[str, Any]:
    run = db.query(GeoDigestRun).filter(GeoDigestRun.id == run_id, GeoDigestRun.brand_id == brand.id).first()
    if not run:
        raise ValueError("Digest no encontrado")
    _reap(db, run)
    payload = serialize_run(run, previous=_previous_run(db, brand.id, run))
    payload = _fill_ugc_from_social(db, brand, payload)
    return with_recipient_context(payload, owner_user_for_brand(db, brand))


def latest_run(
    db: Session,
    brand: Brand,
    *,
    include_previous: bool = True,
    include_recipient: bool = True,
) -> Optional[Dict[str, Any]]:
    run = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand.id)
        .order_by(GeoDigestRun.created_at.desc())
        .first()
    )
    if not run:
        return None
    _reap(db, run)
    prev = _previous_run(db, brand.id, run) if include_previous else None
    payload = serialize_run(run, previous=prev)
    payload = _fill_ugc_from_social(db, brand, payload)
    if include_recipient:
        return with_recipient_context(payload, owner_user_for_brand(db, brand))
    return payload


def brand_has_done_digest(db: Session, brand: Brand) -> bool:
    return (
        db.query(GeoDigestRun.id)
        .filter(GeoDigestRun.brand_id == brand.id, GeoDigestRun.status == STATUS_DONE)
        .first()
        is not None
    )


def delete_run(db: Session, brand: Brand, run_id: str) -> None:
    run = db.query(GeoDigestRun).filter(GeoDigestRun.id == run_id, GeoDigestRun.brand_id == brand.id).first()
    if not run:
        raise ValueError("Digest no encontrado")
    if run.status == STATUS_RUNNING:
        raise ValueError("Hay una generación en curso")
    db.delete(run)
    db.commit()


def patch_item(
    db: Session,
    brand: Brand,
    item_id: str,
    *,
    done: Optional[bool] = None,
    dismissed: Optional[bool] = None,
    include_in_email: Optional[bool] = None,
) -> Dict[str, Any]:
    row = db.query(GeoDigestItem).filter(GeoDigestItem.id == item_id, GeoDigestItem.brand_id == brand.id).first()
    if not row:
        raise ValueError("Item no encontrado")
    if done is not None:
        row.done = bool(done)
        row.done_at = _now() if done else None
    if dismissed is not None:
        row.dismissed = bool(dismissed)
    if include_in_email is not None:
        row.include_in_email = bool(include_in_email)
    row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return serialize_item(row)


def start_generate(
    db: Session,
    brand: Brand,
    *,
    admin_user_id: Optional[str],
    auto_send: bool = False,
    wait: bool = False,
    skip_directories: bool = False,
) -> Dict[str, Any]:
    current = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand.id, GeoDigestRun.status == STATUS_RUNNING)
        .order_by(GeoDigestRun.created_at.desc())
        .first()
    )
    if current:
        current = _reap(db, current)
        if current.status == STATUS_RUNNING:
            raise ValueError("Hay una generación en curso")
    run = GeoDigestRun(
        brand_id=brand.id,
        admin_user_id=admin_user_id,
        status=STATUS_RUNNING,
        country_iso=(brand.country_iso or "").upper()[:2] or None,
        step_progress={
            "step": "queued",
            "auto_send": bool(auto_send),
            "skip_directories": bool(skip_directories),
        },
        cost_summary={},
    )
    db.add(run)
    _trim_old_runs(db, brand.id)
    db.commit()
    db.refresh(run)
    with _guard:
        _active.add(run.id)
    if not auto_send:
        _kick_manual_geo_snapshot(brand.id)
    if wait:
        _execute(run.id, brand.id)
        return get_run(db, brand, run.id)
    t = threading.Thread(target=_execute, args=(run.id, brand.id), daemon=True, name=f"geo-digest-{run.id[:8]}")
    t.start()
    return serialize_run(run)


def _kick_manual_geo_snapshot(brand_id: str) -> None:
    """El análisis ya no arma el GEO. El botón de accionables dispara el snapshot del último scan."""

    def _run() -> None:
        from app.database import SessionLocal
        from app.dashboard.run_scan import build_and_store_geo_for_scan

        db = SessionLocal()
        try:
            scan = (
                db.query(Scan)
                .filter(
                    Scan.brand_id == brand_id,
                    Scan.finished_at.isnot(None),
                    Scan.execution_status == "completed",
                )
                .order_by(Scan.finished_at.desc())
                .first()
            )
            if not scan:
                return
            build_and_store_geo_for_scan(db, scan.id)
        except Exception:
            logger.exception("GEO manual snapshot falló brand=%s", brand_id)
        finally:
            db.close()

    threading.Thread(target=_run, daemon=True, name=f"geo-manual-{brand_id[:8]}").start()


def _trim_old_runs(db: Session, brand_id: str) -> None:
    rows = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand_id)
        .order_by(GeoDigestRun.created_at.desc())
        .offset(MAX_RUNS_STORED - 1)
        .all()
    )
    for r in rows:
        db.delete(r)


# ---------------------------------------------------------------------------
# Ejecución
# ---------------------------------------------------------------------------


def _latest_good_scan(db: Session, brand_id: str) -> Optional[Scan]:
    from app.dashboard.prompt_sets import PROMPT_SET_PRIMARY, prompt_set_column_equals

    rows = (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            prompt_set_column_equals(Scan.prompt_set, PROMPT_SET_PRIMARY),
        )
        .order_by(Scan.finished_at.desc())
        .limit(6)
        .all()
    )
    for s in rows:
        if _scan_finished_without_error(s):
            return s
    return rows[0] if rows else None


_UGC_CHANNEL_PRIORITY = ("reddit", "youtube", "linkedin", "instagram")
_REDDIT_SUB_RE = re.compile(r"/r/([^/?#]+)", re.I)


def _ugc_channel(row: Dict[str, Any]) -> str:
    return str(row.get("channel") or "").strip() or "other"


def _ugc_source_key(row: Dict[str, Any]) -> str:
    """Fuente visible: canal (YouTube/LinkedIn) o subreddit si todo es Reddit."""
    ch = _ugc_channel(row)
    url = str(row.get("url") or "")
    if ch == "reddit":
        m = _REDDIT_SUB_RE.search(url)
        if m:
            return f"reddit:{m.group(1).lower()}"
    return ch


def pick_digest_ugc_items(rows: List[Dict[str, Any]], *, limit: int = UGC_IN_DIGEST, max_channels: int = UGC_MAX_CHANNELS) -> List[Dict[str, Any]]:
    """Hasta 6 lugares para comentar, round-robin entre 2 o 3 fuentes distintas."""
    channels = {_ugc_channel(r) for r in rows}
    preferred = [c for c in _UGC_CHANNEL_PRIORITY if c in channels]
    keyfn = _ugc_channel if (len(preferred) >= 2 or len(channels) >= 2) else _ugc_source_key
    by_ch: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        by_ch.setdefault(keyfn(row), []).append(row)
    for lst in by_ch.values():
        lst.sort(key=lambda x: -float(x.get("relevance_score") or 0))

    def _ch_rank(ch: str) -> tuple:
        top_ch = ch.split(":", 1)[0]
        try:
            pref = _UGC_CHANNEL_PRIORITY.index(top_ch)
        except ValueError:
            pref = 99
        top = float((by_ch[ch][0].get("relevance_score") if by_ch[ch] else 0) or 0)
        return (pref, -top)

    ranked_channels = sorted(by_ch.keys(), key=_ch_rank)
    n_available = len(ranked_channels)
    if n_available >= 3:
        n_use = min(3, int(max_channels) or 3)
    elif n_available == 2:
        n_use = 2
    else:
        n_use = 1
    chosen = ranked_channels[:n_use]
    out: List[Dict[str, Any]] = []
    idx = {ch: 0 for ch in chosen}
    cap = max(0, int(limit))
    while len(out) < cap:
        added = False
        for ch in chosen:
            i = idx[ch]
            if i < len(by_ch[ch]) and len(out) < cap:
                out.append(by_ch[ch][i])
                idx[ch] = i + 1
                added = True
        if not added:
            break
    return out


def _ugc_snapshot(db: Session, brand: Brand) -> Dict[str, Any]:
    pending_q = db.query(UgcMentionItem).filter(
        UgcMentionItem.brand_id == brand.id, UgcMentionItem.commented.is_(False)
    )
    channel_rows = pending_q.with_entities(UgcMentionItem.channel).distinct().all()
    available = [str(c[0] or "").strip() or "other" for c in channel_rows]
    preferred = [ch for ch in _UGC_CHANNEL_PRIORITY if ch in available]
    extras = [ch for ch in available if ch not in preferred]
    if len(preferred) >= 2:
        use_channels = preferred[:UGC_MAX_CHANNELS]
    else:
        use_channels = (preferred + extras)[:UGC_MAX_CHANNELS]
    rows: List[UgcMentionItem] = []
    per_ch = 40 if len(use_channels) == 1 else 8
    for ch in use_channels:
        rows.extend(
            pending_q.filter(UgcMentionItem.channel == ch)
            .order_by(UgcMentionItem.relevance_score.desc().nullslast(), UgcMentionItem.created_at.desc())
            .limit(per_ch)
            .all()
        )
    if not rows and not use_channels:
        rows = pending_q.order_by(
            UgcMentionItem.relevance_score.desc().nullslast(), UgcMentionItem.created_at.desc()
        ).limit(80).all()
    total_all = db.query(UgcMentionItem).filter(UgcMentionItem.brand_id == brand.id).count()
    commented = db.query(UgcMentionItem).filter(UgcMentionItem.brand_id == brand.id, UgcMentionItem.commented.is_(True)).count()

    def _row(r: UgcMentionItem) -> Dict[str, Any]:
        return {
            "ugc_item_id": r.id,
            "channel": r.channel,
            "url": r.url,
            "title": r.title or "",
            "why_it_matters": r.why_it_matters or "",
            "suggested_comment": (list(r.suggested_comments or []) or [""])[0],
            "relevance_score": r.relevance_score,
            "citation_count": r.citation_count,
            "providers": list(r.providers or []),
        }

    ranked = [_row(r) for r in rows]
    ranked = _drop_closed_reddit_ugc(ranked)
    items = pick_digest_ugc_items(ranked, limit=UGC_IN_DIGEST, max_channels=UGC_MAX_CHANNELS)
    return {
        "items": items,
        "total_pending": max(0, total_all - commented),
        "total_commented": commented,
        "generated": total_all > 0,
    }


_UGC_WHY_ES = {
    "youtube": "Las IAs citan este video. Comentar ahí suma presencia en una fuente que ya están usando.",
    "reddit": "Las IAs citan este hilo. Un comentario útil queda en una fuente que los modelos ya leen.",
    "linkedin": "Las IAs citan esta publicación. Comentar suma presencia en una red que ya aparece en las respuestas.",
    "instagram": "Las IAs citan esta publicación. Comentar refuerza una fuente social que ya usan.",
}
_UGC_WHY_EN = {
    "youtube": "AI assistants cite this video. A comment shows up on a source they already use.",
    "reddit": "AI assistants cite this thread. A useful comment stays on a source the models already read.",
    "linkedin": "AI assistants cite this post. A comment adds presence on a network that already shows up.",
    "instagram": "AI assistants cite this post. A comment reinforces a social source they already use.",
}


_SOCIAL_HOSTS = (
    ("youtube", ("youtube.com", "youtu.be", "youtube-nocookie.com")),
    ("reddit", ("reddit.com",)),
    ("linkedin", ("linkedin.com",)),
    ("instagram", ("instagram.com", "instagr.am")),
    ("tiktok", ("tiktok.com",)),
    ("twitter", ("twitter.com", "x.com")),
    ("facebook", ("facebook.com",)),
    ("quora", ("quora.com",)),
)


def _citation_social_channel(src: Dict[str, Any]) -> str:
    """Canal de una fuente del análisis. No hace falta que la URL sea un hilo comentable exacto."""
    from urllib.parse import urlparse

    from app.dashboard.ugc_mention_urls import classify_ugc_url

    url = str(src.get("url") or "").strip()
    channel = classify_ugc_url(url) if url else None
    if channel:
        return channel
    host = ""
    try:
        host = (urlparse(url).netloc or "").lower().split(":")[0]
        if host.startswith("www."):
            host = host[4:]
    except Exception:
        host = ""
    for name, hints in _SOCIAL_HOSTS:
        if any(host == hint or host.endswith("." + hint) for hint in hints):
            return name
    if str(src.get("url_category") or "").strip().lower() == "ugc" and url:
        return "other"
    return ""


def _drop_closed_reddit_ugc(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deja fuera hilos de Reddit archivados, eliminados o cerrados a comentarios."""
    from app.dashboard.content_plan_reddit_serp import commentable_reddit_urls
    from app.dashboard.ugc_mention_urls import CHANNEL_REDDIT, classify_ugc_url

    thread_urls = [
        str(row.get("url") or "").strip()
        for row in rows
        if str(row.get("channel") or "") == "reddit" and classify_ugc_url(str(row.get("url") or "")) == CHANNEL_REDDIT
    ]
    open_urls = commentable_reddit_urls(thread_urls)
    kept: List[Dict[str, Any]] = []
    for row in rows:
        url = str(row.get("url") or "").strip()
        if str(row.get("channel") or "") == "reddit" and classify_ugc_url(url) == CHANNEL_REDDIT and url not in open_urls:
            continue
        kept.append(row)
    return kept


def ugc_rows_from_citation_sources(sources: List[Dict[str, Any]], *, english: bool = False) -> List[Dict[str, Any]]:
    """Lugares para comentar a partir de citas en redes, sin entrar al sitio de la marca."""
    from app.dashboard.ugc_mention_urls import (
        citation_relevance,
        display_ugc_title,
        normalize_ugc_url,
        source_providers,
    )

    why = _UGC_WHY_EN if english else _UGC_WHY_ES
    ranked: List[Dict[str, Any]] = []
    seen = set()
    for src in sources or []:
        url = str(src.get("url") or "").strip()
        channel = _citation_social_channel(src)
        if not channel or not url:
            continue
        norm = normalize_ugc_url(url) or url
        if norm in seen:
            continue
        seen.add(norm)
        title = display_ugc_title(channel, url, src.get("title"), src.get("label")) or str(src.get("title") or src.get("label") or "").strip() or norm
        ranked.append(
            {
                "ugc_item_id": f"social:{norm}",
                "channel": channel,
                "url": norm,
                "title": title,
                "why_it_matters": why.get(channel) or why["reddit"],
                "suggested_comment": "",
                "relevance_score": citation_relevance(src),
                "citation_count": int(src.get("citation_count") or 0),
                "providers": source_providers(src),
            }
        )
    ranked = _drop_closed_reddit_ugc(ranked)
    return pick_digest_ugc_items(ranked, limit=UGC_IN_DIGEST, max_channels=UGC_MAX_CHANNELS)


def _fill_ugc_from_social(db: Session, brand: Brand, payload: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Completa dónde comentar con las fuentes UGC del análisis, aunque la web de la marca no responda."""
    if not payload or not brand:
        return payload
    sections = dict(payload.get("sections") or {})
    ugc = dict(sections.get("ugc") or {})
    if ugc.get("items"):
        return payload
    english = content_gap_output_english(brand.country_iso or "", [k.keyword for k in (brand.keywords or [])])
    social = ugc_rows_from_citation_sources(citation_sources_for_brand(db, str(brand.id), max_scans=3), english=english)
    if not social:
        return payload
    ugc["items"] = social
    ugc["generated"] = True
    ugc["total_pending"] = len(social)
    ugc["source"] = "social_citations"
    sections["ugc"] = ugc
    payload = dict(payload)
    payload["sections"] = sections
    summary = dict(payload.get("summary") or {})
    summary["ugc_pending"] = len(social)
    payload["summary"] = summary
    return payload


def _technical_from_scan_cache(scan: Optional[Scan]) -> Dict[str, str]:
    if scan is None or not isinstance(scan.geo_recommendations_cache, dict):
        return {}
    cache = enrich_stored_geo_cache(scan.geo_recommendations_cache) or {}
    out: Dict[str, str] = {}
    for c in cache.get("checks") or []:
        if isinstance(c, dict) and c.get("id") in TECHNICAL_BASICS_ORDER:
            out[str(c["id"])] = str(c.get("status") or "unknown")
    return out


def _carry_over_state(db: Session, brand_id: str) -> Dict[str, Dict[str, Any]]:
    """Último estado (done/dismissed/include) por item_key para heredarlo en el nuevo run."""
    prev = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand_id, GeoDigestRun.status == STATUS_DONE)
        .order_by(GeoDigestRun.created_at.desc())
        .first()
    )
    if not prev:
        return {}
    return {
        i.item_key: {
            "done": bool(i.done),
            "done_at": i.done_at,
            "dismissed": bool(i.dismissed),
            "include_in_email": bool(i.include_in_email),
            "ok": bool(i.ok),
            "payload": dict(i.payload or {}),
        }
        for i in (prev.items or [])
    }


def _step_progress_payload(run: GeoDigestRun, step: str, **extra: Any) -> Dict[str, Any]:
    """Pisa el paso actual sin borrar auto_send (el cron lo necesita al terminar)."""
    prev = run.step_progress if isinstance(run.step_progress, dict) else {}
    out = {"step": step, "updated_at": _now().isoformat(), **extra}
    if prev.get("auto_send") or extra.get("auto_send"):
        out["auto_send"] = True
    return out


def _progress(db: Session, run: GeoDigestRun, step: str, **extra: Any) -> None:
    run.step_progress = _step_progress_payload(run, step, **extra)
    flag_modified(run, "step_progress")
    run.updated_at = _now()
    db.commit()


def build_ga4_connected_check(brand: Brand, *, english: bool) -> Dict[str, Any]:
    """Check de marca: ¿la medición de visitas está conectada a CreceRank?"""
    from app.dashboard.ga4_access import brand_has_ga4_connected
    from app.dashboard.piloto_mails.plain_copy import plain_detail, plain_summary, plain_title

    connected = brand_has_ga4_connected(brand)
    prop = (getattr(brand, "ga4_property_id", None) or "").strip()
    if english:
        title = "Connect site visits to CreceRank"
        summary = (
            f"Connected{f' (property {prop})' if prop else ''}: we can show traffic from ChatGPT, Perplexity and Gemini."
            if connected
            else "Not connected: without this link we cannot show how much traffic AI assistants send you."
        )
        detail = "Connect it from the Dashboard (Google Analytics button). Read-only access; you can revoke it anytime."
    else:
        title = plain_title("ga4_connected")
        summary = plain_summary("ga4_connected", ok=connected)
        detail = plain_detail("ga4_connected")
    status = "pass" if connected else "fail"
    return {
        "id": "ga4_connected",
        "check_id": "ga4_connected",
        "title": title,
        "relevance": 55,
        "status": status,
        "summary": summary,
        "detail": detail,
        "sources": ["crecerank"],
        "category": "technical",
        "ok": connected,
        "scan_status": None,
        "changed_since_scan": False,
        "ga4_property_id": prop or None,
        "owner_only": True,
    }


def _serp_sources_from_content(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Top 10 de Google de cada keyword como fuentes candidatas a directorio (provider 'google')."""
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for r in rows or []:
        for hit in r.get("serp_top") or []:
            url = str(hit.get("url") or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            out.append({"url": url, "title": hit.get("title") or "", "providers": ["google"], "citation_count": 1})
    return out


def _execute(run_id: str, brand_id: str) -> None:
    from app.database import SessionLocal
    from app.dashboard.geo_digest_email import build_digest_email, topic_subjects

    db = SessionLocal()
    try:
        run = db.query(GeoDigestRun).filter(GeoDigestRun.id == run_id).first()
        brand = db.query(Brand).filter(Brand.id == brand_id).first()
        if not run or not brand:
            return
        should_auto_send = bool((run.step_progress or {}).get("auto_send"))
        skip_directories = bool((run.step_progress or {}).get("skip_directories"))
        prev_state = _carry_over_state(db, brand.id)
        scan = _latest_good_scan(db, brand.id)
        run.scan_id = scan.id if scan else None
        run.visibility_pct = float(scan.visibility_pct) if scan and scan.visibility_pct is not None else None
        brand_domain = domain_from_brand_url(brand.url or "")
        brand_name = (brand.official_name or "").strip() or brand_domain
        country_iso = (brand.country_iso or "US").upper()[:2]
        english = content_gap_output_english(country_iso, [k.keyword for k in (brand.keywords or [])])
        cost: Dict[str, float] = {"dfseo_usd": 0.0, "ahrefs_units": 0.0, "openai_calls": 0}
        warnings: List[str] = []

        # 1) Técnico básico (re-verificación en vivo)
        _progress(db, run, "technical")
        tech = technical_basics_for_url(brand.url or "", dfs_fallback=True)
        cost["dfseo_usd"] += float(tech.get("dfs_cost_usd") or 0)
        if tech.get("home_source") == "dataforseo":
            warnings.append(
                f"Home leída vía DataForSEO (el fetch directo falló: HTTP {tech.get('home_direct_status') or '—'})."
            )
        elif tech.get("dfs_fallback_error"):
            warnings.append(
                f"Home inaccesible: fetch directo falló y DataForSEO también ({tech.get('dfs_fallback_error')})."
            )
        scan_status = _technical_from_scan_cache(scan)
        tech_items: List[Dict[str, Any]] = []
        for c in tech["checks"]:
            cid = c["id"]
            tech_items.append(
                {
                    **c,
                    "check_id": cid,
                    "ok": c.get("status") == "pass",
                    "scan_status": scan_status.get(cid),
                    "changed_since_scan": bool(scan_status.get(cid)) and scan_status.get(cid) != c.get("status"),
                }
            )

        tech_items.append(build_ga4_connected_check(brand, english=english))

        # 1b) Credibilidad: sobre nosotros, privacidad y artículos del blog (autor, índice, TL;DR, FAQ, headings, URL, velocidad)
        _progress(db, run, "credibility")
        from app.dashboard.geo_digest_credibility import build_credibility_checks

        cred = build_credibility_checks(
            site_url=brand.url or "",
            home_html=tech.get("home_html") or "",
            home_ok=bool(tech.get("home_ok")),
            sitemap_xml=tech.get("sitemap_xml") or "",
        )
        for c in cred["checks"]:
            tech_items.append({**c, "check_id": c["id"], "ok": c.get("status") == "pass", "scan_status": None, "changed_since_scan": False})

        if tech.get("home_ok") is False:
            from app.dashboard.geo_digest_credibility import CREDIBILITY_CHECKS

            for c in tech_items:
                # GA4 conectado y la credibilidad no se pisan: si algo está bien, se muestra;
                # si no se pudo verificar, el check ya dice "No data".
                cid = c.get("check_id") or c.get("id")
                if cid == "ga4_connected" or cid in CREDIBILITY_CHECKS:
                    continue
                c["status"] = "unknown"
                c["ok"] = False
                c["summary"] = "No data"
                c["detail"] = ""
                c["changed_since_scan"] = False

        # 2) UGC: menciones ya generadas, o si no hay, las fuentes de redes citadas (no depende de entrar al sitio).
        _progress(db, run, "ugc")
        ugc = _ugc_snapshot(db, brand)
        if not ugc.get("items"):
            social = ugc_rows_from_citation_sources(
                citation_sources_for_brand(db, str(brand.id), max_scans=3),
                english=english,
            )
            if social:
                ugc = {
                    "items": social,
                    "total_pending": len(social),
                    "total_commented": ugc.get("total_commented") or 0,
                    "generated": True,
                    "source": "social_citations",
                }

        # 3) Content gaps (keywords del setup, completadas hasta 4)
        def _cb(step: str, info: Dict[str, Any]) -> None:
            try:
                _progress(db, run, f"content:{step}", **{k: v for k, v in info.items() if isinstance(v, (int, str))})
            except Exception:
                db.rollback()

        content = build_content_gaps(brand, robots_txt=tech.get("robots_txt") or "", progress=_cb)
        cost["dfseo_usd"] += float(content["cost"].get("dfseo_usd") or 0)
        cost["ahrefs_units"] += float(content["cost"].get("ahrefs_units") or 0)
        cost["openai_calls"] += int(content["cost"].get("openai_calls") or 0)
        warnings.extend(content.get("warnings") or [])

        # 4) Directorios: fuentes citadas por las IAs + Top 10 de Google para las keywords (sitios tipo listado)
        if skip_directories:
            dirs = {"items": [], "meta": {"skipped": True}, "cost": {"dfseo_usd": 0, "ahrefs_units": 0}, "warnings": []}
        else:
            _progress(db, run, "directories")
            sources = list(citation_sources_for_brand(db, str(brand.id), max_scans=3))
            sources.extend(_serp_sources_from_content(content["items"]))
            dirs = build_directory_recommendations(
                sources,
                brand_domain=brand_domain,
                brand_clause=_serp_brand_match_clause(brand),
                country_iso=country_iso,
                english=english,
                brand_name=brand_name,
                brand_kind=infer_brand_kind([k.keyword for k in (brand.keywords or [])], brand_name),
                max_items=MAX_DIRECTORY_RECOMMENDATIONS,
                progress=lambda step, info: _cb("directories", info),
            )
            cost["dfseo_usd"] += float(dirs["cost"].get("dfseo_usd") or 0)
            cost["ahrefs_units"] += float(dirs["cost"].get("ahrefs_units") or 0)
            warnings.extend(dirs.get("warnings") or [])

        # 4b) Competidores: los 2 más relevantes (arriba en IA, o si la marca va 1ª: rivales que aún ganan en prompts/sitio).
        _progress(db, run, "competitors")
        from app.dashboard.geo_digest_competitors import build_competitor_comparison

        scan_sm = (scan.summary or {}) if scan and isinstance(scan.summary, dict) else {}
        scan_comps = list(scan_sm.get("competitors") or [])
        own_row = next((c for c in scan_comps if isinstance(c, dict) and c.get("is_own_brand")), None)
        ahrefs_cache = brand.ahrefs_cache if isinstance(brand.ahrefs_cache, dict) else {}
        brand_vis_by_prompt: Dict[str, float] = {}
        if scan:
            tallies: Dict[str, List[int]] = {}
            for pid, mentioned in (
                db.query(ScanResult.prompt_id, ScanResult.brand_mentioned).filter(ScanResult.scan_id == scan.id).all()
            ):
                key = str(pid)
                pair = tallies.setdefault(key, [0, 0])
                pair[0] += 1
                if mentioned:
                    pair[1] += 1
            brand_vis_by_prompt = {pid: round(100.0 * m / t, 1) if t else 0.0 for pid, (t, m) in tallies.items()}
        prompt_labels = {str(p.id): (p.text or "").strip() for p in active_analysis_prompts(brand) if (p.text or "").strip()}
        try:
            comps = build_competitor_comparison(
                brand_name=brand_name,
                brand_domain=brand_domain,
                brand_url=brand.url or "",
                brand_visibility=run.visibility_pct,
                brand_avg_position=(own_row or {}).get("avg_position"),
                brand_dr=ahrefs_cache.get("domain_rating"),
                brand_tech=tech,
                brand_sitemap_count=(content.get("meta") or {}).get("sitemap_urls_count"),
                competitors=scan_comps,
                country_iso=country_iso,
                english=english,
                competitors_by_prompt=scan_sm.get("competitors_by_prompt") if isinstance(scan_sm.get("competitors_by_prompt"), dict) else {},
                brand_visibility_by_prompt=brand_vis_by_prompt,
                prompt_labels=prompt_labels,
                progress=lambda step, info: _cb("competitors", {"sub": step, **info}),
            )
        except Exception as e:
            logger.exception("geo-digest competitors failed run=%s", run_id)
            comps = {"items": [], "brand": {}, "meta": {"error": str(e)[:300]}, "cost": {}, "warnings": [f"Competidores: {e}"]}
        cost["dfseo_usd"] += float((comps.get("cost") or {}).get("dfseo_usd") or 0)
        cost["ahrefs_units"] += float((comps.get("cost") or {}).get("ahrefs_units") or 0)
        warnings.extend(comps.get("warnings") or [])

        if tech.get("home_ok") is False:
            try:
                status_i = int(tech.get("home_direct_status") or tech.get("home_status") or 0)
            except (TypeError, ValueError):
                status_i = 0
            reason = site_unreachable_reason(status_i)
            dfs_err = str(tech.get("dfs_fallback_error") or "").strip()
            extra = f"; DataForSEO: {dfs_err}" if dfs_err else ""
            warnings.append(
                f"Home inaccesible ({reason}{extra}): no se enviarán los correos del digest; "
                "se avisó al operador para revisarlo a mano."
            )

        # 5) Persistir items (heredando hecho/descartado por item_key) + progreso vs run anterior
        _progress(db, run, "persist")
        db.query(GeoDigestItem).filter(GeoDigestItem.run_id == run.id).delete(synchronize_session=False)
        fixed: List[Dict[str, Any]] = []

        def _add(kind: str, key: str, title: str, ok: bool, payload: Dict[str, Any]) -> None:
            prev = prev_state.get(key) or {}
            was_ok = bool(prev.get("ok")) if prev else None
            if prev and was_ok is False and ok:
                fixed.append({"kind": kind, "item_key": key, "title": title})
            db.add(
                GeoDigestItem(
                    run_id=run.id,
                    brand_id=brand.id,
                    kind=kind,
                    item_key=key,
                    title=title[:280],
                    ok=ok,
                    payload=payload,
                    done=bool(prev.get("done")) if prev else False,
                    done_at=prev.get("done_at") if prev else None,
                    dismissed=bool(prev.get("dismissed")) if prev else False,
                    include_in_email=bool(prev.get("include_in_email", True)) if prev else True,
                )
            )

        for c in tech_items:
            _add(KIND_TECHNICAL, f"technical:{c['check_id']}", c.get("title") or c["check_id"], bool(c["ok"]), c)
        for r in content["items"]:
            _add(KIND_CONTENT, f"content_gap:{r['keyword_norm']}", r["keyword"], r["status"] == STATUS_COVERED, r)
        for d in dirs["items"]:
            _add(KIND_DIRECTORY, f"directory:{d['host']}", d.get("name") or d["host"], d.get("listed") is True, d)
        for cp in comps["items"]:
            # ok=False mientras el competidor siga arriba: el item “se resuelve” solo cuando la marca lo supera.
            _add(KIND_COMPETITOR, f"competitor:{cp['domain']}", cp.get("name") or cp["domain"], False, cp)

        run.sections = {
            "brand": {"name": brand_name, "domain": brand_domain, "url": brand.url, "country_iso": country_iso, "english": english},
            "technical": {
                "items": tech_items,
                "home_status": tech.get("home_status"),
                "home_ok": tech.get("home_ok"),
                "home_source": tech.get("home_source") or "direct",
                "home_direct_status": tech.get("home_direct_status"),
                "dfs_fallback_error": tech.get("dfs_fallback_error"),
                "sitemap_url": tech.get("sitemap_url"),
            },
            "credibility": {"meta": cred.get("meta") or {}, "articles": cred.get("articles") or []},
            "ugc": ugc,
            "content": {"meta": content.get("meta") or {}, "count": len(content["items"])},
            "directories": {"meta": dirs.get("meta") or {}, "count": len(dirs["items"])},
            "competitors": {"meta": comps.get("meta") or {}, "brand": comps.get("brand") or {}, "count": len(comps["items"])},
            "progress": {"fixed_since_previous": fixed, "previous_run_exists": bool(prev_state)},
            "warnings": warnings,
            "scan": {
                "id": scan.id if scan else None,
                "finished_at": _iso(scan.finished_at) if scan else None,
                "visibility_pct": run.visibility_pct,
            },
        }
        run.cost_summary = cost
        if not should_auto_send:
            db.commit()
            db.refresh(run)
            try:
                from app.dashboard.routes import materialize_dated_playbook

                materialize_dated_playbook(db, brand, serialize_run(run))
                db.refresh(run)
                db.refresh(brand)
            except Exception:
                logger.exception("plan por fechas tras accionables manuales falló run=%s", run_id)
                try:
                    db.rollback()
                except Exception:
                    pass
                run = db.query(GeoDigestRun).filter(GeoDigestRun.id == run_id).first()
                brand = db.query(Brand).filter(Brand.id == brand_id).first()
                if not run or not brand:
                    return
        run.status = STATUS_DONE
        run.error_message = None
        run.step_progress = _step_progress_payload(run, "done", auto_send=should_auto_send)
        run.updated_at = _now()
        db.commit()
        # Asuntos derivados del mail real (con topes por sección), no de todo lo detectado: uno por tema + combinado.
        db.refresh(run)
        try:
            payload = serialize_run(run)
            subject, _html, _text = build_digest_email(payload)
            run.email_subject = subject[:200]
            run.sections = {**(run.sections or {}), "email_subjects": topic_subjects(payload)}
            db.commit()
        except Exception:
            logger.exception("geo-digest subject render failed run=%s", run_id)
            db.rollback()
        try:
            db.refresh(run)
            # El aviso «no pudimos acceder al sitio» solo aplicaba al envío automático.
            # La generación manual (botón de accionables) no manda ese mail.
            if should_auto_send:
                _alert_if_site_unreachable(db, brand, run)
        except Exception:
            logger.exception("geo-digest unreachable alert failed run=%s", run_id)
        try:
            db.refresh(run)
            if run.status == STATUS_DONE and should_auto_send:
                _cron_send_after_generate(db, brand, run)
        except Exception:
            logger.exception("geo-digest auto_send failed run=%s", run_id)
    except Exception as e:
        logger.exception("geo-digest failed run=%s", run_id)
        db.rollback()
        try:
            run = db.query(GeoDigestRun).filter(GeoDigestRun.id == run_id).first()
            if run:
                run.status = STATUS_FAILED
                run.error_message = str(e)[:800]
                run.updated_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
        with _guard:
            _active.discard(run_id)


# ---------------------------------------------------------------------------
# Medición
# ---------------------------------------------------------------------------


def brand_stats(db: Session, brand: Brand) -> Dict[str, Any]:
    """Serie por run: visibilidad, técnicos OK, gaps, directorios faltantes, hechos, mail enviado. Para medir semana a semana."""
    runs = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand.id, GeoDigestRun.status == STATUS_DONE)
        .order_by(GeoDigestRun.created_at.asc())
        .limit(30)
        .all()
    )
    series: List[Dict[str, Any]] = []
    for r in runs:
        items = list(r.items or [])
        tech = [i for i in items if i.kind == KIND_TECHNICAL]
        content = [i for i in items if i.kind == KIND_CONTENT]
        dirs = [i for i in items if i.kind == KIND_DIRECTORY]
        sections = r.sections or {}
        series.append(
            {
                "run_id": r.id,
                "created_at": _iso(r.created_at),
                "visibility_pct": r.visibility_pct,
                "technical_ok": sum(1 for i in tech if i.ok),
                "technical_total": len(tech),
                "content_gaps": sum(1 for i in content if (i.payload or {}).get("status") == STATUS_GAP),
                "content_total": len(content),
                "directories_missing": sum(1 for i in dirs if (i.payload or {}).get("listed") is False),
                "ugc_pending": len(((sections.get("ugc") or {}).get("items")) or []),
                "done": sum(1 for i in items if i.done),
                "fixed_since_previous": len(((sections.get("progress") or {}).get("fixed_since_previous")) or []),
                "email_sent_at": _iso(r.email_sent_at),
            }
        )
    emails_sent = sum(1 for r in runs if r.email_sent_at)
    first_vis = next((s["visibility_pct"] for s in series if s["visibility_pct"] is not None), None)
    last_vis = next((s["visibility_pct"] for s in reversed(series) if s["visibility_pct"] is not None), None)
    return {
        "runs": len(series),
        "emails_sent": emails_sent,
        "visibility_first": first_vis,
        "visibility_last": last_vis,
        "visibility_change": round(last_vis - first_vis, 1) if first_vis is not None and last_vis is not None else None,
        "series": series,
    }


# ---------------------------------------------------------------------------
# Sitio inaccesible (captcha/WAF, timeout, 403…) → no mandar digest al cliente
# ---------------------------------------------------------------------------


def site_unreachable(sections: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """
    Si no pudimos leer la home, los mails del digest son basura (todo “sin datos”).
    None = se puede enviar. Dict con home_status + reason = bloquear envío al cliente.
    """
    tech = (sections or {}).get("technical") or {}
    if tech.get("home_ok") is not False:
        return None
    raw = tech.get("home_status")
    try:
        status = int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        status = 0
    return {"home_status": status, "reason": site_unreachable_reason(status)}


def classify_home_probe(status: int, html: str) -> Dict[str, Any]:
    """200 usable → puede recibir el mail. Sin análisis, sin DataForSEO."""
    from app.dashboard.geo_recommendations import html_looks_blocked

    try:
        code = int(status or 0)
    except (TypeError, ValueError):
        code = 0
    body = (html or "").strip()
    blocked = bool(body) and html_looks_blocked(html or "")
    if code == 200 and body and not blocked:
        return {"status": 200, "can_receive": True, "reason": ""}
    if code == 200 and blocked:
        reason = site_unreachable_reason(200)
    elif code == 200:
        reason = "HTTP 200 pero la home vino vacía"
    else:
        reason = site_unreachable_reason(code)
    return {"status": code, "can_receive": False, "reason": reason}


def dedupe_brand_sites(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Una fila por sitio. www, http/https y la barra final cuentan como la misma web."""
    grouped: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        url = str(row.get("url") or "").strip()
        key = domain_from_brand_url(url) or f"id:{row.get('id')}"
        prev = grouped.get(key)
        if prev is None or _prefer_site_row(row, prev):
            grouped[key] = row
    return list(grouped.values())


def _prefer_site_row(new: Dict[str, Any], old: Dict[str, Any]) -> bool:
    if bool(new.get("is_selected")) != bool(old.get("is_selected")):
        return bool(new.get("is_selected"))
    new_at = new.get("created_at")
    old_at = old.get("created_at")
    if new_at is not None and old_at is not None and new_at != old_at:
        return new_at > old_at
    return False


def probe_brand_sites(
    rows: List[Dict[str, Any]],
    *,
    fetch_fn: Callable[[str], Tuple[int, str]],
    workers: int = 8,
) -> List[Dict[str, Any]]:
    """Una petición por home. No corre el digest."""

    def one(row: Dict[str, Any]) -> Dict[str, Any]:
        url = str(row.get("url") or "").strip()
        base = {"id": row.get("id"), "name": row.get("name") or url or row.get("id") or "", "url": url}
        if not url:
            return {**base, "status": 0, "can_receive": False, "reason": "Sin URL"}
        try:
            status, html = fetch_fn(url)
        except Exception:
            logger.debug("site access probe failed url=%s", url, exc_info=True)
            status, html = 0, ""
        return {**base, **classify_home_probe(status, html)}

    if not rows:
        return []
    pool = min(max(1, workers), len(rows))
    with ThreadPoolExecutor(max_workers=pool) as ex:
        items = list(ex.map(one, rows))
    items.sort(key=lambda r: (bool(r.get("can_receive")), str(r.get("name") or "").casefold()))
    return items


def brand_site_access(db: Session) -> Dict[str, Any]:
    """Marcas de cuentas con acceso activo, una vez por web: ¿la home responde 200 usable?"""
    from app.auth.models import User
    from app.dashboard.geo_recommendations import fetch_home_html
    from app.plans import has_active_subscription_access

    users = db.query(User).all()
    active_owner_ids = {u.id for u in users if has_active_subscription_access(u)}
    selected_ids = {u.active_brand_id for u in users if getattr(u, "active_brand_id", None)}
    rows: List[Dict[str, Any]] = []
    if active_owner_ids:
        brands = (
            db.query(Brand)
            .filter(Brand.user_id.in_(list(active_owner_ids)))
            .order_by(Brand.created_at.desc())
            .all()
        )
        for brand in brands:
            url = (brand.url or "").strip()
            host = domain_from_brand_url(url)
            name = (getattr(brand, "official_name", None) or "").strip() or host or brand.id
            rows.append(
                {
                    "id": brand.id,
                    "name": name,
                    "url": url,
                    "created_at": brand.created_at,
                    "is_selected": brand.id in selected_ids,
                }
            )
    unique = [
        {"id": row["id"], "name": row["name"], "url": row["url"]}
        for row in dedupe_brand_sites(rows)
    ]
    items = probe_brand_sites(unique, fetch_fn=lambda url: fetch_home_html(url, timeout=8))
    ok = sum(1 for item in items if item.get("can_receive"))
    return {"total": len(items), "can_receive": ok, "blocked": len(items) - ok, "brands": items}


# Avisos al operador por sitio inaccesible. Después de 2, esa web no vuelve a generar mail.
UNREACHABLE_ALERTS_PER_SITE = 2


def _brand_ids_for_site(db: Session, brand: Brand) -> List[str]:
    """Marcas cuya URL es la misma web (sin www, esquema ni barra final)."""
    host = domain_from_brand_url(brand.url or "")
    if not host:
        return [brand.id]
    ids = [
        bid
        for bid, url in db.query(Brand.id, Brand.url).all()
        if domain_from_brand_url(url or "") == host
    ]
    return ids or [brand.id]


def prior_unreachable_alert_count(db: Session, brand: Brand, *, exclude_run_id: str = "") -> int:
    """Cuántas veces ya avisamos que esta web no se pudo leer, en corridas anteriores."""
    ids = _brand_ids_for_site(db, brand)
    alerted_at = GeoDigestRun.sections["technical"]["unreachable_alerted_at"].as_string()
    q = db.query(func.count(GeoDigestRun.id)).filter(
        GeoDigestRun.brand_id.in_(ids),
        alerted_at.isnot(None),
        alerted_at != "",
    )
    if exclude_run_id:
        q = q.filter(GeoDigestRun.id != exclude_run_id)
    return int(q.scalar() or 0)


def site_unreachable_reason(status: int) -> str:
    if status == 202:
        return "HTTP 202 (captcha/WAF, p.ej. SiteGround SG Captcha)"
    if status == 200:
        return "HTTP 200 pero el HTML es un challenge/captcha (Cloudflare, SiteGround, etc.)"
    if status in (401, 403):
        return f"HTTP {status} (bloqueado)"
    if status == 429:
        return "HTTP 429 (rate limit / bot challenge)"
    if status in (500, 502, 503, 504):
        return f"HTTP {status} (error del servidor)"
    if status == 0:
        return "sin respuesta (timeout, DNS o TLS)"
    return f"HTTP {status} (home no usable)"


def _mark_unreachable_notice(db: Session, run: GeoDigestRun, sections: Dict[str, Any], tech: Dict[str, Any]) -> None:
    sections["technical"] = tech
    run.sections = sections
    flag_modified(run, "sections")
    run.updated_at = _now()
    db.commit()


def _alert_if_site_unreachable(db: Session, brand: Brand, run: GeoDigestRun, *, intended_to: str = "") -> bool:
    """
    Avisa al operador si no se pudo leer la home. Como máximo UNREACHABLE_ALERTS_PER_SITE
    veces por web; a partir de ahí no sale otro mail. True si el sitio está inaccesible.
    """
    info = site_unreachable(run.sections)
    if not info:
        return False
    sections = dict(run.sections or {})
    tech = dict(sections.get("technical") or {})
    if tech.get("unreachable_alerted_at") or tech.get("unreachable_alert_suppressed_at"):
        return True
    prior = prior_unreachable_alert_count(db, brand, exclude_run_id=run.id)
    if prior >= UNREACHABLE_ALERTS_PER_SITE:
        tech["unreachable_alert_suppressed_at"] = _now().isoformat()
        tech["unreachable_reason"] = info["reason"]
        _mark_unreachable_notice(db, run, sections, tech)
        logger.info(
            "geo-digest unreachable alert suppressed brand=%s prior=%s",
            brand.id,
            prior,
        )
        return True
    from app.auth.email_resend import send_digest_site_unreachable_alert

    brand_meta = sections.get("brand") or {}
    alerted = send_digest_site_unreachable_alert(
        brand_name=(brand_meta.get("name") or brand.official_name or "")[:200],
        brand_url=brand.url or "",
        brand_id=brand.id,
        run_id=run.id,
        home_status=info["home_status"],
        reason=info["reason"],
        owner_email=owner_email_for_brand(db, brand),
        intended_to=intended_to,
        dfs_error=str(tech.get("dfs_fallback_error") or ""),
    )
    if alerted:
        tech["unreachable_alerted_at"] = _now().isoformat()
        tech["unreachable_reason"] = info["reason"]
        _mark_unreachable_notice(db, run, sections, tech)
    return True


def send_digest_email(
    db: Session,
    brand: Brand,
    run_id: str,
    *,
    to_email: str,
    test: bool,
    topic: str = "all",
    as_trial: bool = False,
) -> Dict[str, Any]:
    """
    Envía el mail de un tema (technical | ugc | content | directories), el combinado ("combined")
    o los 4 temas por separado ("all", saltando temas sin pendientes). Registra cada envío en run.email_log.
    """
    from app.auth.email_resend import send_email
    from app.dashboard.geo_digest_email import PAID_ONLY_TOPICS, select_topic_mails

    run = db.query(GeoDigestRun).filter(GeoDigestRun.id == run_id, GeoDigestRun.brand_id == brand.id).first()
    if not run:
        raise ValueError("Digest no encontrado")
    if run.status != STATUS_DONE:
        raise ValueError("El digest todavía no terminó")
    blocked = site_unreachable(run.sections)
    if blocked:
        _alert_if_site_unreachable(db, brand, run, intended_to=to_email)
        now = _now()
        log = list(run.email_log or [])
        log.append(
            {
                "topic": (topic or "all"),
                "to": to_email,
                "test": bool(test),
                "skipped": "site_unreachable",
                "home_status": blocked["home_status"],
                "sent_at": now.isoformat(),
                "subject": "sitio inaccesible: no se envió el digest",
            }
        )
        run.email_log = log[-60:]
        run.updated_at = now
        flag_modified(run, "email_log")
        db.commit()
        db.refresh(run)
        out = serialize_run(run, with_items=False)
        out["sent"] = 0
        out["topics_sent"] = []
        out["skipped"] = True
        out["skipped_reason"] = "site_unreachable"
        out["home_status"] = blocked["home_status"]
        out["alerted"] = True
        return out
    payload = serialize_run(run, previous=_previous_run(db, brand.id, run))
    owner = owner_user_for_brand(db, brand)
    # as_trial solo en tests de admin: el envío real al dueño siempre usa su plan.
    payload = with_recipient_context(payload, owner, as_trial=bool(test and as_trial))

    # Tests (admin) mandan todos los temas. El envío real al dueño respeta trial vs pago.
    paid = True if test else bool((payload.get("recipient") or {}).get("paid", True))
    mails = select_topic_mails(payload, topic, paid=paid)
    if not mails:
        out = serialize_run(run, with_items=False)
        out["sent"] = 0
        out["topics_sent"] = []
        out["skipped"] = True
        if not paid and (topic or "").strip().lower() in PAID_ONLY_TOPICS:
            out["skipped_reason"] = "paid_only"
        return out

    now = _now()
    log = list(run.email_log or [])
    sent = 0
    topics_sent: List[str] = []
    for m in mails:
        ok = send_email(
            to_email,
            m["subject"] if not test else f"[TEST] {m['subject']}",
            m["html"],
            text=m["text"],
            tags=[
                {"name": "template", "value": "geo_digest_test" if test else "geo_digest"},
                {"name": "topic", "value": m["topic"]},
                {"name": "brand_id", "value": brand.id},
            ],
        )
        if not ok:
            if sent == 0:
                raise ValueError("Resend no envió el mail (¿RESEND_API_KEY configurada?)")
            logger.warning("geo-digest: Resend falló para tema %s run=%s", m["topic"], run_id)
            continue
        sent += 1
        topics_sent.append(m["topic"])
        log.append({"topic": m["topic"], "to": to_email, "test": bool(test), "sent_at": now.isoformat(), "subject": m["subject"][:200], "pending": m["pending"]})
    run.email_log = log[-60:]
    if sent:
        if test:
            run.email_test_sent_at = now
        else:
            run.email_sent_at = now
            run.email_to = to_email
        run.updated_at = now
        db.commit()
        db.refresh(run)
    out = serialize_run(run, with_items=False)
    out["sent"] = sent
    out["topics_sent"] = topics_sent
    out["skipped"] = sent == 0
    return out


def owner_user_for_brand(db: Session, brand: Brand):
    from app.auth.models import User

    return db.query(User).filter(User.id == brand.user_id).first()


def owner_email_for_brand(db: Session, brand: Brand) -> str:
    user = owner_user_for_brand(db, brand)
    return (user.email or "").strip() if user else ""


def recent_real_digest_topics(db: Session, brand_id: str) -> List[str]:
    """Temas enviados de verdad (no test), más reciente primero."""
    rows = (
        db.query(GeoDigestRun)
        .filter(GeoDigestRun.brand_id == brand_id)
        .order_by(GeoDigestRun.created_at.desc())
        .limit(12)
        .all()
    )
    out: List[str] = []
    for r in rows:
        for e in reversed(list(r.email_log or [])):
            if not isinstance(e, dict) or e.get("test") or e.get("skipped"):
                continue
            t = str(e.get("topic") or "").strip()
            if t and t not in ("all", "combined"):
                out.append(t)
    return out


def next_digest_topic_for_payload(payload: Dict[str, Any], *, paid: bool, last_topics: List[str]) -> Optional[str]:
    from app.dashboard.geo_digest_email import TOPICS, TRIAL_TOPICS, select_topic_mails

    cycle = list(TOPICS if paid else TRIAL_TOPICS)
    mails = select_topic_mails(payload, "all", paid=paid)
    available = [m["topic"] for m in mails if m.get("topic") in cycle]
    if not available:
        return None
    last = next((t for t in last_topics if t in cycle), None)
    if last is None:
        return available[0]
    start = cycle.index(last) + 1
    ordered = cycle[start:] + cycle[:start]
    for t in ordered:
        if t in available:
            return t
    return available[0]


def _cron_send_after_generate(db: Session, brand: Brand, run: GeoDigestRun) -> None:
    """Un tema por corrida, al dueño, cuando el cron pidió auto_send."""
    owner = owner_user_for_brand(db, brand)
    to_email = (owner.email or "").strip() if owner else ""
    if not to_email or "@" not in to_email:
        logger.warning("geo-digest auto_send: sin email brand=%s", brand.id)
        return
    payload = serialize_run(run, previous=_previous_run(db, brand.id, run))
    payload = with_recipient_context(payload, owner)
    paid = bool((payload.get("recipient") or {}).get("paid", True))
    topic = next_digest_topic_for_payload(payload, paid=paid, last_topics=recent_real_digest_topics(db, brand.id))
    if not topic:
        logger.info("geo-digest auto_send: nada pendiente brand=%s", brand.id)
        return
    send_digest_email(db, brand, run.id, to_email=to_email, test=False, topic=topic)


# Días de ejemplo cuando el admin pide ver el pie de trial (dueño pago / admin).
ADMIN_TRIAL_PREVIEW_DAYS = 8


def trial_preview_recipient(*, days: int = ADMIN_TRIAL_PREVIEW_DAYS) -> Dict[str, Any]:
    return {"is_trial": True, "trial_days_left": int(days), "paid": False}


def recipient_context(user, *, as_trial: bool = False) -> Dict[str, Any]:
    """Contexto del dueño: trial gratis vigente (días + CTA a /pagos) vs plan pago (CTA a accionables)."""
    import math
    from datetime import datetime, timezone

    from app.plans import PLAN_PRUEBA, is_trial_period_expired, stored_plan, trial_end_utc

    if as_trial:
        return trial_preview_recipient()
    if not user or stored_plan(user) != PLAN_PRUEBA or is_trial_period_expired(user):
        return {"is_trial": False, "trial_days_left": None, "paid": True}
    end = trial_end_utc(user)
    now = datetime.now(timezone.utc)
    if end is None:
        days = 0
    else:
        sec = (end - now).total_seconds()
        days = 0 if sec <= 0 else int(math.ceil(sec / 86400.0))
    return {"is_trial": True, "trial_days_left": days, "paid": False}


def with_recipient_context(payload: Dict[str, Any], user, *, as_trial: bool = False) -> Dict[str, Any]:
    out = dict(payload or {})
    out["recipient"] = recipient_context(user, as_trial=as_trial)
    return out
