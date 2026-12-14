"""Cron HTTP Autopilot (diario). Gate: AUTOPILOT_CRON_ENABLED=1."""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.dashboard.autopilot.candidates import run_daily_candidates_cron
from app.dashboard.autopilot.config import autopilot_cron_enabled, autopilot_paused_globally

logger = logging.getLogger(__name__)


def run_autopilot_daily_cron(
    db: Session,
    *,
    dry_run: bool = False,
    brand_id: Optional[str] = None,
    limit: Optional[int] = None,
    force: bool = False,
) -> Dict[str, Any]:
    if autopilot_paused_globally() and not force:
        return {"ok": True, "skipped": True, "reason": "AUTOPILOT_PAUSED=1"}
    if not force and not autopilot_cron_enabled():
        return {
            "ok": True,
            "skipped": True,
            "reason": "Set AUTOPILOT_CRON_ENABLED=1 to run Autopilot daily candidates",
        }
    result = run_daily_candidates_cron(
        db, dry_run=dry_run, brand_id=brand_id, limit=limit
    )
    logger.info(
        "autopilot daily cron brands=%s dry_run=%s",
        result.get("brands"),
        dry_run,
    )
    return result
