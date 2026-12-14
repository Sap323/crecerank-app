"""Acciones que el piloto no puede aplicar: las marca el operador a mano."""
from __future__ import annotations

from typing import Any, Dict

OWNER_ONLY_NOTE = (
    "Importante: esto lo tienes que hacer tú (o tu equipo) en el sitio. "
    "El piloto automático no puede aplicarlo."
)


def is_owner_only(item: Dict[str, Any] | None = None, *, owner_only: bool = False) -> bool:
    """Solo el flag explícito cuenta (sin heurística por id/título)."""
    if owner_only:
        return True
    if isinstance(item, dict) and item.get("owner_only"):
        return True
    return False


def mark_owner_only(item: Dict[str, Any]) -> Dict[str, Any]:
    """Si el ítem ya viene con owner_only, adjunta la nota al result."""
    row = dict(item or {})
    flagged = bool(row.get("owner_only"))
    row["owner_only"] = flagged
    if not flagged:
        return row
    result = str(row.get("result") or "").strip()
    if OWNER_ONLY_NOTE.lower() not in result.lower():
        row["result"] = f"{result}\n\n{OWNER_ONLY_NOTE}".strip() if result else OWNER_ONLY_NOTE
    return row
