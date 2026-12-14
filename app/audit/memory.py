"""
Memoria del proceso (RSS) para correlacionar picos de Render con eventos de auditoría.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

_MEMORY_PRESSURE_PCT = 90


def memory_limit_mb() -> int:
    raw = (os.environ.get("MEMORY_LIMIT_MB") or "2048").strip()
    try:
        return max(128, int(raw))
    except ValueError:
        return 2048


def process_rss_mb() -> Optional[float]:
    """RSS actual del proceso en MB. En Linux (Render) lee /proc/self/status."""
    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024, 1)
    except (OSError, ValueError, IndexError):
        pass
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF)
        if sys.platform == "darwin":
            return round(usage.ru_maxrss / (1024 * 1024), 1)
        return round(usage.ru_maxrss / 1024, 1)
    except Exception:
        return None


def memory_snapshot() -> Dict[str, Any]:
    limit = memory_limit_mb()
    rss = process_rss_mb()
    pct: Optional[int] = None
    if rss is not None and limit > 0:
        pct = min(100, int(round(100 * rss / limit)))
    out: Dict[str, Any] = {"memory_limit_mb": limit}
    if rss is not None:
        out["rss_mb"] = rss
    if pct is not None:
        out["memory_pct"] = pct
    return out


def merge_memory_into_detail(detail: Optional[Any]) -> Dict[str, Any]:
    base = dict(detail) if isinstance(detail, dict) else {}
    base.update(memory_snapshot())
    return base


def is_memory_pressure(snapshot: Dict[str, Any]) -> bool:
    pct = snapshot.get("memory_pct")
    return isinstance(pct, (int, float)) and int(pct) >= _MEMORY_PRESSURE_PCT
