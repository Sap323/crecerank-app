"""Job diario: recolectar → detectar → deduplicar → puntuar → guardar top N como candidate."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from sqlalchemy.orm import Session

from app.auth.models import User
from app.dashboard.autopilot.config import (
    STATUS_SUGGESTED,
    dedupe_days,
    max_candidates_kept,
    pending_suggestion_pause_at,
    priority_rank_for,
)
from app.dashboard.autopilot.detect import collect_raw_candidates, sort_candidates
from app.dashboard.autopilot.models import AutopilotMemory, AutopilotProject, AutopilotRun
from app.dashboard.models import GeoDigestItem, Scan
from app.plans import user_eligible_for_autopilot
from app.setup.brand_display import brand_display_name
from app.setup.models import AnalysisPrompt, Brand

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def next_project_code(db: Session, brand_id: str) -> str:
    rows = (
        db.query(AutopilotProject.code)
        .filter(AutopilotProject.brand_id == brand_id)
        .all()
    )
    max_n = 0
    for (code,) in rows:
        raw = (code or "").strip().upper()
        if not raw.startswith("PRJ-"):
            continue
        try:
            max_n = max(max_n, int(raw.split("-", 1)[1]))
        except ValueError:
            continue
    return f"PRJ-{max_n + 1}"


def _latest_completed_scan(db: Session, brand_id: str) -> Optional[Scan]:
    return (
        db.query(Scan)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            Scan.execution_status == "completed",
        )
        .order_by(Scan.finished_at.desc())
        .first()
    )


def _visibility_history(db: Session, brand_id: str, limit: int = 6) -> List[Optional[float]]:
    rows = (
        db.query(Scan.visibility_pct)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            Scan.execution_status == "completed",
        )
        .order_by(Scan.finished_at.asc())
        .limit(limit)
        .all()
    )
    return [r[0] for r in rows]


def _scan_count(db: Session, brand_id: str) -> int:
    return (
        db.query(Scan.id)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.isnot(None),
            Scan.execution_status == "completed",
        )
        .count()
    )


def _prompt_labels(db: Session, brand_id: str) -> Dict[str, str]:
    rows = db.query(AnalysisPrompt).filter(AnalysisPrompt.brand_id == brand_id).all()
    return {p.id: (p.text or "")[:200] for p in rows}


def _brand_vis_by_prompt_from_summary(summary: Dict[str, Any]) -> Dict[str, float]:
    """Si el summary no trae visibilidad por prompt, devolvemos vacío (competitor wins usarán 0)."""
    raw = summary.get("brand_visibility_by_prompt")
    if isinstance(raw, dict):
        out: Dict[str, float] = {}
        for k, v in raw.items():
            try:
                out[str(k)] = float(v)
            except (TypeError, ValueError):
                continue
        return out
    return {}


def _brand_vis_from_scan_results(db: Session, scan: Scan) -> Dict[str, float]:
    from collections import defaultdict

    from app.dashboard.models import ScanResult

    rows = db.query(ScanResult).filter(ScanResult.scan_id == scan.id).all()
    by_prompt: Dict[str, List[bool]] = defaultdict(list)
    for r in rows:
        by_prompt[str(r.prompt_id)].append(bool(r.brand_mentioned))
    out: Dict[str, float] = {}
    for pid, mentions in by_prompt.items():
        if not mentions:
            continue
        out[pid] = round(100.0 * sum(1 for m in mentions if m) / len(mentions), 1)
    return out


def _directory_items_for_brand(db: Session, brand_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(GeoDigestItem)
        .filter(
            GeoDigestItem.brand_id == brand_id,
            GeoDigestItem.kind == "directory",
            GeoDigestItem.dismissed.is_(False),
            GeoDigestItem.done.is_(False),
        )
        .order_by(GeoDigestItem.created_at.desc())
        .limit(40)
        .all()
    )
    out: List[Dict[str, Any]] = []
    seen_hosts: Set[str] = set()
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        host = str(payload.get("host") or payload.get("domain") or "").strip().lower()
        if host and host in seen_hosts:
            continue
        if host:
            seen_hosts.add(host)
        out.append(
            {
                "payload": payload,
                "item_key": row.item_key,
                "title": row.title,
            }
        )
    return out


def _memory_blocked_fingerprints(db: Session, brand_id: str) -> Set[str]:
    fps: Set[str] = set()
    mem_rows = (
        db.query(AutopilotMemory)
        .filter(
            AutopilotMemory.brand_id == brand_id,
            AutopilotMemory.kind.in_(("tactic_no_effect", "preference")),
        )
        .all()
    )
    now = _utc_now()
    for mem in mem_rows:
        if mem.expires_at is not None:
            exp = mem.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                continue
        content = mem.content if isinstance(mem.content, dict) else {}
        fp = content.get("fingerprint")
        if fp:
            fps.add(str(fp))
    return fps


def _should_skip_existing_project(row: AutopilotProject, *, since: datetime) -> bool:
    """No reabrir proyectos vivos ni descartados/hechos recientes (salvo refresh de propuestas)."""
    # Se pueden refrescar propuestas aún no tocadas por el operador.
    if row.status in ("candidate", "suggested"):
        return False
    if row.status in (
        "selected",
        "approved_to_run",
        "in_progress",
        "operator_review",
        "waiting_brand_data",
        "waiting_client",
        "client_approved",
        "applied",
        "measuring",
        "todo",
        "waiting_approval",
    ):
        return True
    if row.status == "discarded" and (row.discard_reason or "") == "replaced_by_newer_candidates":
        return False
    created = row.created_at or row.completed_at
    if created is None:
        return True
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if created >= since and row.status in ("done", "discarded", "applied"):
        return True
    return False


def _pending_suggested_count(db: Session, brand_id: str) -> int:
    return (
        db.query(AutopilotProject.id)
        .filter(
            AutopilotProject.brand_id == brand_id,
            AutopilotProject.status.in_(("suggested", "candidate", "selected")),
        )
        .count()
    )


def _snapshot_extras(db: Session, brand: Brand) -> Dict[str, Any]:
    """Datos del snapshot camino (ideas, listados, credibility, own_data) sin romper el cron."""
    try:
        from app.dashboard.admin_camino_geo import camino_geo_snapshot

        snap = camino_geo_snapshot(db, brand.id) or {}
    except Exception:
        logger.exception("autopilot snapshot extras failed brand=%s", brand.id)
        snap = {}
    return {
        "credibility_items": list(snap.get("credibility") or []),
        "ideas": list(snap.get("ideas") or []),
        "own_data_rows": list(snap.get("own_data") or []),
        "ugc_rows": list(snap.get("ugc") or []),
        "social_rows": list(snap.get("social_content") or []),
        "listados": list(snap.get("listados") or []),
        "country": str(snap.get("country") or ""),
    }


def _providers_from_summary(summary: Dict[str, Any]) -> List[str]:
    raw = summary.get("llm_counts")
    if isinstance(raw, dict) and raw:
        return [str(k) for k in raw.keys()]
    return ["chatgpt", "aioverview", "gemini"]


def run_daily_candidates_for_brand(
    db: Session,
    brand: Brand,
    *,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Ciclo diario sin LLM. Escribe/actualiza filas status=candidate (top N).
    No promueve a suggested (eso es la corrida semanal, Fase 1B).
    """
    brand_id = brand.id
    skipped: List[Dict[str, str]] = []
    run = AutopilotRun(
        brand_id=brand_id,
        kind="daily",
        status="running",
        skipped_reasons=[],
    )
    if not dry_run:
        db.add(run)
        db.flush()

    if _pending_suggested_count(db, brand_id) >= pending_suggestion_pause_at():
        msg = "pending_suggestions_pause"
        skipped.append({"reason": msg})
        if not dry_run:
            run.status = "skipped"
            run.skipped_reasons = skipped
            run.finished_at = _utc_now()
            db.commit()
        return {
            "brand_id": brand_id,
            "skipped": True,
            "reason": msg,
            "candidates": 0,
            "run_id": None if dry_run else run.id,
        }

    scan = _latest_completed_scan(db, brand_id)
    if not scan:
        skipped.append({"reason": "no_completed_scan"})
        if not dry_run:
            run.status = "skipped"
            run.skipped_reasons = skipped
            run.finished_at = _utc_now()
            db.commit()
        return {
            "brand_id": brand_id,
            "skipped": True,
            "reason": "no_completed_scan",
            "candidates": 0,
            "run_id": None if dry_run else run.id,
        }

    summary = scan.summary if isinstance(scan.summary, dict) else {}
    display = brand_display_name(db, brand, scan)
    brand_names = [n for n in [display, getattr(brand, "official_name", None)] if n]
    by_pc = summary.get("competitors_by_prompt") if isinstance(summary.get("competitors_by_prompt"), dict) else {}
    comps = summary.get("competitors") if isinstance(summary.get("competitors"), list) else []
    brand_vis = _brand_vis_by_prompt_from_summary(summary)
    if not brand_vis:
        brand_vis = _brand_vis_from_scan_results(db, scan)

    extras = _snapshot_extras(db, brand)
    directory_items = _directory_items_for_brand(db, brand_id)
    # Listados citados del snapshot (prioridad 1) se suman como oportunidades.
    for row in extras.get("listados") or []:
        if isinstance(row, dict):
            directory_items.append(row)

    raw = collect_raw_candidates(
        brand_url=brand.url or "",
        brand_names=brand_names,
        geo_cache=getattr(scan, "geo_recommendations_cache", None),
        competitors=comps,
        competitors_by_prompt=by_pc,
        brand_visibility_by_prompt=brand_vis,
        prompt_labels=_prompt_labels(db, brand_id),
        providers=_providers_from_summary(summary),
        directory_items=directory_items,
        visibility_history=_visibility_history(db, brand_id),
        scan_count=_scan_count(db, brand_id),
        credibility_items=extras.get("credibility_items") or [],
        ideas=extras.get("ideas") or [],
        own_data_rows=extras.get("own_data_rows") or [],
        ugc_rows=extras.get("ugc_rows") or [],
        social_rows=extras.get("social_rows") or [],
        country=str(extras.get("country") or ""),
    )

    since = _utc_now() - timedelta(days=dedupe_days())
    memory_blocked = _memory_blocked_fingerprints(db, brand_id)
    by_fingerprint = {
        p.fingerprint: p
        for p in db.query(AutopilotProject).filter(AutopilotProject.brand_id == brand_id).all()
        if p.fingerprint
    }

    kept: List[Dict[str, Any]] = []
    for cand in raw:
        fp = cand.get("fingerprint") or ""
        if not fp:
            skipped.append({"reason": "missing_fingerprint", "title": cand.get("title") or ""})
            continue
        if fp in memory_blocked:
            skipped.append({"reason": "memory_block", "fingerprint": fp, "title": cand.get("title") or ""})
            continue
        existing = by_fingerprint.get(fp)
        if existing is not None and _should_skip_existing_project(existing, since=since):
            skipped.append(
                {
                    "reason": "dedupe_existing",
                    "fingerprint": fp,
                    "status": existing.status,
                    "title": cand.get("title") or "",
                }
            )
            continue
        kept.append(cand)

    # Dedup dentro del batch: mejor score gana
    by_fp: Dict[str, Dict[str, Any]] = {}
    for cand in kept:
        fp = cand["fingerprint"]
        prev = by_fp.get(fp)
        if prev is None or float(cand.get("score") or 0) > float(prev.get("score") or 0):
            by_fp[fp] = cand
    ranked = sort_candidates(list(by_fp.values()))
    top_n = ranked[: max_candidates_kept()]

    if dry_run:
        return {
            "brand_id": brand_id,
            "skipped": False,
            "candidates_considered": len(raw),
            "candidates": len(top_n),
            "top": [
                {
                    "title": c.get("title"),
                    "type": c.get("type"),
                    "priority_rank": c.get("priority_rank"),
                    "score": c.get("score"),
                    "fingerprint": c.get("fingerprint"),
                }
                for c in top_n
            ],
            "skipped_reasons": skipped,
            "run_id": None,
        }

    top_fps = {c["fingerprint"] for c in top_n}
    for fp, row in list(by_fingerprint.items()):
        if row.status in ("candidate", "suggested") and fp not in top_fps:
            row.status = "discarded"
            row.discard_reason = "replaced_by_newer_candidates"
            row.completed_at = _utc_now()

    created = 0
    updated = 0
    code_counter = None
    for cand in top_n:
        fp = cand["fingerprint"]
        row = by_fingerprint.get(fp)
        if row is None:
            if code_counter is None:
                code_counter = int(next_project_code(db, brand_id).split("-", 1)[1])
            else:
                code_counter += 1
            row = AutopilotProject(
                brand_id=brand_id,
                code=f"PRJ-{code_counter}",
                type=cand["type"],
                status=STATUS_SUGGESTED,
                title=str(cand.get("title") or "Proyecto")[:280],
                fingerprint=fp,
                source="nightly",
            )
            db.add(row)
            db.flush()
            by_fingerprint[fp] = row
            created += 1
        else:
            updated += 1
        row.type = cand["type"]
        row.status = STATUS_SUGGESTED
        row.title = str(cand.get("title") or row.title)[:280]
        row.why_now = cand.get("why_now")
        row.evidence = cand.get("evidence")
        row.score = cand.get("score")
        row.score_breakdown = cand.get("score_breakdown")
        row.priority_rank = int(
            cand.get("priority_rank") or priority_rank_for(str(cand.get("type") or ""))
        )
        row.source_check_id = cand.get("source_check_id")
        row.listado_url = cand.get("listado_url")
        row.discard_reason = None
        row.completed_at = None

    run.candidates_considered = len(raw)
    run.suggested_count = len(top_n)
    run.skipped_reasons = skipped[:80]
    run.status = "completed"
    run.finished_at = _utc_now()
    db.commit()

    return {
        "brand_id": brand_id,
        "skipped": False,
        "candidates_considered": len(raw),
        "candidates": len(top_n),
        "created": created,
        "updated": updated,
        "run_id": run.id,
        "skipped_reasons_count": len(skipped),
    }


def brands_eligible_for_autopilot(db: Session) -> List[Brand]:
    """Marcas cuyo dueño tiene plan Profesional+ (o admin)."""
    brands = db.query(Brand).all()
    owners = {
        u.id: u
        for u in db.query(User).filter(User.id.in_({b.user_id for b in brands})).all()
    }
    out: List[Brand] = []
    for b in brands:
        owner = owners.get(b.user_id)
        if owner and user_eligible_for_autopilot(owner):
            out.append(b)
    return out


def run_daily_candidates_cron(
    db: Session,
    *,
    dry_run: bool = False,
    brand_id: Optional[str] = None,
    limit: Optional[int] = None,
) -> Dict[str, Any]:
    brands = brands_eligible_for_autopilot(db)
    if brand_id:
        brands = [b for b in brands if b.id == brand_id]
    if limit is not None:
        brands = brands[: max(0, int(limit))]

    results: List[Dict[str, Any]] = []
    for brand in brands:
        try:
            results.append(run_daily_candidates_for_brand(db, brand, dry_run=dry_run))
        except Exception as exc:
            logger.exception("autopilot daily candidates failed brand=%s", brand.id)
            try:
                db.rollback()
            except Exception:
                pass
            results.append({"brand_id": brand.id, "error": str(exc)[:400]})

    return {
        "ok": True,
        "dry_run": dry_run,
        "brands": len(brands),
        "results": results,
    }
