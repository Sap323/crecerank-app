"""Cliente mínimo de Jev (TypeSafe) para puntuar texto que ya tenemos."""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger(__name__)

_SYSTEMONE_URL = "https://api.typesafe.ai/v1/systemone"


def configured() -> bool:
    return bool((os.getenv("TYPESAFE_API_KEY") or "").strip())


def system_one(
    state: str,
    questions: Dict[str, Any],
    *,
    timeout: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Una llamada: el mismo texto, varias preguntas.
    Devuelve el cuerpo JSON (model, answers, usage).
    """
    key = (os.getenv("TYPESAFE_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("TYPESAFE_API_KEY ausente")
    if not (state or "").strip() or not questions:
        raise ValueError("state y questions son obligatorios")
    model = (os.getenv("TYPESAFE_MODEL") or "jev-latest").strip() or "jev-latest"
    if timeout is None:
        timeout = float(os.getenv("TYPESAFE_TIMEOUT", "25"))
    payload = {"model": model, "state": state, "questions": questions}
    with httpx.Client(timeout=timeout) as client:
        response = client.post(
            _SYSTEMONE_URL,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        raise RuntimeError("respuesta Jev sin answers")
    logger.debug(
        "jev systemone model=%s tokens=%s",
        data.get("model"),
        (data.get("usage") or {}).get("input_tokens"),
    )
    return data
