"""Suscripciones de la App Store (StoreKit 2).

Los product IDs tienen que existir en App Store Connect, en un solo grupo,
con estos identificadores exactos (también en la shell iOS y en la SPA):

- com.crecerank.app.inicial.month
- com.crecerank.app.inicial.year
- com.crecerank.app.profesional.month
- com.crecerank.app.profesional.year
- com.crecerank.app.agencia.month
- com.crecerank.app.agencia.year

Verificación: JWS de StoreKit contra los certificados raíz de Apple.
Producción exige APPLE_APP_APPLE_ID (el id numérico de la app, no el bundle).
Sandbox no lo exige. APPLE_BUNDLE_ID por defecto es com.crecerank.app.
Las compras de Xcode (StoreKit Testing) van sin firma: solo con APPLE_IAP_ALLOW_XCODE=1.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Sequence

from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.models import User
from app.plans import (
    PLAN_AGENCIA,
    PLAN_INICIAL,
    PLAN_PRUEBA,
    PLAN_PROFESIONAL,
    is_paid_checkout_plan,
    is_platform_admin,
    stored_plan,
)

logger = logging.getLogger(__name__)

APPLE_BUNDLE_ID_DEFAULT = "com.crecerank.app"
APPLE_PRODUCT_PREFIX = "com.crecerank.app."

# Sufijo después del bundle: plan.intervalo
APPLE_PRODUCT_SUFFIXES = {
    "inicial.month": (PLAN_INICIAL, "month"),
    "inicial.year": (PLAN_INICIAL, "year"),
    "profesional.month": (PLAN_PROFESIONAL, "month"),
    "profesional.year": (PLAN_PROFESIONAL, "year"),
    "agencia.month": (PLAN_AGENCIA, "month"),
    "agencia.year": (PLAN_AGENCIA, "year"),
}

_PLAN_RANK = {PLAN_INICIAL: 1, PLAN_PROFESIONAL: 2, PLAN_AGENCIA: 3}
_ROOTS: Optional[list] = None


def apple_product_id(plan: str, interval: str) -> Optional[str]:
    iv = "year" if (interval or "").strip().lower() in ("year", "yearly", "annual") else "month"
    p = (plan or "").strip().lower()
    suffix = f"{p}.{iv}"
    if suffix not in APPLE_PRODUCT_SUFFIXES:
        return None
    return f"{APPLE_PRODUCT_PREFIX}{suffix}"


def plan_from_apple_product_id(product_id: Optional[str]) -> Optional[tuple]:
    pid = (product_id or "").strip()
    if not pid.startswith(APPLE_PRODUCT_PREFIX):
        return None
    return APPLE_PRODUCT_SUFFIXES.get(pid[len(APPLE_PRODUCT_PREFIX) :])


@dataclass
class DecodedAppleTransaction:
    product_id: str
    plan: str
    interval: str
    original_transaction_id: str
    transaction_id: str
    expires_at: Optional[datetime]
    revoked: bool
    app_account_token: Optional[str] = None


def _ms_to_utc(ms: Optional[int]) -> Optional[datetime]:
    if ms is None:
        return None
    try:
        return datetime.fromtimestamp(int(ms) / 1000.0, tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def transaction_is_active(tx: DecodedAppleTransaction, now: Optional[datetime] = None) -> bool:
    if tx.revoked or not tx.plan:
        return False
    expires = _as_utc(tx.expires_at)
    if expires is None:
        return False
    return expires > (now or datetime.now(timezone.utc))


def choose_entitlement(transactions: Sequence[DecodedAppleTransaction]) -> Optional[DecodedAppleTransaction]:
    active = [tx for tx in transactions if transaction_is_active(tx)]
    if not active:
        return None
    active.sort(
        key=lambda tx: (_PLAN_RANK.get(tx.plan, 0), _as_utc(tx.expires_at) or datetime.min.replace(tzinfo=timezone.utc)),
        reverse=True,
    )
    return active[0]


def apple_billing_is_current(user: Optional[User], now: Optional[datetime] = None) -> bool:
    if user is None:
        return False
    provider = getattr(user, "billing_provider", None)
    if not isinstance(provider, str) or provider.strip().lower() != "apple":
        return False
    expires = _as_utc(getattr(user, "apple_expires_at", None))
    if expires is None:
        return False
    return expires > (now or datetime.now(timezone.utc))


def _root_certificates() -> list:
    global _ROOTS
    if _ROOTS is not None:
        return _ROOTS
    folder = Path(__file__).resolve().parent / "certs"
    blobs = []
    for name in ("AppleRootCA-G3.cer", "AppleRootCA-G2.cer"):
        path = folder / name
        if not path.is_file():
            raise RuntimeError(f"Falta el certificado raíz de Apple: {path.name}")
        blobs.append(path.read_bytes())
    _ROOTS = blobs
    return _ROOTS


def _bundle_id() -> str:
    return (os.getenv("APPLE_BUNDLE_ID") or APPLE_BUNDLE_ID_DEFAULT).strip() or APPLE_BUNDLE_ID_DEFAULT


def _app_apple_id() -> Optional[int]:
    raw = (os.getenv("APPLE_APP_APPLE_ID") or "").strip()
    if raw.isdigit():
        return int(raw)
    return None


def _online_checks() -> bool:
    raw = (os.getenv("APPLE_IAP_ONLINE_CHECKS") or "1").strip().lower()
    return raw not in ("0", "false", "no")


def _allow_xcode_transactions() -> bool:
    """
    Las compras de StoreKit Testing (Xcode) no llevan firma de Apple: cualquiera puede
    fabricar una. Solo se aceptan si se pide a propósito, en desarrollo local.
    """
    raw = (os.getenv("APPLE_IAP_ALLOW_XCODE") or "").strip().lower()
    return raw in ("1", "true", "yes")


def _verifiers():
    from appstoreserverlibrary.models.Environment import Environment
    from appstoreserverlibrary.signed_data_verifier import SignedDataVerifier

    roots = _root_certificates()
    bundle = _bundle_id()
    app_id = _app_apple_id()
    online = _online_checks()
    specs = [(Environment.SANDBOX, None, online)]
    if _allow_xcode_transactions():
        specs.append((Environment.XCODE, None, False))
    if app_id is not None:
        specs.insert(0, (Environment.PRODUCTION, app_id, online))
    return [
        SignedDataVerifier(roots, checks, env, bundle, apple_id)
        for env, apple_id, checks in specs
    ]


def _verify_call(method: str, signed: str):
    from appstoreserverlibrary.signed_data_verifier import VerificationException

    last_error = None
    for verifier in _verifiers():
        try:
            return getattr(verifier, method)(signed)
        except VerificationException as exc:
            last_error = exc
            continue
    if last_error is not None:
        raise last_error
    raise RuntimeError("No hay verificador de App Store configurado.")


def decoded_from_payload(payload) -> DecodedAppleTransaction:
    product_id = (getattr(payload, "productId", None) or "").strip()
    mapped = plan_from_apple_product_id(product_id)
    plan, interval = mapped if mapped else ("", "")
    token = getattr(payload, "appAccountToken", None)
    token_s = str(token).strip() if token else ""
    return DecodedAppleTransaction(
        product_id=product_id,
        plan=plan,
        interval=interval,
        original_transaction_id=(getattr(payload, "originalTransactionId", None) or "").strip(),
        transaction_id=(getattr(payload, "transactionId", None) or "").strip(),
        expires_at=_ms_to_utc(getattr(payload, "expiresDate", None)),
        revoked=getattr(payload, "revocationDate", None) is not None,
        app_account_token=token_s or None,
    )


def verify_signed_transaction(signed: str) -> DecodedAppleTransaction:
    payload = _verify_call("verify_and_decode_signed_transaction", signed)
    return decoded_from_payload(payload)


def verify_notification_transaction(signed_payload: str) -> Optional[DecodedAppleTransaction]:
    notification = _verify_call("verify_and_decode_notification", signed_payload)
    data = getattr(notification, "data", None)
    signed_tx = getattr(data, "signedTransactionInfo", None) if data is not None else None
    if not signed_tx:
        return None
    return verify_signed_transaction(signed_tx)


def _other_owner(db: Session, original_transaction_id: str, user_id: str) -> Optional[User]:
    if not original_transaction_id:
        return None
    row = (
        db.query(User)
        .filter(User.apple_original_transaction_id == original_transaction_id)
        .first()
    )
    if row is not None and str(row.id) != str(user_id):
        return row
    return None


def _token_matches_user(tx: DecodedAppleTransaction, user: User) -> bool:
    token = (tx.app_account_token or "").strip().lower()
    if not token:
        return True
    return token == str(user.id or "").strip().lower()


def _schedule_mailerlite(user: User) -> None:
    try:
        from app.integrations.mailerlite import schedule_mailerlite_sync_for_user

        schedule_mailerlite_sync_for_user(user)
    except Exception:
        logger.warning("MailerLite sync tras Apple IAP", exc_info=True)


def _audit(user: User, action: str, detail: dict) -> None:
    record_audit_event(
        category="billing",
        action=action,
        actor_user_id=user.id,
        subject_user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        detail=detail,
    )


def grant_apple_entitlement(user: User, tx: DecodedAppleTransaction) -> str:
    """Mutación en memoria. 'unchanged' si el plan y el producto ya coincidían."""
    if is_platform_admin(user):
        return "admin"
    prev_plan = stored_plan(user)
    prev_exp = _as_utc(getattr(user, "apple_expires_at", None))
    new_exp = _as_utc(tx.expires_at)
    same_product = (
        prev_plan == tx.plan
        and (getattr(user, "billing_provider", None) or "") == "apple"
        and (getattr(user, "apple_product_id", None) or "") == tx.product_id
        and getattr(user, "trial_ends_at", None) is None
    )
    user.plan = tx.plan
    user.trial_ends_at = None
    user.billing_provider = "apple"
    user.apple_original_transaction_id = tx.original_transaction_id
    user.apple_product_id = tx.product_id
    user.apple_expires_at = new_exp
    user.payment_method_external_id = f"apple_ot_{tx.original_transaction_id}"[:128]
    user.payment_method_summary = "App Store"
    if same_product and prev_exp == new_exp:
        return "unchanged"
    if same_product:
        return "renewed"
    return "granted"


def revoke_apple_entitlement(user: User) -> bool:
    if is_platform_admin(user):
        return False
    if (getattr(user, "billing_provider", None) or "") != "apple":
        return False
    if not is_paid_checkout_plan(stored_plan(user)):
        return False
    now = datetime.now(timezone.utc)
    user.plan = PLAN_PRUEBA
    user.trial_ends_at = now - timedelta(seconds=1)
    user.billing_provider = None
    user.apple_expires_at = now - timedelta(seconds=1)
    user.apple_product_id = None
    user.payment_method_external_id = None
    user.payment_method_summary = None
    return True


def sync_apple_transactions(
    db: Session,
    user: User,
    transactions: Sequence[DecodedAppleTransaction],
) -> tuple:
    """
    Aplica la suscripción activa de mayor rango. Si la transacción de esta cuenta
    ya venció, baja a Prueba. No toca un plan Polar vigente.
    Devuelve (applied, detail).
    """
    if is_platform_admin(user):
        return False, "omitir cuenta admin plataforma"

    eligible = []
    foreign = 0
    token_mismatch = 0
    for tx in transactions:
        if not tx.original_transaction_id or not tx.plan:
            continue
        if _other_owner(db, tx.original_transaction_id, user.id) is not None:
            foreign += 1
            continue
        if not _token_matches_user(tx, user):
            token_mismatch += 1
            continue
        if transaction_is_active(tx):
            eligible.append(tx)

    if transactions and not eligible and foreign and foreign == len([t for t in transactions if t.plan]):
        return False, "linked_elsewhere"
    if transactions and not eligible and token_mismatch and not foreign:
        known = [t for t in transactions if t.plan]
        if known and token_mismatch == len(known):
            return False, "token_mismatch"

    chosen = choose_entitlement(eligible)
    if chosen is not None:
        status = grant_apple_entitlement(user, chosen)
        db.commit()
        db.refresh(user)
        if status == "granted":
            try:
                from app.referrals.service import record_apple_sale

                record_apple_sale(db, user)
            except Exception:
                import logging

                logging.getLogger(__name__).warning("No se pudo anotar la venta Apple del referido", exc_info=True)
        if status in ("granted", "renewed"):
            _audit(
                user,
                "apple_iap_grant",
                {
                    "status": status,
                    "plan": chosen.plan,
                    "product_id": chosen.product_id,
                    "original_transaction_id": chosen.original_transaction_id,
                    "expires_at": _as_utc(chosen.expires_at).isoformat() if chosen.expires_at else None,
                },
            )
            _schedule_mailerlite(user)
            return True, status
        return False, status

    own_id = (getattr(user, "apple_original_transaction_id", None) or "").strip()
    owns_expired = bool(
        own_id
        and any(
            tx.original_transaction_id == own_id and not transaction_is_active(tx)
            for tx in transactions
        )
    )
    if owns_expired and revoke_apple_entitlement(user):
        db.commit()
        db.refresh(user)
        _audit(user, "apple_iap_revoke", {"to_plan": PLAN_PRUEBA, "original_transaction_id": own_id})
        _schedule_mailerlite(user)
        return True, "revoked"
    return False, "sin suscripción activa"


def user_for_original_transaction(db: Session, original_transaction_id: str) -> Optional[User]:
    oid = (original_transaction_id or "").strip()
    if not oid:
        return None
    return db.query(User).filter(User.apple_original_transaction_id == oid).first()
