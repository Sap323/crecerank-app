"""
Escritura de auditoría en transacción independiente (no revierte con el request principal).
"""
from __future__ import annotations

import logging
from typing import Any, List, Optional

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.audit.models import AuditEvent
from app.audit.memory import is_memory_pressure, merge_memory_into_detail
from app.audit.sanitize import sanitize_detail

logger = logging.getLogger(__name__)

# Categorías donde el RSS ayuda a explicar picos en Render (scans, workers, etc.)
_MEMORY_CATEGORIES = frozenset({"scan", "system"})


def record_audit_event(
    *,
    category: str,
    action: str,
    actor_user_id: Optional[str] = None,
    subject_user_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    detail: Optional[Any] = None,
) -> None:
    """
    Persiste un evento de auditoría. Usa sesión propia + commit inmediato.
    Fallos aquí no deben tumbar la operación principal (solo log).
    """
    cat = (category or "system")[:32]
    act = (action or "unknown")[:96]
    detail_payload = detail
    if cat in _MEMORY_CATEGORIES:
        detail_payload = merge_memory_into_detail(detail)
    safe_detail = sanitize_detail(detail_payload)
    pressure = (
        cat in _MEMORY_CATEGORIES
        and isinstance(safe_detail, dict)
        and is_memory_pressure(safe_detail)
    )

    db: Session = SessionLocal()
    try:
        ev = AuditEvent(
            category=cat,
            action=act,
            actor_user_id=actor_user_id,
            subject_user_id=subject_user_id,
            resource_type=(resource_type[:32] if resource_type else None),
            resource_id=(resource_id[:36] if resource_id else None),
            detail=safe_detail,
        )
        db.add(ev)
        db.commit()
        if pressure:
            _record_memory_pressure(
                triggering_category=cat,
                triggering_action=act,
                resource_type=resource_type,
                resource_id=resource_id,
                snapshot=safe_detail,
            )
    except Exception:
        logger.warning("No se pudo escribir audit_events (category=%s action=%s)", cat, act, exc_info=True)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def _record_memory_pressure(
    *,
    triggering_category: str,
    triggering_action: str,
    resource_type: Optional[str],
    resource_id: Optional[str],
    snapshot: dict,
) -> None:
    """Evento dedicado cuando RSS ≥90% del límite configurado (MEMORY_LIMIT_MB)."""
    db: Session = SessionLocal()
    try:
        ev = AuditEvent(
            category="system",
            action="memory.pressure",
            resource_type=(resource_type[:32] if resource_type else None),
            resource_id=(resource_id[:36] if resource_id else None),
            detail=sanitize_detail(
                {
                    "trigger_category": triggering_category,
                    "trigger_action": triggering_action,
                    "rss_mb": snapshot.get("rss_mb"),
                    "memory_pct": snapshot.get("memory_pct"),
                    "memory_limit_mb": snapshot.get("memory_limit_mb"),
                }
            ),
        )
        db.add(ev)
        db.commit()
    except Exception:
        logger.warning(
            "No se pudo escribir memory.pressure (trigger=%s/%s)",
            triggering_category,
            triggering_action,
            exc_info=True,
        )
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def list_audit_events_admin(
    db: Session,
    *,
    limit: int = 50,
    offset: int = 0,
    category: Optional[str] = None,
    high_memory_only: bool = False,
) -> List[AuditEvent]:
    q = db.query(AuditEvent).order_by(AuditEvent.created_at.desc())
    if category and category.strip():
        q = q.filter(AuditEvent.category == category.strip()[:32])
    rows = q.offset(max(0, offset)).limit(min(500, max(1, limit * 4 if high_memory_only else limit))).all()
    if not high_memory_only:
        return rows[: min(100, max(1, limit))]
    filtered: List[AuditEvent] = []
    for e in rows:
        if _event_is_high_memory(e):
            filtered.append(e)
        if len(filtered) >= min(100, max(1, limit)):
            break
    return filtered


def _event_is_high_memory(event: AuditEvent) -> bool:
    if event.action == "memory.pressure":
        return True
    d = event.detail if isinstance(event.detail, dict) else {}
    pct = d.get("memory_pct")
    if isinstance(pct, (int, float)) and int(pct) >= 90:
        return True
    return False


def audit_event_memory_fields(detail: Optional[dict]) -> dict:
    """Campos planos para la UI admin (extraídos de detail JSONB)."""
    if not isinstance(detail, dict):
        return {}
    out = {}
    for key in ("rss_mb", "memory_pct", "memory_limit_mb"):
        v = detail.get(key)
        if v is not None:
            out[key] = v
    if event_trigger := detail.get("trigger_action"):
        out["trigger_action"] = event_trigger
    return out
