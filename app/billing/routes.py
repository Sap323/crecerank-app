"""
Facturación / suscripción (mock o Polar checkout embebido + webhooks).
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from polar_sdk.webhooks import WebhookVerificationError

from app.database import get_db

logger = logging.getLogger(__name__)
from app.auth.native_client import ios_supports_iap, is_ios_client
from app.auth.routes import get_current_user
from app.auth.models import User
from app.billing.models import SubscriptionInvoice
from app.plans import (
    PLAN_ADMIN,
    PLAN_PRUEBA,
    TRIAL_DAYS,
    effective_plan,
    has_payment_method_linked,
    is_paid_checkout_plan,
    monthly_price_usd,
    plan_can_start_paid_checkout,
    plan_display_name,
    stored_plan,
    trial_end_utc,
)
from app.audit.service import record_audit_event
from app.billing.mock_guard import require_mock_billing_allowed

router = APIRouter()


class MockPaymentBody(BaseModel):
    last4: str = Field(default="4242", min_length=4, max_length=4)


class SubscribeBody(BaseModel):
    plan: str = Field(..., description="inicial | profesional | agencia")


class PolarCheckoutBody(BaseModel):
    plan: str = Field(..., description="inicial | profesional | agencia")
    embed_origin: str = Field(..., min_length=12, max_length=512, description="Origen de la SPA, ej. http://localhost:5173")
    interval: str = Field(default="month", description="month | year")
    currency: str = Field(default="usd", description="usd | eur")


class PolarCheckoutClosedBody(BaseModel):
    checkout_id: str = Field(..., min_length=8, max_length=64, description="ID del checkout Polar al cerrar el embed")


class AppleTransactionsBody(BaseModel):
    signed_transactions: list[str] = Field(..., min_length=1, max_length=12)


def _reject_ios_billing(request: Request) -> None:
    if is_ios_client(request):
        raise HTTPException(status_code=403, detail="Billing is not available in the iOS app.")


@router.get("/subscription")
def get_subscription_summary(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.billing.polar_checkout import polar_api_environment, polar_checkout_configured

    plan = effective_plan(user)
    price = monthly_price_usd(plan)
    te = trial_end_utc(user)
    polar_on = polar_checkout_configured() and not is_ios_client(request)
    polar_env = polar_api_environment() if polar_on else None
    return {
        "plan": plan,
        "plan_name": plan_display_name(plan),
        "plan_stored": stored_plan(user),
        "monthly_price_usd": price,
        "currency": "USD",
        "trial_ends_at": te.isoformat() if te else None,
        "has_payment_method": has_payment_method_linked(user),
        "polar_checkout_enabled": polar_on,
        "apple_iap": ios_supports_iap(request),
        "billing_provider": (getattr(user, "billing_provider", None) or None),
        "polar_api_environment": polar_env,
        "can_cancel_paid_plan": is_paid_checkout_plan(stored_plan(user)),
        "note": (
            (
                "Pagos con Polar (checkout embebido). Por defecto la API usa Polar producción; POLAR_SERVER=sandbox solo si usás sandbox.polar.sh."
                if polar_env == "production"
                else "Pagos con Polar (checkout embebido) en modo sandbox (POLAR_SERVER=sandbox)."
            )
            if polar_on
            else "Cobro con tarjeta: simulación local si Polar no está configurado."
        ),
    }


@router.post("/subscription/cancel")
def cancel_paid_subscription(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Devuelve la cuenta a plan Prueba con un nuevo período de trial y quita el método de pago local.
    No cancela la suscripción en Polar: el usuario debe gestionar cobros recurrentes en el portal Polar si aplica.
    """
    prev = stored_plan(user)
    if prev == PLAN_ADMIN:
        raise HTTPException(status_code=400, detail="Las cuentas con plan Admin en la base no usan esta acción.")
    if not is_paid_checkout_plan(prev):
        raise HTTPException(
            status_code=400,
            detail="Solo podés cancelar si tu plan guardado es Inicial, Profesional o Agencia.",
        )
    now = datetime.now(timezone.utc)
    user.plan = PLAN_PRUEBA
    user.trial_ends_at = now + timedelta(days=TRIAL_DAYS)
    user.payment_method_external_id = None
    user.payment_method_summary = None
    db.commit()
    db.refresh(user)
    from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

    schedule_mailerlite_sync_for_user(user)
    plan_eff = effective_plan(user)
    te = trial_end_utc(user)
    record_audit_event(
        category="billing",
        action="billing.subscription.cancel_local",
        actor_user_id=user.id,
        subject_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        detail={"from_plan": prev},
    )
    return {
        "ok": True,
        "plan": plan_eff,
        "plan_name": plan_display_name(plan_eff),
        "plan_stored": stored_plan(user),
        "trial_ends_at": te.isoformat() if te else None,
    }


@router.post("/payment-method/mock")
def attach_mock_payment_method(
    body: MockPaymentBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Vincula un método de pago ficticio (placeholder hasta Polar)."""
    require_mock_billing_allowed()
    last4 = (body.last4 or "4242").strip()[:4]
    if not last4.isdigit():
        raise HTTPException(status_code=400, detail="last4 debe ser 4 dígitos")
    ext = f"mock_pm_{uuid.uuid4().hex[:24]}"
    user.payment_method_external_id = ext
    user.payment_method_summary = f"Tarjeta simulada ·••• {last4} (Polar próximamente)"
    db.commit()
    record_audit_event(
        category="billing",
        action="billing.payment_method.mock_attached",
        actor_user_id=user.id,
        subject_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        detail={"last4": last4},
    )
    return {
        "ok": True,
        "payment_method_external_id": ext,
        "payment_method_summary": user.payment_method_summary,
    }


@router.post("/subscribe")
def subscribe_after_trial(
    body: SubscribeBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Activa plan Inicial, Profesional o Agencia con cobro mensual simulado (factura emitida).
    Requiere método de pago vinculado (mock o futuro Polar).
    """
    _reject_ios_billing(request)
    require_mock_billing_allowed()
    if not has_payment_method_linked(user):
        raise HTTPException(
            status_code=400,
            detail="Primero vinculá un método de pago.",
        )
    new_plan = (body.plan or "").strip().lower()
    if not is_paid_checkout_plan(new_plan):
        raise HTTPException(status_code=400, detail="Plan inválido: elegí inicial, profesional o agencia")
    prev = stored_plan(user)
    if not plan_can_start_paid_checkout(prev):
        raise HTTPException(status_code=400, detail="Tu cuenta no está en un estado que permita esta suscripción")
    user.plan = new_plan
    user.trial_ends_at = None
    price = monthly_price_usd(new_plan) or 0
    cents = int(round(price * 100))
    now = datetime.now(timezone.utc)
    inv = SubscriptionInvoice(
        id=str(uuid.uuid4()),
        user_id=user.id,
        invoice_number=f"CR-{now.strftime('%Y%m%d')}-{user.id[:8].upper()}",
        plan_code=new_plan,
        amount_cents=cents,
        currency="USD",
        description=f"Suscripción {plan_display_name(new_plan)} — primer mes (simulado)",
        status="paid",
        paid_at=now,
        period_start=now,
        period_end=now + timedelta(days=30),
    )
    db.add(inv)
    db.commit()
    db.refresh(user)
    from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

    schedule_mailerlite_sync_for_user(user)
    record_audit_event(
        category="billing",
        action="billing.subscribe",
        actor_user_id=user.id,
        subject_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        detail={"from_plan": prev, "to_plan": new_plan, "invoice_id": inv.id},
    )
    try:
        from app.auth.email_resend import notify_admin_new_purchase

        notify_admin_new_purchase(
            customer_email=user.email or "",
            plan_code=new_plan,
            source="mock_subscribe",
            invoice_id=inv.id,
        )
    except Exception:
        logger.warning("No se pudo enviar email de aviso de compra (subscribe mock)", exc_info=True)
    return {
        "ok": True,
        "plan": effective_plan(user),
        "plan_name": plan_display_name(effective_plan(user)),
        "invoice_id": inv.id,
    }


@router.post("/polar/checkout-session")
def polar_create_checkout_session(
    body: PolarCheckoutBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Devuelve la URL de checkout Polar para abrirla con @polar-sh/checkout (embed)."""
    _reject_ios_billing(request)
    from app.billing.polar_checkout import (
        create_embed_checkout_url,
        normalize_billing_interval,
        normalize_checkout_currency,
        polar_checkout_configured,
        product_id_for_plan,
    )

    if not polar_checkout_configured():
        raise HTTPException(status_code=503, detail="Polar no está configurado (POLAR_ACCESS_TOKEN y product IDs).")
    new_plan = (body.plan or "").strip().lower()
    if not is_paid_checkout_plan(new_plan):
        raise HTTPException(status_code=400, detail="Plan inválido: inicial, profesional o agencia")
    interval = normalize_billing_interval(body.interval)
    currency = normalize_checkout_currency(body.currency)
    if not product_id_for_plan(new_plan, interval):
        raise HTTPException(
            status_code=503,
            detail=(
                "Producto Polar anual no configurado (POLAR_PRODUCT_ID_*_YEARLY)."
                if interval == "year"
                else "Producto Polar no configurado para ese plan."
            ),
        )
    prev = stored_plan(user)
    if not plan_can_start_paid_checkout(prev):
        raise HTTPException(status_code=400, detail="Tu cuenta no permite contratar este plan desde acá.")
    try:
        from app.referrals.service import checkout_discount_code, checkout_discount_id

        url, checkout_id = create_embed_checkout_url(
            plan=new_plan,
            embed_origin=body.embed_origin,
            user=user,
            interval=interval,
            currency=currency,
            discount_id=checkout_discount_id(db, user),
            discount_code=checkout_discount_code(db, user),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Polar: {e!s}") from e
    return {"checkout_url": url, "checkout_id": checkout_id or None}


@router.post("/polar/report-checkout-closed")
def polar_report_checkout_closed(
    body: PolarCheckoutClosedBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Al cerrar el checkout embebido: consulta estado en Polar y avisa por email si el pago falló
    (respaldo del webhook checkout.updated con status failed).
    """
    from app.billing.polar_checkout import fetch_checkout_and_handle_failed, polar_checkout_configured

    if not polar_checkout_configured():
        raise HTTPException(status_code=503, detail="Polar no está configurado.")
    try:
        notified, detail = fetch_checkout_and_handle_failed(db, user, body.checkout_id)
    except Exception as e:
        logger.warning("polar_report_checkout_closed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=f"Polar: {e!s}") from e
    return {"ok": True, "notified": notified, "detail": detail}


@router.post("/polar/sync-subscription")
def polar_sync_subscription_after_checkout(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Tras pagar en el checkout embebido: alinea el plan en BD con la suscripción activa en Polar
    (GET customer state por external_id). Útil si el webhook no actualizó la fila.
    """
    from app.billing.polar_checkout import polar_checkout_configured, sync_user_plan_from_polar_api

    if not polar_checkout_configured():
        raise HTTPException(status_code=503, detail="Polar no está configurado.")
    applied, detail = sync_user_plan_from_polar_api(db, user)
    db.refresh(user)
    return {"ok": True, "applied": applied, "detail": detail}


@router.post("/apple/transactions")
def apple_confirm_transactions(
    body: AppleTransactionsBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Valida los JWS de StoreKit 2 y activa el plan de la suscripción vigente."""
    from appstoreserverlibrary.signed_data_verifier import VerificationException

    from app.billing.apple_iap import sync_apple_transactions, verify_signed_transaction

    decoded = []
    try:
        for signed in body.signed_transactions:
            token = (signed or "").strip()
            if not token or len(token) > 20000:
                raise HTTPException(status_code=400, detail="La compra de Apple no tiene un recibo válido.")
            decoded.append(verify_signed_transaction(token))
    except VerificationException as exc:
        logger.warning("apple_iap verify failed: %s", exc)
        raise HTTPException(status_code=400, detail="No pudimos verificar la compra con Apple.") from exc
    except RuntimeError as exc:
        logger.warning("apple_iap verify config: %s", exc)
        raise HTTPException(status_code=503, detail="Los pagos de App Store no están configurados.") from exc

    applied, detail = sync_apple_transactions(db, user, decoded)
    if detail == "linked_elsewhere":
        raise HTTPException(status_code=409, detail="Esta suscripción de Apple ya está vinculada a otra cuenta.")
    if detail == "token_mismatch":
        raise HTTPException(status_code=403, detail="Esta compra de Apple no corresponde a tu cuenta.")
    db.refresh(user)
    return {
        "ok": True,
        "applied": applied,
        "detail": detail,
        "plan": stored_plan(user),
    }


@router.post("/apple/notifications")
async def apple_server_notification(request: Request, db: Session = Depends(get_db)):
    """App Store Server Notifications V2. La firma es el JWS de Apple."""
    from appstoreserverlibrary.signed_data_verifier import VerificationException

    from app.billing.apple_iap import (
        sync_apple_transactions,
        user_for_original_transaction,
        verify_notification_transaction,
    )

    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="JSON inválido") from exc
    signed = ""
    if isinstance(payload, dict):
        signed = str(payload.get("signedPayload") or "").strip()
    if not signed:
        raise HTTPException(status_code=400, detail="Falta signedPayload")
    try:
        tx = verify_notification_transaction(signed)
    except VerificationException as exc:
        logger.warning("apple notification verify failed: %s", exc)
        raise HTTPException(status_code=400, detail="Firma de Apple inválida") from exc
    except RuntimeError as exc:
        logger.warning("apple notification config: %s", exc)
        raise HTTPException(status_code=503, detail="App Store no está configurado") from exc
    if tx is None:
        return {"ok": True, "handled": False, "detail": "sin transacción"}
    user = user_for_original_transaction(db, tx.original_transaction_id)
    if user is None:
        logger.info("apple notification sin usuario original=%s", tx.original_transaction_id)
        return {"ok": True, "handled": False, "detail": "usuario no vinculado"}
    applied, detail = sync_apple_transactions(db, user, [tx])
    logger.info("apple notification applied=%s detail=%s user=%s", applied, detail, user.id)
    return {"ok": True, "handled": True, "applied": applied, "detail": detail}


@router.post("/polar/webhook")
async def polar_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Webhook Standard Webhooks (Polar). Configurá la URL pública + POLAR_WEBHOOK_SECRET.
    Evento útil: checkout.updated (status succeeded).
    """
    from app.billing.polar_checkout import process_polar_webhook

    body_bytes = await request.body()
    headers = {k: v for k, v in request.headers.items()}
    try:
        handled, detail = process_polar_webhook(db, body_bytes, headers)
    except WebhookVerificationError:
        raise HTTPException(status_code=403, detail="Firma de webhook inválida")
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    # Polar no siempre muestra el JSON de respuesta en el panel; esto queda en logs (p. ej. Render).
    logger.info("polar_webhook handled=%s detail=%s", handled, detail)
    return {"ok": True, "handled": handled, "detail": detail}


@router.get("/invoices")
def list_invoices(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = (
        db.query(SubscriptionInvoice)
        .filter(SubscriptionInvoice.user_id == user.id)
        .order_by(SubscriptionInvoice.issued_at.desc())
    )
    rows = q.all()
    out = []
    for inv in rows:
        out.append(
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "plan_code": inv.plan_code,
                "amount_cents": inv.amount_cents,
                "currency": inv.currency,
                "description": inv.description,
                "status": inv.status,
                "issued_at": inv.issued_at.isoformat() if inv.issued_at else None,
                "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
                "period_start": inv.period_start.isoformat() if inv.period_start else None,
                "period_end": inv.period_end.isoformat() if inv.period_end else None,
            }
        )
    return {"invoices": out}


@router.post("/seed-demo-invoice")
def seed_demo_invoice(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Solo para desarrollo/demo: crea una factura de ejemplo si no hay ninguna."""
    import os

    if os.getenv("ALLOW_BILLING_SEED", "").lower() not in ("1", "true", "yes"):
        raise HTTPException(status_code=404, detail="Not found")
    exists = db.query(SubscriptionInvoice).filter(SubscriptionInvoice.user_id == user.id).first()
    if exists:
        return {"ok": True, "message": "Ya tenés facturas"}
    plan = effective_plan(user)
    price = monthly_price_usd(plan) or 0
    cents = int(round(price * 100)) if price else 0
    now = datetime.now(timezone.utc)
    inv = SubscriptionInvoice(
        id=str(uuid.uuid4()),
        user_id=user.id,
        invoice_number=f"CR-{now.strftime('%Y%m')}-{user.id[:6].upper()}",
        plan_code=plan,
        amount_cents=cents,
        currency="USD",
        description=f"Suscripción {plan_display_name(plan)} — período de ejemplo",
        status="paid",
        paid_at=now,
        period_start=now - timedelta(days=30),
        period_end=now,
    )
    db.add(inv)
    db.commit()
    return {"ok": True, "invoice_id": inv.id}
