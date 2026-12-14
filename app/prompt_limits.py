"""Límites de longitud para textos de prompts de análisis (setup, append, escaneos)."""

from __future__ import annotations

from typing import List, Optional

ANALYSIS_PROMPT_MIN_LEN = 10
ANALYSIS_PROMPT_MAX_LEN = 300


def clamp_analysis_prompt_text(text: str) -> str:
    t = (text or "").strip()
    if len(t) > ANALYSIS_PROMPT_MAX_LEN:
        t = t[: ANALYSIS_PROMPT_MAX_LEN].rstrip()
    return t


def filter_suggested_prompt_strings(raw: List[str]) -> List[str]:
    """Recorta al máximo y deja solo textos que cumplen el mínimo (sugerencias IA)."""
    out: List[str] = []
    for x in raw or []:
        t = clamp_analysis_prompt_text(x)
        if len(t) >= ANALYSIS_PROMPT_MIN_LEN:
            out.append(t)
    return out


def prompt_text_validation_error(text: str, *, line_index_1based: Optional[int] = None) -> Optional[str]:
    """None si vacío o válido; mensaje de error listo para HTTP 400."""
    t = (text or "").strip()
    if not t:
        return None
    if len(t) < ANALYSIS_PROMPT_MIN_LEN:
        if line_index_1based is not None:
            return (
                f"El prompt en la línea {line_index_1based} debe tener al menos "
                f"{ANALYSIS_PROMPT_MIN_LEN} caracteres."
            )
        return f"El prompt debe tener al menos {ANALYSIS_PROMPT_MIN_LEN} caracteres."
    if len(t) > ANALYSIS_PROMPT_MAX_LEN:
        if line_index_1based is not None:
            return (
                f"El prompt en la línea {line_index_1based} no puede superar "
                f"{ANALYSIS_PROMPT_MAX_LEN} caracteres."
            )
        return f"El prompt no puede superar {ANALYSIS_PROMPT_MAX_LEN} caracteres."
    return None
