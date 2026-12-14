"""Cap JSON payloads returned to MCP clients."""
from __future__ import annotations

from typing import Any

_MAX_LIST = 40
_MAX_STR = 4000
_MAX_DEPTH = 8


def compact_json(value: Any, depth: int = 0) -> Any:
    if depth > _MAX_DEPTH:
        return None
    if isinstance(value, str):
        if len(value) > _MAX_STR:
            return value[:_MAX_STR] + "…"
        return value
    if isinstance(value, dict):
        out = {}
        for i, (k, v) in enumerate(value.items()):
            if i >= 80:
                out["_truncated_keys"] = True
                break
            out[str(k)[:80]] = compact_json(v, depth + 1)
        return out
    if isinstance(value, list):
        sliced = value[:_MAX_LIST]
        out = [compact_json(x, depth + 1) for x in sliced]
        if len(value) > _MAX_LIST:
            out.append({"_truncated": True, "omitted": len(value) - _MAX_LIST})
        return out
    if isinstance(value, tuple):
        return compact_json(list(value), depth)
    return value
