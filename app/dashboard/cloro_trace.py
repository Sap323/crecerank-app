"""Helpers compartidos Cloro (evita import circular cloro_api ↔ cloro_async)."""
from __future__ import annotations

from typing import Any, Optional


def cloro_header_request_id(headers: Any) -> Optional[str]:
    if headers is None:
        return None
    try:
        items = headers.multi_items() if hasattr(headers, "multi_items") else list(headers.items())
    except Exception:
        return None
    for k, v in items:
        if str(k).lower() == "x-request-id" and v:
            return str(v).split(",")[0].strip()
    return None
