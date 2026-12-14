"""
Descuentos / cupones en Polar.

- Token de **organización** (Polar): no enviar `organization_id` en el body; Polar lo rechaza.
  Dejá `POLAR_ORGANIZATION_ID` vacío / sin definir.
- Otros tokens (p. ej. alcance distinto): si Polar devuelve 404 al crear, probá definir
  `POLAR_ORGANIZATION_ID` con el UUID de la org en polar.sh.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

from polar_sdk.models.polarerror import PolarError
from polar_sdk.types import UNSET
from fastapi.responses import JSONResponse

from app.billing.polar_checkout import polar_client

logger = logging.getLogger(__name__)


def _polar_sdk_version() -> str:
    try:
        import polar_sdk

        return getattr(polar_sdk, "__version__", "desconocida")
    except Exception:
        return "no instalado"


def _load_discount_create_classes() -> tuple:
    """
    Import perezoso: list_discounts no necesita estos modelos.
    Evita 502 al listar si el deploy tiene polar-sdk viejo o incompleto.
    """
    try:
        from polar_sdk.models.discountduration import DiscountDuration
        from polar_sdk.models.discounttype import DiscountType
        from polar_sdk.models.discountcreate import (
            DiscountFixedOnceForeverDurationCreate,
            DiscountFixedRepeatDurationCreate,
            DiscountPercentageOnceForeverDurationCreate,
            DiscountPercentageRepeatDurationCreate,
        )

        return (
            DiscountDuration,
            DiscountType,
            DiscountFixedOnceForeverDurationCreate,
            DiscountFixedRepeatDurationCreate,
            DiscountPercentageOnceForeverDurationCreate,
            DiscountPercentageRepeatDurationCreate,
        )
    except ModuleNotFoundError as e:
        raise RuntimeError(
            f"polar-sdk incompleto (versión {_polar_sdk_version()}): {e}. "
            "Redeploy con polar-sdk==0.31.5 en requirements.txt (pip install -r requirements.txt)."
        ) from e


def _org_id() -> Any:
    """
    Organization Access Token (polar_oat_*): no enviar organization_id (Polar lo rechaza).
    Otros tokens: opcional POLAR_ORGANIZATION_ID.
    """
    token = (os.getenv("POLAR_ACCESS_TOKEN") or "").strip()
    if token.startswith("polar_oat_"):
        return UNSET
    oid = (os.getenv("POLAR_ORGANIZATION_ID") or "").strip()
    return oid if oid else UNSET


def polar_json_response(payload: Any, *, status_code: int = 200) -> JSONResponse:
    """Respuesta JSON ya serializada (evita 500 de FastAPI y asegura CORS en errores manejados)."""
    return JSONResponse(
        status_code=status_code,
        content=json.loads(json.dumps(payload, default=str)),
    )


def _serialize_model(obj: Any) -> Any:
    """Dict/list JSON-serializable (evita 500 al responder FastAPI)."""
    if obj is None:
        return None
    if hasattr(obj, "model_dump"):
        data = obj.model_dump(mode="json")
    elif isinstance(obj, dict):
        data = obj
    elif isinstance(obj, (list, tuple)):
        data = list(obj)
    else:
        data = {"repr": repr(obj)}
    return json.loads(json.dumps(data, default=str))


def _polar_error_snippet(e: PolarError) -> str:
    raw = getattr(e, "body", None) or getattr(e, "message", None) or ""
    return str(raw)[:500]


def _parse_polar_dt(val: Any) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        dt = val
    elif isinstance(val, str) and val.strip():
        raw = val.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def is_discount_active(d: dict[str, Any], *, now: Optional[datetime] = None) -> bool:
    """Cupón canjeable ahora: ventana de fechas vigente y sin agotar max_redemptions."""
    now = now or datetime.now(timezone.utc)
    starts = _parse_polar_dt(d.get("starts_at"))
    if starts and starts > now:
        return False
    ends = _parse_polar_dt(d.get("ends_at"))
    if ends and ends <= now:
        return False
    max_r = d.get("max_redemptions")
    count = d.get("redemptions_count")
    if max_r is not None and isinstance(count, (int, float)) and int(count) >= int(max_r):
        return False
    return True


def list_discounts(
    *,
    page: int = 1,
    limit: int = 50,
    name_query: Optional[str] = None,
    active_only: bool = False,
) -> dict:
    try:
        client = polar_client()
        lim = max(1, min(int(limit), 100))
        pg = max(1, int(page))
        org = _org_id()
        kwargs: dict[str, Any] = {"page": pg, "limit": lim}
        if org is not UNSET:
            kwargs["organization_id"] = org
        if name_query and name_query.strip():
            kwargs["query"] = name_query.strip()
        try:
            resp = client.discounts.list(**kwargs)
        except PolarError as e:
            logger.warning(
                "Polar discounts.list status=%s: %s",
                getattr(e, "status_code", None),
                _polar_error_snippet(e),
            )
            raise RuntimeError(_polar_api_user_message(e)) from e
        if resp is None or resp.result is None:
            out = {"items": [], "pagination": {}}
        else:
            items = []
            for d in resp.result.items or []:
                items.append(_serialize_model(d))
            pag = resp.result.pagination
            pagination = _serialize_model(pag) if pag is not None else {}
            if not isinstance(pagination, dict):
                pagination = {}
            out = {"items": items, "pagination": pagination}
        if active_only:
            out["items"] = [d for d in out.get("items") or [] if isinstance(d, dict) and is_discount_active(d)]
        json.dumps(out, default=str)
        return out
    except RuntimeError:
        raise
    except Exception as e:
        logger.exception("Polar list_discounts falló")
        raise RuntimeError(f"Polar (interno): {str(e)[:400]}") from e


def create_discount(
    *,
    name: str,
    code: str,
    discount_type: str,
    duration: str,
    percent: Optional[float] = None,
    amount_cents_usd: Optional[int] = None,
    duration_in_months: Optional[int] = None,
    max_redemptions: Optional[int] = None,
    product_ids: Optional[list[str]] = None,
) -> dict:
    (
        DiscountDuration,
        DiscountType,
        DiscountFixedOnceForeverDurationCreate,
        DiscountFixedRepeatDurationCreate,
        DiscountPercentageOnceForeverDurationCreate,
        DiscountPercentageRepeatDurationCreate,
    ) = _load_discount_create_classes()

    dtype = (discount_type or "").strip().lower()
    dur = (duration or "").strip().lower()

    common: dict[str, Any] = {
        "name": name.strip(),
        "code": code.strip(),
    }
    org = _org_id()
    if org is not UNSET:
        common["organization_id"] = org
    if max_redemptions is not None:
        common["max_redemptions"] = max_redemptions
    if product_ids:
        common["products"] = [p.strip() for p in product_ids if p and str(p).strip()]

    req: Any
    if dtype == "percentage":
        if percent is None or percent <= 0 or percent > 100:
            raise ValueError("Porcentaje inválido: usá un valor entre 0 y 100 (excl. 0).")
        basis_points = int(round(float(percent) * 100.0))
        if basis_points < 1 or basis_points > 100_000:
            raise ValueError("Porcentaje fuera de rango permitido.")
        if dur == "repeating":
            if not duration_in_months or duration_in_months < 1:
                raise ValueError("Duración en meses requerida (≥ 1) para descuento recurrente.")
            req = DiscountPercentageRepeatDurationCreate(
                duration=DiscountDuration.REPEATING,
                duration_in_months=int(duration_in_months),
                type=DiscountType.PERCENTAGE,
                basis_points=basis_points,
                **common,
            )
        elif dur in ("once", "forever"):
            req = DiscountPercentageOnceForeverDurationCreate(
                duration=DiscountDuration.ONCE if dur == "once" else DiscountDuration.FOREVER,
                type=DiscountType.PERCENTAGE,
                basis_points=basis_points,
                **common,
            )
        else:
            raise ValueError("Duración inválida: once, forever o repeating.")
    elif dtype == "fixed_usd":
        if amount_cents_usd is None or amount_cents_usd < 1:
            raise ValueError("Monto en centavos USD inválido (mín. 1).")
        amounts = {"usd": int(amount_cents_usd)}
        if dur == "repeating":
            if not duration_in_months or duration_in_months < 1:
                raise ValueError("Duración en meses requerida (≥ 1) para descuento recurrente.")
            req = DiscountFixedRepeatDurationCreate(
                duration=DiscountDuration.REPEATING,
                duration_in_months=int(duration_in_months),
                type=DiscountType.FIXED,
                amounts=amounts,
                **common,
            )
        elif dur in ("once", "forever"):
            req = DiscountFixedOnceForeverDurationCreate(
                duration=DiscountDuration.ONCE if dur == "once" else DiscountDuration.FOREVER,
                type=DiscountType.FIXED,
                amounts=amounts,
                **common,
            )
        else:
            raise ValueError("Duración inválida: once, forever o repeating.")
    else:
        raise ValueError("Tipo inválido: percentage o fixed_usd.")

    client = polar_client()
    try:
        created = client.discounts.create(request=req)
    except PolarError as e:
        logger.warning("Polar discounts.create: %s", _polar_error_snippet(e))
        raise RuntimeError(_polar_api_user_message(e)) from e
    return _serialize_model(created)


def delete_discount(discount_id: str) -> None:
    did = (discount_id or "").strip()
    if not did:
        raise ValueError("ID de descuento vacío")
    client = polar_client()
    try:
        client.discounts.delete(id=did)
    except PolarError as e:
        logger.warning("Polar discounts.delete: %s", _polar_error_snippet(e))
        raise RuntimeError(_polar_api_user_message(e)) from e


def _polar_api_user_message(e: PolarError) -> str:
    raw_body = getattr(e, "body", None) or getattr(e, "message", None) or ""
    body = str(raw_body).strip()
    if len(body) > 800:
        body = body[:800] + "…"
    low = body.lower()
    hint = ""
    status = getattr(e, "status_code", None)
    if status in (401, 403) or "invalid_token" in low:
        hint = (
            " Token inválido o sin permisos: en Polar → Developers creá un «New Token» (scopes discounts:read y "
            "discounts:write), copiá polar_oat_… completo en POLAR_ACCESS_TOKEN en Render y redeploy. "
            "POLAR_SERVER debe coincidir (producción vs sandbox). Con polar_oat_* no uses POLAR_ORGANIZATION_ID."
        )
    elif status == 404 or "not found" in low:
        hint = (
            " Revisá POLAR_SERVER (sandbox vs producción) y scopes discounts:read/write. "
            "Si usás token de usuario u otro alcance, probá definir POLAR_ORGANIZATION_ID (UUID de la org). "
            "Con token de **organización** de Polar, dejá POLAR_ORGANIZATION_ID vacío."
        )
    elif "organization_token" in low or "disallowed when using" in low:
        hint = (
            " Estás usando un Organization Access Token: quitá POLAR_ORGANIZATION_ID del .env (Render) y redeploy; "
            "Polar no permite enviar organization_id en el body con ese token."
        )
    if body:
        return f"Polar: {body}.{hint}" if hint else f"Polar: {body}"
    return f"Polar: {e.message or 'error desconocido'}{hint}"
