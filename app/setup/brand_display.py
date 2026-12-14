"""Nombre visible de marca: oficial > inferencia IA en scan > heurística de dominio."""
from __future__ import annotations

from typing import Dict, Iterable, Optional

from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.dashboard.geo_recommendations import _primary_brand_name
from app.dashboard.models import Scan
from app.setup.models import Brand


def _ai_name_from_summary(summary: object) -> Optional[str]:
    if not isinstance(summary, dict):
        return None
    ai = summary.get("brand_display_name_ai")
    if isinstance(ai, str) and ai.strip():
        return ai.strip()[:200]
    return None


def _names_from_summary_rows(rows) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for bid, summary in rows:
        if bid in out:
            continue
        ai = _ai_name_from_summary(summary)
        if ai:
            out[bid] = ai
    return out


def latest_ai_display_names_for_brands(db: Session, brand_ids: Iterable[str]) -> Dict[str, str]:
    """Último brand_display_name_ai por marca. Solo el scan más reciente de cada una."""
    ids = [bid for bid in brand_ids if bid]
    if not ids:
        return {}
    try:
        dialect = db.get_bind().dialect.name
    except Exception:
        dialect = ""
    if dialect == "postgresql":
        ai_text = Scan.summary["brand_display_name_ai"].astext
        rows = (
            db.query(Scan.brand_id, ai_text)
            .filter(
                Scan.brand_id.in_(ids),
                Scan.finished_at.isnot(None),
                ai_text.isnot(None),
                func.trim(ai_text) != "",
            )
            .distinct(Scan.brand_id)
            .order_by(Scan.brand_id, Scan.started_at.desc())
            .all()
        )
        out: Dict[str, str] = {}
        for bid, ai in rows:
            if isinstance(ai, str) and ai.strip():
                out[bid] = ai.strip()[:200]
        return out
    latest = (
        db.query(Scan.brand_id.label("brand_id"), func.max(Scan.started_at).label("started_at"))
        .filter(Scan.brand_id.in_(ids), Scan.finished_at.isnot(None))
        .group_by(Scan.brand_id)
        .subquery()
    )
    rows = (
        db.query(Scan.brand_id, Scan.summary)
        .join(
            latest,
            and_(Scan.brand_id == latest.c.brand_id, Scan.started_at == latest.c.started_at),
        )
        .all()
    )
    return _names_from_summary_rows(rows)


def brand_display_name(
    db: Session,
    brand: Brand,
    scan: Optional[Scan] = None,
    *,
    ai_name: Optional[str] = None,
    ai_resolved: bool = False,
) -> str:
    """
    Nombre para UI (sidebar, competidores, dashboard): nombre oficial (perfil) >
    inferencia OpenAI en summary > heurística (_primary_brand_name).
    `ai_resolved` evita otra consulta cuando el caller ya buscó el nombre de IA.
    """
    off = getattr(brand, "official_name", None)
    if isinstance(off, str) and off.strip():
        return off.strip()[:200]
    if scan is not None:
        ai = _ai_name_from_summary(scan.summary)
        if ai:
            return ai
    if ai_name and ai_name.strip():
        return ai_name.strip()[:200]
    if scan is None and not ai_resolved:
        last = (
            db.query(Scan)
            .filter(Scan.brand_id == brand.id, Scan.finished_at.isnot(None))
            .order_by(Scan.started_at.desc())
            .first()
        )
        if last:
            ai = _ai_name_from_summary(last.summary)
            if ai:
                return ai
    return _primary_brand_name(brand)
