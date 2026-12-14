"""Bloqueo de facturación simulada fuera de entornos de desarrollo seguros."""
from __future__ import annotations

import os

from fastapi import HTTPException

from app.public_env import is_production_https


def mock_billing_allowed() -> bool:
    """
    Mock billing solo en local sin Polar configurado, o con override explícito ALLOW_MOCK_BILLING=1
    (nunca en producción HTTPS).
    """
    if is_production_https():
        return False
    override = (os.getenv("ALLOW_MOCK_BILLING") or "").strip().lower()
    if override in ("1", "true", "yes"):
        return True
    from app.billing.polar_checkout import polar_checkout_configured

    return not polar_checkout_configured()


def require_mock_billing_allowed() -> None:
    if mock_billing_allowed():
        return
    if is_production_https():
        raise HTTPException(
            status_code=403,
            detail="La facturación simulada no está disponible en producción.",
        )
    raise HTTPException(
        status_code=403,
        detail="Polar está configurado: usá el checkout embebido para suscribirte.",
    )
