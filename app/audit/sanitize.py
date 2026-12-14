"""
Sanitización de payloads antes de persistir en auditoría.
No guardar secretos, tokens ni cuerpos de respuesta LLM completos.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Union

# Claves que nunca deben persistirse (case-insensitive match en cualquier nivel)
_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|pwd|secret|token|api[_-]?key|authorization|cookie|"
    r"set-cookie|bearer|refresh|id_token|access_token|client_secret|"
    r"openai|cloro|resend|stripe|webhook)",
    re.I,
)

_MAX_STRING_LEN = 500
_MAX_DEPTH = 6
_MAX_JSON_BYTES = 4000


def _redact_key(key: str) -> bool:
    return bool(key and _SENSITIVE_KEY_RE.search(key))


def sanitize_detail(data: Optional[Any]) -> Optional[Dict[str, Any]]:
    """
    Devuelve un dict JSON-serializable seguro para audit_events.detail.
    Listas se convierten en dict con claves numéricas o se truncan.
    """
    if data is None:
        return None
    out = _sanitize_value(data, depth=0)
    if out is None:
        return None
    if not isinstance(out, dict):
        return {"value": out}
    # Tamaño total acotado
    try:
        raw = json.dumps(out, ensure_ascii=False, default=str)
        if len(raw.encode("utf-8")) > _MAX_JSON_BYTES:
            return {"_truncated": True, "preview": raw[: _MAX_JSON_BYTES - 200] + "…"}
    except (TypeError, ValueError):
        return {"_error": "unserializable"}
    return out


def _sanitize_value(val: Any, depth: int) -> Any:
    if depth > _MAX_DEPTH:
        return "[DEPTH]"
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        if isinstance(val, float) and (val != val):  # NaN
            return None
        return val
    if isinstance(val, str):
        s = val.strip()
        if len(s) > _MAX_STRING_LEN:
            return s[: _MAX_STRING_LEN] + "…"
        return s
    if isinstance(val, dict):
        out: Dict[str, Any] = {}
        for k, v in val.items():
            sk = str(k) if k is not None else ""
            if _redact_key(sk):
                out[sk] = "[REDACTED]"
            else:
                out[sk] = _sanitize_value(v, depth + 1)
        return out
    if isinstance(val, (list, tuple)):
        # Limitar ítems para evitar volcados enormes
        items: List[Any] = []
        for i, x in enumerate(val[:30]):
            items.append(_sanitize_value(x, depth + 1))
        if len(val) > 30:
            items.append(f"…+{len(val) - 30} more")
        return {"_list": items}
    return str(val)[:_MAX_STRING_LEN]
