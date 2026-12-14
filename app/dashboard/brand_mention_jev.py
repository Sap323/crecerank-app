"""
Segunda lectura de mención cuando la marca solo aparece como dominio desnudo.

El match literal quita «marca.com» para no contar una URL citada. En un AI Overview
la misma cadena a veces es el nombre con el que se recomienda la empresa: el detalle
la resalta y la mención no. Jev mira el texto y las variantes y dice si es la marca.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

from app.dashboard.analytics import (
    _unwrap_markdown_link_labels,
    _variation_phrase_for_match,
    ambiguous_brand_candidates,
    find_brand_position,
    variation_literal_hits_for_text,
)

logger = logging.getLogger(__name__)

_YES = 0.72
_NO = 0.28
_SNIPPET_CHARS = 6000
_CACHE_MAX = 400

_cache: Dict[str, Optional[bool]] = {}
_cache_lock = threading.Lock()


def clear_brand_mention_jev_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _decision(noul: Optional[float]) -> Optional[bool]:
    if noul is None:
        return None
    try:
        yes_at = float(os.getenv("JEV_NOUL_YES", str(_YES)))
        no_at = float(os.getenv("JEV_NOUL_NO", str(_NO)))
    except (TypeError, ValueError):
        yes_at, no_at = _YES, _NO
    if noul >= yes_at:
        return True
    if noul <= no_at:
        return False
    return None


def _noul(answers: Dict, key: str) -> Optional[float]:
    cell = answers.get(key) if isinstance(answers, dict) else None
    if not isinstance(cell, dict):
        return None
    val = cell.get("noul")
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    return float(val)


def _snippet(text: str, variations: List[str]) -> str:
    raw = text or ""
    if len(raw) <= _SNIPPET_CHARS:
        return raw
    low = raw.lower()
    indexes = []
    for variation in variations:
        phrase = _variation_phrase_for_match(variation).lower()
        if len(phrase) < 2:
            continue
        found = low.find(phrase)
        if found >= 0:
            indexes.append(found)
    start = max(0, min(indexes) - 800) if indexes else 0
    return raw[start : start + _SNIPPET_CHARS]


def _questions() -> Dict[str, Dict]:
    return {
        "brand_named": {
            "type": "noul",
            "instructions": (
                "¿La RESPUESTA nombra esta marca como empresa, producto o recomendación, "
                "usando alguna de las VARIANTES, aunque la variante sea un dominio?"
            ),
            "criteria": {
                "true": (
                    "Alguna variante es el nombre con el que se recomienda la marca. "
                    "Cuenta escrita como dominio, o como el texto visible de un enlace, "
                    "por ejemplo «[Marca](https://marca.com) (ciudad): es una empresa…»."
                ),
                "false": (
                    "Ninguna variante nombra a la marca. No cuenta un dominio solo dentro de "
                    "la URL, ni un enlace que es una fuente o el título de un artículo. "
                    "Otras empresas no cuentan."
                ),
            },
        }
    }


def _state(text: str, variations: List[str]) -> str:
    lines = "\n".join(f"- {v}" for v in variations if (v or "").strip())
    return f"VARIANTES DE LA MARCA:\n{lines}\n\nRESPUESTA:\n{_snippet(text, variations)}"


def _cache_key(text: str, variations: List[str]) -> str:
    raw = _snippet(text, variations) + "\n" + "\n".join(variations or [])
    return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()


def jev_brand_named(text: str, variations: List[str]) -> Optional[bool]:
    """
    True si Jev está seguro de que la marca está nombrada.
    False si está seguro de que no. None si no aplica, no hay API, hay duda o falla.
    """
    from app.dashboard import jev_client

    labels = [v for v in (variations or []) if (v or "").strip()]
    if not (text or "").strip() or not labels:
        return None
    if not ambiguous_brand_candidates(text, labels):
        return None
    if not jev_client.configured():
        return None

    key = _cache_key(text, labels)
    with _cache_lock:
        if key in _cache:
            return _cache[key]

    try:
        payload = jev_client.system_one(_state(text, labels), _questions(), timeout=20)
    except Exception:
        logger.warning("jev brand mention check failed", exc_info=True)
        return None

    answers = payload.get("answers") if isinstance(payload, dict) else None
    decision = _decision(_noul(answers if isinstance(answers, dict) else {}, "brand_named"))
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            _cache.clear()
        _cache[key] = decision
    return decision


def _hits_when_jev_confirms(text: str, variations: List[str]) -> List[bool]:
    base = variation_literal_hits_for_text(text, variations)
    extra = set(ambiguous_brand_candidates(text, variations))
    return [bool(hit or variation in extra) for variation, hit in zip(variations, base)]


def mention_view(
    text: str,
    variations: List[str],
    *,
    mentioned: bool,
    position: Optional[int],
    named: Optional[bool] = None,
    jev_checked: bool = False,
) -> Tuple[List[bool], bool, Optional[int]]:
    """
    Hits por variante, mención y posición para el detalle.

    named: resultado de Jev si ya se calculó. jev_checked evita una segunda llamada.
    No baja una mención que el análisis ya guardó.
    """
    raw = text or ""
    hits = variation_literal_hits_for_text(raw, variations)
    if any(hits):
        if position is None:
            _, position = find_brand_position(raw, variations)
        return hits, True, position if position is not None else 1
    if not jev_checked and named is None:
        named = jev_brand_named(raw, variations)
    if named is True:
        _, found = find_brand_position(
            _unwrap_markdown_link_labels(raw),
            variations,
            keep_bare_domains=True,
        )
        return _hits_when_jev_confirms(raw, variations), True, found if found is not None else 1
    return hits, bool(mentioned), position


def mention_views_for_responses(
    rows: List[Tuple[str, bool, Optional[int]]],
    variations: List[str],
) -> List[Tuple[List[bool], bool, Optional[int]]]:
    """Una pasada para el listado de respuestas. Jev solo en las que el literal no vio la marca."""
    pending = [
        i
        for i, (text, _mentioned, _position) in enumerate(rows)
        if ambiguous_brand_candidates(text or "", variations)
    ]
    named_by_index: Dict[int, Optional[bool]] = {}
    if pending:
        def _one(index: int) -> Tuple[int, Optional[bool]]:
            return index, jev_brand_named(rows[index][0] or "", variations)

        if len(pending) == 1:
            decided = [_one(pending[0])]
        else:
            workers = min(4, len(pending))
            with ThreadPoolExecutor(max_workers=workers) as ex:
                decided = list(ex.map(_one, pending))
        named_by_index = {index: named for index, named in decided}

    return [
        mention_view(
            text or "",
            variations,
            mentioned=bool(mentioned),
            position=position,
            named=named_by_index.get(i),
            jev_checked=True,
        )
        for i, (text, mentioned, position) in enumerate(rows)
    ]
