"""Dos análisis por marca: prompts y scans primarios o secundarios.

El set queda fijo en el scan al encolarlo. Las superficies de cliente (digest,
mails, plan de contenido) leen solo el primario. El set secundario es de plan admin.
"""
from __future__ import annotations

from typing import Iterable

from app.plans import PLAN_ADMIN, effective_plan

PROMPT_SET_PRIMARY = "primary"
PROMPT_SET_SECONDARY = "secondary"


def normalize_prompt_set(value, *, allow_secondary: bool = True) -> str:
    raw = str(value or "").strip().lower()
    if allow_secondary and raw == PROMPT_SET_SECONDARY:
        return PROMPT_SET_SECONDARY
    return PROMPT_SET_PRIMARY


def prompt_set_of(row) -> str:
    return normalize_prompt_set(getattr(row, "prompt_set", None), allow_secondary=True)


def viewer_may_use_secondary(user) -> bool:
    if not user:
        return False
    return effective_plan(user) == PLAN_ADMIN


def prompt_set_for_request(user, raw) -> str:
    return normalize_prompt_set(raw, allow_secondary=viewer_may_use_secondary(user))


def prompt_set_column_equals(column, prompt_set: str):
    return column == normalize_prompt_set(prompt_set)


def filter_prompts_for_execution(
    prompts: Iterable,
    *,
    prompt_set: str,
    unlimited: bool,
    max_slots: int,
) -> list:
    """Prompts incluidos, con texto, del set pedido. Sin tope si unlimited (plan admin)."""
    wanted = normalize_prompt_set(prompt_set)
    ordered = sorted(prompts or [], key=lambda p: getattr(p, "order", 0))
    selected = [
        p
        for p in ordered
        if getattr(p, "deleted_at", None) is None
        and getattr(p, "included_in_scan", False)
        and (getattr(p, "text", None) or "").strip()
        and prompt_set_of(p) == wanted
    ]
    if unlimited:
        return selected
    return selected[: max(0, int(max_slots))]


def included_prompt_sets(prompts: Iterable, *, owner_is_admin: bool) -> list[str]:
    """Sets que tienen al menos un prompt incluido. Secundario solo si el dueño es admin."""
    sets: list[str] = []
    if filter_prompts_for_execution(
        prompts, prompt_set=PROMPT_SET_PRIMARY, unlimited=True, max_slots=0
    ):
        sets.append(PROMPT_SET_PRIMARY)
    if owner_is_admin and filter_prompts_for_execution(
        prompts, prompt_set=PROMPT_SET_SECONDARY, unlimited=True, max_slots=0
    ):
        sets.append(PROMPT_SET_SECONDARY)
    return sets


def coerce_prompt_set(value, *, allow_secondary: bool) -> str:
    return normalize_prompt_set(value, allow_secondary=allow_secondary)


def prompt_ids_not_in_set(prompt_sets, scan_set: str) -> set[str]:
    """Ids cuyo set actual no coincide con el del scan. `prompt_sets` es (id, prompt_set)."""
    wanted = normalize_prompt_set(scan_set)
    out: set[str] = set()
    for pid, pset in prompt_sets or []:
        if pid is None or not str(pid).strip():
            continue
        if normalize_prompt_set(pset) != wanted:
            out.add(str(pid))
    return out


def load_prompt_ids_outside_scan_set(db, prompt_ids, scan_set: str) -> set[str]:
    """Prompts activos que el panel no debe listar en este set."""
    ids: list[str] = []
    seen: set[str] = set()
    for raw in prompt_ids or []:
        pid = str(raw or "").strip()
        if pid and pid not in seen:
            seen.add(pid)
            ids.append(pid)
    if not ids:
        return set()
    from app.setup.models import AnalysisPrompt

    rows = (
        db.query(AnalysisPrompt.id, AnalysisPrompt.prompt_set)
        .filter(AnalysisPrompt.id.in_(ids), AnalysisPrompt.deleted_at.is_(None))
        .all()
    )
    return prompt_ids_not_in_set(rows, scan_set)
