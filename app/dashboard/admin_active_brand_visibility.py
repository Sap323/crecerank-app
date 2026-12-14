"""Visibilidad IA de todas las marcas de usuarios con acceso activo (toda la plataforma)."""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.models import User
from app.dashboard.models import Scan
from app.plans import has_active_subscription_access, stored_plan, user_is_paid_or_admin
from app.setup.brand_display import brand_display_name, latest_ai_display_names_for_brands
from app.setup.models import AnalysisPrompt, Brand

HISTORY_LIMIT = 12


def visibility_delta(current: Optional[float], previous: Optional[float]) -> Optional[float]:
    if current is None or previous is None:
        return None
    return round(float(current) - float(previous), 1)


def _scan_errored(summary: object) -> bool:
    return isinstance(summary, dict) and bool(summary.get("error"))


def _round_pct(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def _mention_counts(summary: object) -> tuple[Optional[int], Optional[int]]:
    if not isinstance(summary, dict):
        return None, None
    mentioned = summary.get("prompts_with_mention")
    total = summary.get("total_prompts")
    try:
        mentioned_i = int(mentioned) if mentioned is not None else None
    except (TypeError, ValueError):
        mentioned_i = None
    try:
        total_i = int(total) if total is not None else None
    except (TypeError, ValueError):
        total_i = None
    return mentioned_i, total_i


def _host_from_url(url: object) -> str:
    raw = str(url or "").strip()
    raw = raw.replace("https://", "").replace("http://", "").split("/")[0]
    return raw or "—"


def _history_points(scans_desc: list[Scan]) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    for scan in reversed(scans_desc):
        pct = _round_pct(scan.visibility_pct)
        if pct is None:
            continue
        points.append(
            {
                "scan_id": scan.id,
                "started_at": scan.started_at.isoformat() if scan.started_at else None,
                "visibility_pct": pct,
            }
        )
    return points


def list_active_brand_visibility(
    db: Session,
    *,
    history_limit: int = HISTORY_LIMIT,
    paid_or_admin_only: bool = False,
) -> dict[str, Any]:
    limit = max(2, min(20, int(history_limit or HISTORY_LIMIT)))
    users = db.query(User).all()
    eligible = [u for u in users if has_active_subscription_access(u)]
    if paid_or_admin_only:
        eligible = [u for u in eligible if user_is_paid_or_admin(u)]
    owners = {u.id: u for u in eligible}
    if not owners:
        return {"brands": [], "count": 0}

    brands = (
        db.query(Brand)
        .filter(Brand.user_id.in_(list(owners)))
        .order_by(Brand.created_at.desc())
        .all()
    )
    if not brands:
        return {"brands": [], "count": 0}

    brand_ids = [b.id for b in brands]
    rn = func.row_number().over(
        partition_by=Scan.brand_id,
        order_by=Scan.started_at.desc(),
    ).label("rn")
    ranked = (
        db.query(Scan, rn)
        .filter(
            Scan.brand_id.in_(brand_ids),
            Scan.finished_at.isnot(None),
            Scan.visibility_pct.isnot(None),
        )
        .subquery()
    )
    scan_rows = (
        db.query(Scan)
        .join(ranked, Scan.id == ranked.c.id)
        .filter(ranked.c.rn <= limit)
        .order_by(Scan.brand_id, Scan.started_at.desc())
        .all()
    )

    by_brand: dict[str, list[Scan]] = {bid: [] for bid in brand_ids}
    for scan in scan_rows:
        if _scan_errored(scan.summary):
            continue
        bucket = by_brand.get(scan.brand_id)
        if bucket is not None and len(bucket) < limit:
            bucket.append(scan)

    prompt_rows = (
        db.query(AnalysisPrompt.brand_id, func.count(AnalysisPrompt.id))
        .filter(
            AnalysisPrompt.brand_id.in_(brand_ids),
            AnalysisPrompt.deleted_at.is_(None),
            AnalysisPrompt.included_in_scan.is_(True),
            func.trim(AnalysisPrompt.text) != "",
        )
        .group_by(AnalysisPrompt.brand_id)
        .all()
    )
    prompt_count_by_brand = {bid: int(n) for bid, n in prompt_rows}

    ai_names = latest_ai_display_names_for_brands(db, brand_ids)
    cards: list[dict[str, Any]] = []
    for brand in brands:
        owner = owners.get(brand.user_id)
        history = by_brand.get(brand.id) or []
        latest = history[0] if history else None
        previous = history[1] if len(history) > 1 else None
        current_pct = _round_pct(latest.visibility_pct) if latest else None
        previous_pct = _round_pct(previous.visibility_pct) if previous else None
        mentioned, total = _mention_counts(latest.summary if latest else None)
        cards.append(
            {
                "brand_id": brand.id,
                "name": brand_display_name(db, brand, latest, ai_name=ai_names.get(brand.id)),
                "url": brand.url,
                "host": _host_from_url(brand.url),
                "country_iso": brand.country_iso,
                "owner_email": getattr(owner, "email", None),
                "owner_plan": stored_plan(owner) if owner else None,
                "visibility_pct": current_pct,
                "previous_visibility_pct": previous_pct,
                "delta_pp": visibility_delta(current_pct, previous_pct),
                "prompt_count": prompt_count_by_brand.get(brand.id, 0),
                "mentioned_prompts": mentioned,
                "total_prompts": total,
                "scan_count": len(history),
                "last_scan_at": latest.started_at.isoformat() if latest and latest.started_at else None,
                "history": _history_points(history),
            }
        )

    cards.sort(
        key=lambda row: (
            row["visibility_pct"] is None,
            -(row["visibility_pct"] if row["visibility_pct"] is not None else 0),
            (row["name"] or "").lower(),
        )
    )
    return {"brands": cards, "count": len(cards)}
