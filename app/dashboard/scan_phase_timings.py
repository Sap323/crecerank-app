"""Tiempos por fase de un análisis (persistidos en scan.summary['phase_timings'])."""
from __future__ import annotations

import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, Optional

from sqlalchemy.orm.attributes import flag_modified

from app.dashboard.models import Scan


class ScanPhaseTimer:
    def __init__(self) -> None:
        self._ms: Dict[str, int] = {}

    def set_ms(self, key: str, ms: int) -> None:
        if ms >= 0:
            self._ms[key] = int(ms)

    @contextmanager
    def phase(self, key: str) -> Iterator[None]:
        t0 = time.monotonic()
        try:
            yield
        finally:
            self.set_ms(key, int((time.monotonic() - t0) * 1000))

    def as_dict(self) -> Dict[str, int]:
        return dict(self._ms)


def queue_wait_ms(scan: Scan) -> Optional[int]:
    started = getattr(scan, "started_at", None)
    run_started = getattr(scan, "run_started_at", None)
    if not started or not run_started:
        return None
    try:
        delta = run_started - started
        sec = delta.total_seconds()
        if sec < 0:
            return None
        return int(sec * 1000)
    except Exception:
        return None


def persist_phase_timings(db, scan: Scan, timings: Dict[str, int]) -> None:
    if not timings:
        return
    sm = dict(scan.summary) if isinstance(scan.summary, dict) else {}
    sm["phase_timings"] = {k: int(v) for k, v in timings.items() if v is not None and int(v) >= 0}
    sm["phase_timings_recorded_at"] = datetime.now(timezone.utc).isoformat()
    scan.summary = sm
    flag_modified(scan, "summary")
    db.commit()
    db.refresh(scan)


def merge_summary_preserving_activity_snapshots(old_summary: Optional[dict], new_summary: dict) -> dict:
    """No borrar cloro_async ni phase_timings al recomputar summary."""
    out = dict(new_summary)
    if not isinstance(old_summary, dict):
        return out
    if isinstance(old_summary.get("cloro_async"), dict):
        out["cloro_async"] = old_summary["cloro_async"]
    if isinstance(old_summary.get("phase_timings"), dict):
        out["phase_timings"] = old_summary["phase_timings"]
    if old_summary.get("phase_timings_recorded_at"):
        out["phase_timings_recorded_at"] = old_summary["phase_timings_recorded_at"]
    if old_summary.get("runs_per_llm") is not None and out.get("runs_per_llm") is None:
        out["runs_per_llm"] = old_summary["runs_per_llm"]
    if isinstance(old_summary.get("corpus_prompts"), list):
        out["corpus_prompts"] = old_summary["corpus_prompts"]
    return out
