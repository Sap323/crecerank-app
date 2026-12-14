"""Eventos de auditoría relacionados con prompts (append / configuración sin análisis nuevo)."""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.dashboard.models import Scan

PROMPT_SCAN_AUDIT_ACTIONS = (
    "scan.append_prompt_started",
    "scan.append_prompts_started",
    "scan.append_prompt_completed",
    "scan.prompts_configured",
    "scan.perplexity_backfill_started",
    "scan.perplexity_backfill_completed",
)


def latest_completed_scan_id(
    db: Session,
    brand_id: str,
    *,
    prompt_set: Optional[str] = None,
) -> Optional[str]:
    q = db.query(Scan.id).filter(
        Scan.brand_id == brand_id,
        Scan.finished_at.isnot(None),
        Scan.execution_status == "completed",
    )
    if prompt_set:
        from app.dashboard.prompt_sets import prompt_set_column_equals

        q = q.filter(prompt_set_column_equals(Scan.prompt_set, prompt_set))
    row = q.order_by(Scan.finished_at.desc()).first()
    return row[0] if row else None


def prompt_activity_by_scan_ids(
    db: Session,
    scan_ids: List[str],
    *,
    per_scan_limit: int = 12,
) -> Dict[str, List[dict]]:
    if not scan_ids:
        return {}

    rows = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.resource_type == "scan",
            AuditEvent.resource_id.in_(scan_ids),
            AuditEvent.action.in_(PROMPT_SCAN_AUDIT_ACTIONS),
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(max(50, len(scan_ids) * per_scan_limit * 2))
        .all()
    )
    grouped: Dict[str, List[dict]] = defaultdict(list)
    for e in rows:
        sid = (e.resource_id or "").strip()
        if not sid or len(grouped[sid]) >= per_scan_limit:
            continue
        grouped[sid].append(
            {
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "action": e.action,
                "detail": e.detail if isinstance(e.detail, dict) else None,
            }
        )
    return dict(grouped)
