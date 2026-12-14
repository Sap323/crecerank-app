"""
Polar.sh: sesión de checkout embebido y activación vía webhook (Standard Webhooks).
"""
from __future__ import annotations

import logging
import os
from typing import Optional, Tuple

from polar_sdk import Polar
from polar_sdk.models.checkoutcreate import CheckoutCreate
from polar_sdk.models.polarerror import PolarError
from polar_sdk.models.resourcenotfound import ResourceNotFound
from polar_sdk.models.checkoutstatus import CheckoutStatus
from polar_sdk.models.orderstatus import OrderStatus
from polar_sdk.models.webhookcheckoutupdatedpayload import WebhookCheckoutUpdatedPayload
from polar_sdk.models.webhookorderpaidpayload import WebhookOrderPaidPayload
from polar_sdk.models.webhookorderrefundedpayload import WebhookOrderRefundedPayload
from polar_sdk.models.webhooksubscriptionactivepayload import WebhookSubscriptionActivePayload
from polar_sdk.models.webhooksubscriptioncanceledpayload import WebhookSubscriptionCanceledPayload
from polar_sdk.models.webhooksubscriptionrevokedpayload import WebhookSubscriptionRevokedPayload
from polar_sdk.types import UNSET_SENTINEL
from polar_sdk.webhooks import validate_event
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User
from app.billing.models import SubscriptionInvoice
from app.plans import (
    PLAN_AGENCIA,
    PLAN_EQUIPO,
    PLAN_INICIAL,
    PLAN_PROFESIONAL,
    PLAN_PRUEBA,
    TRIAL_DAYS,
    is_paid_checkout_plan,
    is_platform_admin,
    plan_can_start_paid_checkout,
    monthly_price_usd,
    plan_display_name,
    plan_list_price,
    stored_plan,
)
from app.audit.service import record_audit_event
from app.audit.models import AuditEvent

logger = logging.getLogger(__name__)

import uuid
from datetime import datetime, timedelta, timezone


def polar_checkout_configured() -> bool:
    token = (os.getenv("POLAR_ACCESS_TOKEN") or "").strip()
    p_in = (os.getenv("POLAR_PRODUCT_ID_INICIAL") or "").strip()
    p_pr = (os.getenv("POLAR_PRODUCT_ID_PROFESIONAL") or "").strip()
    return bool(token and p_in and p_pr)


def polar_admin_api_configured() -> bool:
    """Token Polar presente: cupones/listados API admin (no exige product IDs del checkout)."""
    return bool((os.getenv("POLAR_ACCESS_TOKEN") or "").strip())


def polar_api_environment() -> str:
    """
    sandbox | production — debe coincidir con token, product IDs y webhook en Polar.
    Por defecto: production (incluye pruebas locales contra polar.sh). Para sandbox-api: POLAR_SERVER=sandbox.
    """
    return _polar_server()


def _polar_server() -> str:
    raw = (os.getenv("POLAR_SERVER") or "production").strip().lower()
    return "sandbox" if raw in ("sandbox", "test", "dev") else "production"


def _polar_client() -> Polar:
    token = (os.getenv("POLAR_ACCESS_TOKEN") or "").strip()
    if not token:
        raise RuntimeError("POLAR_ACCESS_TOKEN no configurado")
    return Polar(server=_polar_server(), access_token=token)


def polar_client() -> Polar:
    """Cliente Polar (mismo entorno/token que checkout). Descuentos admin, etc."""
    return _polar_client()


def sync_user_plan_from_polar_api(db: Session, user: User) -> Tuple[bool, str]:
    """
    GET estado del cliente en Polar por external_id (= users.id). Si hay suscripción activa
    (producto Inicial/Profesional/Agencia), persiste plan en BD. Respaldo cuando el webhook no actualizó
    la fila (firma, URL, colisión de factura, etc.).
    """
    if not polar_checkout_configured():
        return False, "polar no configurado"
    if is_platform_admin(user):
        return False, "omitir admin plataforma"
    prev = stored_plan(user)
    if not plan_can_start_paid_checkout(prev):
        return False, "plan en BD no elegible para sync"

    try:
        state = _polar_client().customers.get_state_external(external_id=str(user.id))
    except ResourceNotFound:
        return False, "polar sin cliente para este external_id"
    except PolarError as e:
        msg = (getattr(e, "message", None) or str(e))[:300]
        logger.warning("Polar get_state_external falló: %s", msg, exc_info=True)
        return False, f"polar api: {msg}"

    subs = getattr(state, "active_subscriptions", None) or []
    polar_cust_id = _polar_optional_str(getattr(state, "id", None))
    chosen_plan = ""
    chosen_product_id = ""
    sub_id = ""
    for sub in subs:
        st = getattr(sub.status, "value", sub.status)
        if str(st).lower() not in ("active", "trialing"):
            continue
        meta = getattr(sub, "metadata", None) or {}
        pid = _resolve_product_id_from_payload(sub)
        if not pid:
            pid = _polar_optional_str(getattr(sub, "product_id", None)) or None
        plan = _resolve_activation_plan(meta, pid)
        if is_paid_checkout_plan(plan):
            chosen_plan = plan
            chosen_product_id = pid or ""
            sub_id = _polar_optional_str(getattr(sub, "id", None))
            break

    if not chosen_plan:
        if is_paid_checkout_plan(prev):
            return _downgrade_user_after_polar_revoke(
                db,
                user,
                audit_action="billing.polar.subscription_canceled",
                audit_extra={"source": "api_sync", "polar_customer_id": polar_cust_id},
                expire_trial=True,
            )
        return False, "sin suscripción activa de producto CreceRank en Polar"

    dedupe = f"apisync-{sub_id}" if sub_id else f"apisync-{user.id[:12]}"
    ok, msg = _commit_user_paid_plan_from_polar(
        db,
        user,
        chosen_plan,
        polar_customer_id=polar_cust_id,
        checkout_id=sub_id,
        audit_action="billing.polar.api_sync_subscription",
        audit_detail={"subscription_id": sub_id},
        invoice_dedupe_key=dedupe,
        billing_interval=billing_interval_from_polar_product_id(chosen_product_id),
    )
    if ok:
        logger.info(
            "Polar API sync aplicó plan user=%s plan=%s sub_id=%s",
            user.id,
            chosen_plan,
            sub_id,
        )
    return ok, msg


def _polar_checkout_error_message(exc: PolarError) -> str:
    """Mensaje legible para el cliente (y logs) cuando Polar rechaza crear el checkout."""
    body = (getattr(exc, "body", None) or "").lower()
    msg = getattr(exc, "message", str(exc)) or str(exc)
    if "alreadyactivesubscription" in body or (
        "already" in body and "active" in body and "subscription" in body
    ):
        return (
            "Polar ya tiene una suscripción activa para este usuario (mismo external_customer_id). "
            "Cancelá la suscripción en el panel de Polar o probá con otro usuario de CreceRank. "
            f"Detalle: {msg[:500]}"
        )
    if "trial" in body and "redeem" in body:
        return (
            "Polar rechazó el checkout (trial u oferta ya usada). "
            f"Detalle: {msg[:500]}"
        )
    return f"Polar rechazó crear el checkout: {msg[:800]}"


def normalize_billing_interval(interval: Optional[str]) -> str:
    raw = (interval or "month").strip().lower()
    if raw in ("year", "yearly", "annual", "anio", "año", "annually"):
        return "year"
    return "month"


def normalize_checkout_currency(currency: Optional[str]) -> str:
    raw = (currency or "usd").strip().lower()
    return "eur" if raw == "eur" else "usd"


def product_id_for_plan(plan: str, interval: str = "month") -> Optional[str]:
    plan = (plan or "").strip().lower()
    iv = normalize_billing_interval(interval)
    if plan == PLAN_INICIAL:
        if iv == "year":
            return (os.getenv("POLAR_PRODUCT_ID_INICIAL_YEARLY") or "").strip() or None
        return (os.getenv("POLAR_PRODUCT_ID_INICIAL") or "").strip() or None
    if plan == PLAN_PROFESIONAL:
        if iv == "year":
            return (os.getenv("POLAR_PRODUCT_ID_PROFESIONAL_YEARLY") or "").strip() or None
        return (os.getenv("POLAR_PRODUCT_ID_PROFESIONAL") or "").strip() or None
    if plan == PLAN_AGENCIA:
        if iv == "year":
            return (os.getenv("POLAR_PRODUCT_ID_AGENCIA_YEARLY") or "").strip() or None
        return (os.getenv("POLAR_PRODUCT_ID_AGENCIA") or "").strip() or None
    return None


def billing_interval_from_polar_product_id(product_id: Optional[str]) -> str:
    """month | year según product ID conocido (default month)."""
    pid = (product_id or "").strip()
    if not pid:
        return "month"
    yearly = {
        (os.getenv("POLAR_PRODUCT_ID_INICIAL_YEARLY") or "").strip(),
        (os.getenv("POLAR_PRODUCT_ID_PROFESIONAL_YEARLY") or "").strip(),
        (os.getenv("POLAR_PRODUCT_ID_AGENCIA_YEARLY") or "").strip(),
    }
    if pid in yearly and pid:
        return "year"
    return "month"


def plan_from_polar_product_id(product_id: Optional[str]) -> Optional[str]:
    """Mapea el product UUID de Polar al plan CreceRank (fallback si metadata no llega en el webhook)."""
    pid = (product_id or "").strip()
    if not pid:
        return None
    if pid in (
        (os.getenv("POLAR_PRODUCT_ID_INICIAL") or "").strip(),
        (os.getenv("POLAR_PRODUCT_ID_INICIAL_YEARLY") or "").strip(),
    ):
        return PLAN_INICIAL
    if pid in (
        (os.getenv("POLAR_PRODUCT_ID_PROFESIONAL") or "").strip(),
        (os.getenv("POLAR_PRODUCT_ID_PROFESIONAL_YEARLY") or "").strip(),
    ):
        return PLAN_PROFESIONAL
    if pid in (
        (os.getenv("POLAR_PRODUCT_ID_AGENCIA") or "").strip(),
        (os.getenv("POLAR_PRODUCT_ID_AGENCIA_YEARLY") or "").strip(),
    ):
        return PLAN_AGENCIA
    return None


def _polar_optional_str(val: object) -> str:
    """Polar SDK usa UNSET en campos opcionales; normaliza a string para matching."""
    if val is None or val is UNSET_SENTINEL:
        return ""
    return str(val).strip()


def _resolve_product_id_from_payload(obj: object) -> Optional[str]:
    """
    Polar a veces deja product_id en null pero incluye el objeto anidado product.id
    (order.paid / checkout.updated).
    """
    pid = _polar_optional_str(getattr(obj, "product_id", None))
    if pid:
        return pid
    prod = getattr(obj, "product", None)
    if prod is not None:
        inner = _polar_optional_str(getattr(prod, "id", None))
        if inner:
            return inner
    return None


def _meta_cr_plan(metadata: object) -> str:
    if not isinstance(metadata, dict):
        return ""
    raw = metadata.get("cr_plan")
    if raw is None:
        return ""
    return str(raw).strip().lower()


def _meta_cr_interval(metadata: object) -> str:
    if not isinstance(metadata, dict):
        return ""
    raw = metadata.get("cr_interval")
    if raw is None:
        return ""
    return normalize_billing_interval(str(raw))


def _meta_cr_currency(metadata: object) -> str:
    if not isinstance(metadata, dict):
        return ""
    raw = metadata.get("cr_currency")
    if raw is None:
        return ""
    return normalize_checkout_currency(str(raw)).upper()


def _resolve_activation_plan(metadata: object, product_id: Optional[str]) -> str:
    p = _meta_cr_plan(metadata)
    if is_paid_checkout_plan(p):
        return p
    mapped = plan_from_polar_product_id(product_id)
    return mapped or ""


def _resolve_billing_interval(metadata: object, product_id: Optional[str]) -> str:
    from_meta = _meta_cr_interval(metadata) if isinstance(metadata, dict) and metadata.get("cr_interval") else ""
    if from_meta in ("month", "year"):
        return from_meta
    return billing_interval_from_polar_product_id(product_id)


def _resolve_invoice_currency(metadata: object, obj: object = None) -> str:
    from_meta = _meta_cr_currency(metadata) if isinstance(metadata, dict) and metadata.get("cr_currency") else ""
    if from_meta in ("USD", "EUR"):
        return from_meta
    # order / checkout pueden traer currency en el payload Polar
    if obj is not None:
        raw = _polar_optional_str(getattr(obj, "currency", None)).upper()
        if raw in ("USD", "EUR"):
            return raw
    return "USD"


def _order_status_str(order) -> str:
    st = getattr(order, "status", None)
    if st is None:
        return ""
    return str(getattr(st, "value", st))


def _order_is_fully_refunded(order) -> bool:
    """True si el pedido quedó totalmente reembolsado (Polar envía esto en order.refunded)."""
    st = _order_status_str(order)
    if st == OrderStatus.REFUNDED.value:
        return True
    if st == OrderStatus.PARTIALLY_REFUNDED.value:
        total = int(getattr(order, "total_amount", 0) or 0)
        ref = int(getattr(order, "refunded_amount", 0) or 0)
        return total > 0 and ref >= total
    return False


def _downgrade_user_after_polar_revoke(
    db: Session,
    user: User,
    *,
    audit_action: str,
    audit_extra: Optional[dict] = None,
    expire_trial: bool = False,
) -> Tuple[bool, str]:
    """
    Reembolso total o suscripción cancelada/revocada en Polar.
    Cancelación y revocación dejan Prueba con el trial ya vencido.
    El reembolso abre un trial nuevo, igual que la cancelación hecha dentro de la app.
    No toca cuentas admin de plataforma.
    """
    if is_platform_admin(user):
        return False, "omitir cuenta admin plataforma"
    from app.billing.apple_iap import apple_billing_is_current

    if apple_billing_is_current(user):
        return False, "suscripción Apple activa"
    prev = stored_plan(user)
    if not is_paid_checkout_plan(prev):
        if prev == PLAN_PRUEBA:
            return True, "ya en prueba (idempotente)"
        if prev == PLAN_EQUIPO:
            return True, "plan equipo interno (omitido)"
        return False, "plan no era inicial/profesional/agencia"
    now = datetime.now(timezone.utc)
    user.plan = PLAN_PRUEBA
    user.trial_ends_at = (now - timedelta(seconds=1)) if expire_trial else (now + timedelta(days=TRIAL_DAYS))
    user.payment_method_external_id = None
    user.payment_method_summary = None
    db.commit()
    db.refresh(user)
    detail = {"from_plan": prev, "to_plan": PLAN_PRUEBA, "trial_expired": bool(expire_trial)}
    if audit_extra:
        detail.update(audit_extra)
    record_audit_event(
        category="billing",
        action=audit_action,
        actor_user_id=user.id,
        subject_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        detail=detail,
    )
    try:
        from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

        schedule_mailerlite_sync_for_user(user)
    except Exception:
        logger.warning("MailerLite sync tras Polar downgrade", exc_info=True)
    return True, "ok"


def _find_user_for_polar(db: Session, external_customer_id: str, customer_email: str) -> Optional[User]:
    ext = _polar_optional_str(external_customer_id)
    if ext:
        u = db.query(User).filter(User.id == ext).first()
        if u:
            return u
    em = _polar_optional_str(customer_email)
    if em:
        el = em.lower()
        u = db.query(User).filter(func.lower(User.email) == el).first()
        if u:
            return u
    return None


def _polar_invoice_number(dedupe_key: str, fallback_user_id: str) -> str:
    """
    invoice_number es UNIQUE: antes solo fecha+user[:8], dos webhooks en el mismo segundo
    chocaban y el IntegrityError revertía también el cambio de plan.
    """
    key = _polar_optional_str(dedupe_key)
    if key:
        safe = "".join(c for c in key if c.isalnum() or c in "-")[:52]
        if safe:
            return f"CR-POLAR-{safe}"[:64]
    uid = (fallback_user_id or "")[:8].upper()
    now = datetime.now(timezone.utc)
    return f"CR-POLAR-{now.strftime('%Y%m%d')}-{uid}"[:64]


def _commit_user_paid_plan_from_polar(
    db: Session,
    user: User,
    plan: str,
    *,
    polar_customer_id: str,
    checkout_id: str,
    audit_action: str,
    audit_detail: Optional[dict] = None,
    invoice_dedupe_key: str = "",
    billing_interval: str = "month",
    currency: str = "USD",
) -> Tuple[bool, str]:
    """Idempotente: activa plan y factura local; usado por checkout / order / subscription webhooks."""
    from app.billing.apple_iap import apple_billing_is_current

    if apple_billing_is_current(user):
        return False, "suscripción Apple activa"
    prev = stored_plan(user)
    if not plan_can_start_paid_checkout(prev):
        return False, "estado de cuenta no permite activación por checkout"

    if prev == plan and user.trial_ends_at is None:
        return True, "plan ya activo (idempotente)"

    cid = (polar_customer_id or "").strip()
    co_id = (checkout_id or "").strip()
    pm_ext = f"polar_cust_{cid}" if cid else f"polar_co_{co_id or 'unknown'}"
    user.payment_method_external_id = pm_ext[:200]
    user.payment_method_summary = "Polar (tarjeta)"
    user.billing_provider = "polar"
    user.plan = plan
    user.trial_ends_at = None

    iv = normalize_billing_interval(billing_interval)
    cur = (currency or "USD").strip().upper()
    if cur not in ("USD", "EUR"):
        cur = "USD"
    price = plan_list_price(plan, interval=iv, currency=cur)
    if price is None:
        price = monthly_price_usd(plan) or 0
    cents = int(round(price * 100))
    period_days = 365 if iv == "year" else 30
    cycle_label = "anual" if iv == "year" else "mensual"
    now = datetime.now(timezone.utc)
    inv_num = _polar_invoice_number(invoice_dedupe_key, user.id)
    inv = SubscriptionInvoice(
        id=str(uuid.uuid4()),
        user_id=user.id,
        invoice_number=inv_num,
        plan_code=plan,
        amount_cents=cents,
        currency=cur,
        description=f"Suscripción {plan_display_name(plan)} ({cycle_label}) — Polar",
        status="paid",
        paid_at=now,
        period_start=now,
        period_end=now + timedelta(days=period_days),
    )
    db.add(inv)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        u2 = db.query(User).filter(User.id == user.id).first()
        if u2 and stored_plan(u2) == plan and u2.trial_ends_at is None:
            return True, "ok (plan ya aplicado, factura duplicada o paralela)"
        logger.warning(
            "Polar: IntegrityError al activar plan (invoice_number=%s user=%s)",
            inv_num,
            user.id,
            exc_info=True,
        )
        return False, "error de base de datos al guardar factura (unicidad)"
    db.refresh(user)

    detail = {
        "from_plan": prev,
        "to_plan": plan,
        "checkout_id": co_id,
        "invoice_id": inv.id,
        "invoice_number": inv_num,
    }
    if audit_detail:
        detail.update(audit_detail)
    record_audit_event(
        category="billing",
        action=audit_action,
        actor_user_id=user.id,
        subject_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        detail=detail,
    )
    try:
        from app.auth.email_resend import notify_admin_new_purchase

        notify_admin_new_purchase(
            customer_email=user.email or "",
            plan_code=plan,
            source="polar",
            invoice_id=inv.id,
        )
    except Exception:
        logger.warning("No se pudo enviar email de aviso de compra (Polar)", exc_info=True)
    try:
        from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

        schedule_mailerlite_sync_for_user(user)
    except Exception:
        logger.warning("MailerLite sync tras Polar commit", exc_info=True)
    return True, "ok"


def _apply_checkout_discount_code(client, checkout, code: str):
    """Aplica un código como pacs20. El alta del checkout solo acepta el ID UUID."""
    from polar_sdk.models.checkoutupdatepublic import CheckoutUpdatePublic

    secret = _polar_optional_str(getattr(checkout, "client_secret", None))
    if not secret:
        raise RuntimeError("Polar no devolvió la sesión para aplicar el cupón.")
    try:
        updated = client.checkouts.client_update(
            client_secret=secret,
            checkout_update_public=CheckoutUpdatePublic(discount_code=code),
        )
    except PolarError as e:
        logger.warning("Polar no aceptó el cupón %s: %s", code, getattr(e, "message", e))
        raise RuntimeError(f"Polar no aceptó el cupón {code}.") from e
    return updated or checkout


def create_embed_checkout_url(
    *,
    plan: str,
    embed_origin: str,
    user: User,
    interval: str = "month",
    currency: str = "usd",
    discount_id: Optional[str] = None,
    discount_code: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Crea una Checkout Session en Polar con embed_origin.
    Devuelve (url para @polar-sh/checkout, checkout_id).
    """
    from polar_sdk.models.presentmentcurrency import PresentmentCurrency

    iv = normalize_billing_interval(interval)
    cur = normalize_checkout_currency(currency)
    pid = product_id_for_plan(plan, iv)
    if not pid:
        raise ValueError(
            "Plan sin producto Polar configurado"
            + (" (anual: definí POLAR_PRODUCT_ID_*_YEARLY)" if iv == "year" else "")
        )
    origin = (embed_origin or "").strip().rstrip("/")
    if not origin.startswith("http://") and not origin.startswith("https://"):
        raise ValueError("embed_origin debe ser una URL http(s) válida")
    if len(origin) > 512:
        raise ValueError("embed_origin demasiado largo")

    name = (getattr(user, "name", None) or "").strip() or None
    email = (getattr(user, "email", None) or "").strip() or None

    # Polar calcula impuestos (MoR) según país/dirección de facturación. Con True el cliente
    # completa dirección completa (mejor para desglose US/CA y alineado con docs de Polar).
    require_addr = (os.getenv("POLAR_CHECKOUT_REQUIRE_BILLING_ADDRESS") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )

    meta = {"cr_plan": plan, "cr_interval": iv, "cr_currency": cur}
    checkout_kwargs = {}
    clean_discount = (discount_id or "").strip()
    if clean_discount:
        checkout_kwargs["discount_id"] = clean_discount
    req = CheckoutCreate(
        products=[pid],
        embed_origin=origin,
        external_customer_id=str(user.id),
        customer_email=email,
        customer_name=name,
        metadata=meta,
        # Copiado al customer en Polar; si order.paid / subscription.active no traen checkout.metadata, igual resolvemos plan.
        customer_metadata=meta,
        allow_trial=False,
        locale="es",
        require_billing_address=require_addr,
        currency=PresentmentCurrency.EUR if cur == "eur" else PresentmentCurrency.USD,
        **checkout_kwargs,
    )
    client = _polar_client()
    try:
        checkout = client.checkouts.create(request=req)
    except PolarError as e:
        logger.warning("Polar checkouts.create falló: %s", getattr(e, "message", e), exc_info=True)
        raise RuntimeError(_polar_checkout_error_message(e)) from e
    clean_code = (discount_code or "").strip()
    if not clean_discount and clean_code:
        checkout = _apply_checkout_discount_code(client, checkout, clean_code)
    url = (checkout.url or "").strip()
    if not url:
        raise RuntimeError("Polar no devolvió URL de checkout")
    checkout_id = _polar_optional_str(getattr(checkout, "id", None))
    return url, checkout_id


def _checkout_status_str(co) -> str:
    st = getattr(co, "status", None)
    if st is None:
        return ""
    return getattr(st, "value", st)


def _polar_web_base() -> str:
    return "https://sandbox.polar.sh" if _polar_server() == "sandbox" else "https://polar.sh"


def _polar_checkout_urls(co) -> Tuple[str, str]:
    """
    (url sesión checkout, url panel Polar Sales → Checkouts).
    La sesión suele ser buy.polar.sh; el panel usa organization_id + checkout id.
    """
    cid = _polar_optional_str(getattr(co, "id", None))
    oid = _polar_optional_str(getattr(co, "organization_id", None))
    session_url = _polar_optional_str(getattr(co, "url", None))
    dashboard_url = ""
    if cid:
        base = _polar_web_base()
        if oid:
            dashboard_url = f"{base}/dashboard/{oid}/sales/checkouts/{cid}"
        else:
            dashboard_url = f"{base}/dashboard/sales/checkouts/{cid}"
    return session_url, dashboard_url


def _checkout_failure_detail(co) -> str:
    """Texto legible para operador (metadata del procesador, p. ej. Stripe)."""
    ppm = getattr(co, "payment_processor_metadata", None)
    if isinstance(ppm, dict) and ppm:
        parts = [f"{k}={v}" for k, v in list(ppm.items())[:12]]
        return "; ".join(parts)[:1200]
    return ""


def _checkout_failed_already_notified(db: Session, checkout_id: str) -> bool:
    cid = (checkout_id or "").strip()[:36]
    if not cid:
        return False
    return (
        db.query(AuditEvent)
        .filter(
            AuditEvent.action == "billing.polar.checkout_failed",
            AuditEvent.resource_id == cid,
        )
        .first()
        is not None
    )


def apply_checkout_failed(db: Session, co, *, notify_source: str = "polar_webhook") -> Tuple[bool, str]:
    """
    Checkout en estado failed: auditoría + email al operador (idempotente por checkout_id).
    """
    if _checkout_status_str(co) != CheckoutStatus.FAILED.value:
        return False, "checkout no failed"

    checkout_id = _polar_optional_str(getattr(co, "id", None))
    if _checkout_failed_already_notified(db, checkout_id):
        return True, "aviso ya enviado (idempotente)"

    meta = getattr(co, "metadata", None) or {}
    prod_id = _resolve_product_id_from_payload(co)
    plan = _resolve_activation_plan(meta, prod_id) or "desconocido"
    ext = _polar_optional_str(getattr(co, "external_customer_id", None))
    em = _polar_optional_str(getattr(co, "customer_email", None))
    user = _find_user_for_polar(db, ext, em)
    detail_msg = _checkout_failure_detail(co) or "Pago no completado (Polar/Stripe)"
    session_url, dashboard_url = _polar_checkout_urls(co)

    record_audit_event(
        category="billing",
        action="billing.polar.checkout_failed",
        actor_user_id=user.id if user else None,
        subject_user_id=user.id if user else None,
        resource_type="polar_checkout",
        resource_id=checkout_id[:36] if checkout_id else None,
        detail={
            "plan": plan,
            "customer_email": em,
            "external_customer_id": ext,
            "status": CheckoutStatus.FAILED.value,
            "source": notify_source,
            "processor_detail": detail_msg[:500],
            "checkout_url": session_url,
            "polar_dashboard_url": dashboard_url,
        },
    )
    try:
        from app.auth.email_resend import notify_admin_payment_failed

        notify_admin_payment_failed(
            customer_email=em or (user.email if user else ""),
            plan_code=plan,
            source=notify_source,
            checkout_id=checkout_id,
            status=CheckoutStatus.FAILED.value,
            detail=detail_msg,
            checkout_url=session_url,
            polar_dashboard_url=dashboard_url,
        )
    except Exception:
        logger.warning("No se pudo enviar email de pago fallido (Polar)", exc_info=True)

    logger.info(
        "Polar checkout failed user=%s email=%s plan=%s checkout_id=%s source=%s",
        user.id if user else ext or "?",
        em or "?",
        plan,
        checkout_id,
        notify_source,
    )
    return True, "ok"


def fetch_checkout_and_handle_failed(
    db: Session, user: User, checkout_id: str
) -> Tuple[bool, str]:
    """
    Respaldo si el webhook no llegó: lee el checkout en Polar al cerrar el embed.
    Solo notifica si status=failed y el checkout pertenece al usuario.
    """
    cid = (checkout_id or "").strip()
    if not cid:
        return False, "checkout_id vacío"
    if not polar_checkout_configured():
        return False, "polar no configurado"
    try:
        co = _polar_client().checkouts.get(id=cid)
    except ResourceNotFound:
        return False, "checkout no encontrado en Polar"
    except PolarError as e:
        msg = (getattr(e, "message", None) or str(e))[:300]
        logger.warning("Polar checkouts.get falló: %s", msg, exc_info=True)
        return False, f"polar api: {msg}"

    ext = _polar_optional_str(getattr(co, "external_customer_id", None))
    if ext and ext != str(user.id):
        return False, "checkout no pertenece a este usuario"

    st = _checkout_status_str(co)
    if st == CheckoutStatus.FAILED.value:
        return apply_checkout_failed(db, co, notify_source="polar_embed_close")
    if st == CheckoutStatus.SUCCEEDED.value:
        return False, "checkout succeeded"
    return False, f"checkout status {st or 'unknown'}"


def apply_checkout_succeeded(db: Session, co) -> Tuple[bool, str]:
    """
    Si el checkout está succeeded, activa plan según metadata cr_plan o product_id Polar.
    """
    if _checkout_status_str(co) != CheckoutStatus.SUCCEEDED.value:
        return False, "checkout no succeeded"

    meta = getattr(co, "metadata", None) or {}
    prod_id = _resolve_product_id_from_payload(co)
    plan = _resolve_activation_plan(meta, prod_id)
    if not is_paid_checkout_plan(plan):
        return False, "sin cr_plan ni product_id Polar reconocible"

    ext = _polar_optional_str(getattr(co, "external_customer_id", None))
    em = _polar_optional_str(getattr(co, "customer_email", None))
    user = _find_user_for_polar(db, ext, em)
    if user is None:
        return False, "usuario no encontrado"

    cid = _polar_optional_str(getattr(co, "customer_id", None))
    checkout_id = _polar_optional_str(getattr(co, "id", None))
    return _commit_user_paid_plan_from_polar(
        db,
        user,
        plan,
        polar_customer_id=cid,
        checkout_id=checkout_id,
        audit_action="billing.polar.checkout_succeeded",
        invoice_dedupe_key=f"co-{checkout_id}" if checkout_id else "",
        billing_interval=_resolve_billing_interval(meta, prod_id),
        currency=_resolve_invoice_currency(meta, co),
    )


def apply_order_paid(db: Session, order) -> Tuple[bool, str]:
    """Webhook order.paid: pago confirmado (Polar recomienda este evento)."""
    cust = getattr(order, "customer", None)
    meta = getattr(order, "metadata", None) or {}
    if not isinstance(meta, dict):
        meta = {}
    pid = _resolve_product_id_from_payload(order)
    plan = _resolve_activation_plan(meta, pid)
    cmeta = {}
    if cust is not None:
        raw_cmeta = getattr(cust, "metadata", None) or {}
        if isinstance(raw_cmeta, dict):
            cmeta = raw_cmeta
    if not is_paid_checkout_plan(plan):
        plan = _resolve_activation_plan(cmeta, pid)
    if not is_paid_checkout_plan(plan):
        return False, "order sin cr_plan ni product_id reconocible"

    # Preferir metadata del checkout/order; completar con customer_metadata.
    merged = {**cmeta, **meta}

    ext = _polar_optional_str(getattr(cust, "external_id", None)) if cust is not None else ""
    em = _polar_optional_str(getattr(cust, "email", None)) if cust is not None else ""
    user = _find_user_for_polar(db, ext, em)
    if user is None:
        return False, "usuario no encontrado"

    try:
        from app.referrals.service import record_polar_commission

        record_polar_commission(db, user, order, plan_code=plan)
    except Exception:
        logger.warning("No se pudo anotar la comisión del referido", exc_info=True)
        db.rollback()
        user = _find_user_for_polar(db, ext, em)
        if user is None:
            return False, "usuario no encontrado"

    cid = _polar_optional_str(getattr(cust, "id", None)) if cust is not None else ""
    ch_id = _polar_optional_str(getattr(order, "checkout_id", None))
    oid = _polar_optional_str(getattr(order, "id", None))
    return _commit_user_paid_plan_from_polar(
        db,
        user,
        plan,
        polar_customer_id=cid,
        checkout_id=ch_id,
        audit_action="billing.polar.order_paid",
        audit_detail={"order_id": getattr(order, "id", None)},
        invoice_dedupe_key=f"ord-{oid}" if oid else "",
        billing_interval=_resolve_billing_interval(merged, pid),
        currency=_resolve_invoice_currency(merged, order),
    )


def apply_subscription_active(db: Session, sub) -> Tuple[bool, str]:
    """Webhook subscription.active: suscripción activa (útil si checkout.updated no se entregó)."""
    cust = getattr(sub, "customer", None)
    meta = getattr(sub, "metadata", None) or {}
    if not isinstance(meta, dict):
        meta = {}
    pid = _resolve_product_id_from_payload(sub)
    plan = _resolve_activation_plan(meta, pid)
    cmeta = {}
    if cust is not None:
        raw_cmeta = getattr(cust, "metadata", None) or {}
        if isinstance(raw_cmeta, dict):
            cmeta = raw_cmeta
    if not is_paid_checkout_plan(plan):
        plan = _resolve_activation_plan(cmeta, pid)
    if not is_paid_checkout_plan(plan):
        return False, "subscription sin cr_plan ni product_id reconocible"

    merged = {**cmeta, **meta}

    ext = _polar_optional_str(getattr(cust, "external_id", None)) if cust is not None else ""
    em = _polar_optional_str(getattr(cust, "email", None)) if cust is not None else ""
    user = _find_user_for_polar(db, ext, em)
    if user is None:
        return False, "usuario no encontrado"

    cid = _polar_optional_str(getattr(cust, "id", None)) if cust is not None else ""
    ch_id = _polar_optional_str(getattr(sub, "checkout_id", None))
    sid = _polar_optional_str(getattr(sub, "id", None))
    return _commit_user_paid_plan_from_polar(
        db,
        user,
        plan,
        polar_customer_id=cid,
        checkout_id=ch_id,
        audit_action="billing.polar.subscription_active",
        audit_detail={"subscription_id": getattr(sub, "id", None)},
        invoice_dedupe_key=f"sub-{sid}" if sid else "",
        billing_interval=_resolve_billing_interval(merged, pid),
        currency=_resolve_invoice_currency(merged, sub),
    )


def apply_order_refunded(db: Session, order) -> Tuple[bool, str]:
    """
    Reembolso total del pedido: revoca acceso de pago en CreceRank (aunque en Polar «revoke benefits» sea false).
    """
    if not _order_is_fully_refunded(order):
        return False, "pedido no totalmente reembolsado"

    cust = getattr(order, "customer", None)
    ext = _polar_optional_str(getattr(cust, "external_id", None)) if cust is not None else ""
    em = _polar_optional_str(getattr(cust, "email", None)) if cust is not None else ""
    user = _find_user_for_polar(db, ext, em)
    if user is None:
        return False, "usuario no encontrado"

    return _downgrade_user_after_polar_revoke(
        db,
        user,
        audit_action="billing.polar.order_refunded",
        audit_extra={
            "order_id": getattr(order, "id", None),
            "order_status": _order_status_str(order),
        },
    )


def _end_paid_plan_from_polar_subscription(db: Session, sub, *, audit_action: str) -> Tuple[bool, str]:
    """Suscripción cancelada o revocada en Polar: Prueba con el trial ya vencido."""
    pid = _resolve_product_id_from_payload(sub)
    if not is_paid_checkout_plan(plan_from_polar_product_id(pid) or ""):
        return False, "suscripción no es producto CreceRank conocido"

    cust = getattr(sub, "customer", None)
    ext = _polar_optional_str(getattr(cust, "external_id", None)) if cust is not None else ""
    em = _polar_optional_str(getattr(cust, "email", None)) if cust is not None else ""
    user = _find_user_for_polar(db, ext, em)
    if user is None:
        return False, "usuario no encontrado"

    return _downgrade_user_after_polar_revoke(
        db,
        user,
        audit_action=audit_action,
        audit_extra={"subscription_id": getattr(sub, "id", None)},
        expire_trial=True,
    )


def apply_subscription_revoked(db: Session, sub) -> Tuple[bool, str]:
    """
    Polar revocó la suscripción (acceso cortado). Prueba con el trial ya vencido.
    """
    return _end_paid_plan_from_polar_subscription(
        db, sub, audit_action="billing.polar.subscription_revoked"
    )


def apply_subscription_canceled(db: Session, sub) -> Tuple[bool, str]:
    """
    El cliente canceló en Polar. Aunque el período pago no haya terminado, queda en Prueba con el trial vencido.
    """
    return _end_paid_plan_from_polar_subscription(
        db, sub, audit_action="billing.polar.subscription_canceled"
    )


def process_polar_webhook(db: Session, body: bytes, headers: dict) -> Tuple[bool, str]:
    """
    Valida firma: pagos, reembolsos y revocación.
    Suscribí en polar.sh (misma URL y secret): checkout.updated, order.paid, subscription.active,
    subscription.canceled, order.refunded, subscription.revoked.
    """
    secret = (os.getenv("POLAR_WEBHOOK_SECRET") or "").strip()
    if not secret:
        raise RuntimeError("POLAR_WEBHOOK_SECRET no configurado")

    event = validate_event(body, headers, secret)

    if isinstance(event, WebhookCheckoutUpdatedPayload):
        st = _checkout_status_str(event.data)
        if st == CheckoutStatus.FAILED.value:
            applied, msg = apply_checkout_failed(db, event.data, notify_source="polar_webhook")
            return applied, f"checkout.updated (failed): {msg}"
        applied, msg = apply_checkout_succeeded(db, event.data)
        detail = f"checkout.updated: {msg}"
        if not applied and st == CheckoutStatus.SUCCEEDED.value:
            logger.warning("Polar: checkout succeeded pero no se activó plan en BD (%s)", msg)
        return applied, detail
    if isinstance(event, WebhookOrderPaidPayload):
        applied, msg = apply_order_paid(db, event.data)
        detail = f"order.paid: {msg}"
        if not applied:
            logger.warning("Polar: order.paid no actualizó usuario (%s)", msg)
        return applied, detail
    if isinstance(event, WebhookSubscriptionActivePayload):
        applied, msg = apply_subscription_active(db, event.data)
        detail = f"subscription.active: {msg}"
        if not applied:
            logger.warning("Polar: subscription.active no actualizó usuario (%s)", msg)
        return applied, detail
    if isinstance(event, WebhookOrderRefundedPayload):
        applied, msg = apply_order_refunded(db, event.data)
        return applied, f"order.refunded: {msg}"
    if isinstance(event, WebhookSubscriptionRevokedPayload):
        applied, msg = apply_subscription_revoked(db, event.data)
        return applied, f"subscription.revoked: {msg}"
    if isinstance(event, WebhookSubscriptionCanceledPayload):
        applied, msg = apply_subscription_canceled(db, event.data)
        return applied, f"subscription.canceled: {msg}"

    ev_type = getattr(event, "type", None) or type(event).__name__
    return False, f"evento ignorado: {ev_type}"
