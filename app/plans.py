"""
Planes de suscripción: límites por marca/prompt, prueba gratis y detección de admin.
"""
import logging
import math
import os
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Optional

from app.public_env import is_production_https

if TYPE_CHECKING:
    from app.auth.models import User

logger = logging.getLogger(__name__)

PLAN_PRUEBA = "prueba"
PLAN_INICIAL = "inicial"
PLAN_PROFESIONAL = "profesional"
PLAN_AGENCIA = "agencia"
PLAN_ADMIN = "admin"
# Colegas / equipo interno: 10 marcas, 20 prompts; sin análisis automático semanal (cron).
PLAN_EQUIPO = "equipo"
# Alta por un referido (PACS): mismos límites que Inicial, sin cron semanal.
PLAN_CORTESIA = "cortesia"

VALID_PLANS = (
    PLAN_PRUEBA,
    PLAN_INICIAL,
    PLAN_PROFESIONAL,
    PLAN_AGENCIA,
    PLAN_ADMIN,
    PLAN_EQUIPO,
    PLAN_CORTESIA,
)
# Planes de pago contratables (Polar / mock subscribe).
PAID_CHECKOUT_PLANS = (PLAN_INICIAL, PLAN_PROFESIONAL, PLAN_AGENCIA)


def is_paid_checkout_plan(plan: str) -> bool:
    return (plan or "").strip().lower() in PAID_CHECKOUT_PLANS


def plan_can_start_paid_checkout(plan: str) -> bool:
    """Prueba, equipo, cortesía o un plan de pago pueden pasar a Inicial, Profesional o Agencia."""
    p = (plan or "").strip().lower()
    return p in (PLAN_PRUEBA, PLAN_EQUIPO, PLAN_CORTESIA) or p in PAID_CHECKOUT_PLANS

TRIAL_DAYS = 14


def _admin_emails() -> frozenset:
    """
    Allowlist de correos admin de plataforma.
    En producción no hay fallback hardcodeado: definí ADMIN_EMAILS en Render (coma-separado).
    Fuera de prod, fallback local solo si la variable no está definida.
    """
    env_raw = os.getenv("ADMIN_EMAILS")
    if env_raw is not None:
        raw = env_raw.strip()
    elif is_production_https():
        raw = ""
    else:
        raw = "admin@example.com"
    if is_production_https() and not raw:
        logger.warning(
            "ADMIN_EMAILS vacío en producción: admin de plataforma solo vía users.plan=admin en BD."
        )
    return frozenset(e.lower().strip() for e in raw.split(",") if e.strip())


def _plan_from_user(user: "User") -> str:
    """Plan guardado en BD, normalizado (evita 'Admin' o espacios → no matcheaba is_platform_admin)."""
    p = getattr(user, "plan", None) or PLAN_INICIAL
    if not isinstance(p, str):
        p = str(p)
    p = p.strip().lower()
    return p if p in VALID_PLANS else PLAN_INICIAL


def stored_plan(user: Optional["User"]) -> str:
    """Plan persistido en `users.plan` (para UI / auditoría)."""
    if not user:
        return PLAN_INICIAL
    return _plan_from_user(user)


def is_platform_admin(user: "User") -> bool:
    """Admin de plataforma (correo allowlist o plan admin en BD)."""
    if not user:
        return False
    email = (user.email or "").lower().strip()
    if email in _admin_emails():
        return True
    return _plan_from_user(user) == PLAN_ADMIN


def effective_plan(user: "User") -> str:
    """Plan efectivo para límites (el correo admin fuerza plan admin)."""
    if is_platform_admin(user):
        return PLAN_ADMIN
    return _plan_from_user(user)


def is_trial_plan_user(user: Optional["User"]) -> bool:
    """Plan Prueba persistido y efectivo (no admin de plataforma)."""
    if not user:
        return False
    return stored_plan(user) == PLAN_PRUEBA and effective_plan(user) == PLAN_PRUEBA


def trial_end_utc(user: Optional["User"]) -> Optional[datetime]:
    """Fin de prueba en UTC; solo aplica si el plan en BD es prueba."""
    if not user or _plan_from_user(user) != PLAN_PRUEBA:
        return None
    te = getattr(user, "trial_ends_at", None)
    if te is not None:
        if te.tzinfo is None:
            te = te.replace(tzinfo=timezone.utc)
        return te
    created = getattr(user, "created_at", None)
    if created is not None:
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return created + timedelta(days=TRIAL_DAYS)
    return None


def trial_days_remaining(user: Optional["User"]) -> Optional[int]:
    """Días de prueba que faltan (ceil). 0 = vence hoy o ya venció. None si no está en plan prueba."""
    if not is_trial_plan_user(user):
        return None
    end = trial_end_utc(user)
    if end is None:
        return 0
    sec = (end - datetime.now(timezone.utc)).total_seconds()
    if sec <= 0:
        return 0
    return int(math.ceil(sec / 86400.0))


def is_trial_period_expired(user: Optional["User"]) -> bool:
    if not user or _plan_from_user(user) != PLAN_PRUEBA:
        return False
    end = trial_end_utc(user)
    if end is None:
        return True
    return datetime.now(timezone.utc) >= end


def has_active_subscription_access(user: Optional["User"]) -> bool:
    """Puede usar setup/dashboard: admin, plan de pago, o prueba aún vigente."""
    if not user:
        return False
    if is_platform_admin(user):
        return True
    if _plan_from_user(user) != PLAN_PRUEBA:
        return True
    return not is_trial_period_expired(user)


def user_is_paid_or_admin(user: Optional["User"]) -> bool:
    """Admin de plataforma o plan de pago (excluye prueba/trial y equipo interno)."""
    if not user:
        return False
    if is_platform_admin(user):
        return True
    return is_paid_checkout_plan(stored_plan(user))


def user_requires_subscription_paywall(user: "User", real: "User") -> bool:
    """
    Bloqueo de app por prueba vencida. La sesión del admin real (sin impersonar) nunca queda bloqueada.
    """
    if is_platform_admin(real) and user.id == real.id:
        return False
    return is_trial_period_expired(user) and _plan_from_user(user) == PLAN_PRUEBA


def has_payment_method_linked(user: Optional["User"]) -> bool:
    if not user:
        return False
    return bool(
        (getattr(user, "payment_method_external_id", None) or "").strip()
        or (getattr(user, "payment_method_summary", None) or "").strip()
    )


def max_brands_for_plan(plan: str) -> int:
    return {
        PLAN_PRUEBA: 1,
        PLAN_INICIAL: 1,
        PLAN_PROFESIONAL: 2,
        PLAN_AGENCIA: 5,
        PLAN_ADMIN: 99,
        PLAN_EQUIPO: 10,
        PLAN_CORTESIA: 1,
    }.get(plan, 1)


def max_prompt_slots_for_plan(plan: str) -> int:
    """Cantidad máxima de filas de prompt por marca."""
    return {
        PLAN_PRUEBA: 2,
        PLAN_INICIAL: 10,
        PLAN_PROFESIONAL: 20,
        PLAN_AGENCIA: 20,
        PLAN_ADMIN: 50,
        PLAN_EQUIPO: 20,
        PLAN_CORTESIA: 10,
    }.get(plan, 1)


# Admin de plataforma (is_platform_admin): tope acotado para pruebas.
PLATFORM_ADMIN_MAX_PROMPT_SLOTS = 50


def max_prompt_slots_for_user(user: Optional["User"]) -> int:
    """Límite efectivo de filas de prompt por marca según plan y rol."""
    if not user:
        return 1
    if is_platform_admin(user):
        return PLATFORM_ADMIN_MAX_PROMPT_SLOTS
    return max_prompt_slots_for_plan(effective_plan(user))


def monthly_price_usd(plan: str) -> Optional[float]:
    """Precio mensual de referencia (UI; cobros reales vía pasarela cuando exista)."""
    return plan_list_price(plan, interval="month", currency="USD")


def default_runs_per_llm_for_plan(plan: str) -> int:
    """Corridas por prompt×modelo. Profesional y Agencia: 3; el resto: 2."""
    p = (plan or "").strip().lower()
    if p in (PLAN_PROFESIONAL, PLAN_AGENCIA):
        return 3
    return 2


def plan_list_price(
    plan: str,
    *,
    interval: str = "month",
    currency: str = "USD",
) -> Optional[float]:
    """
    Precio de lista mostrado en Pagos (debe coincidir con Polar).
    USD mensual: 49 / 89 / 299. Anual = 9 meses (3 de regalo): 441 / 801 / 2691.
    EUR: 44 / 78 / 261 mensual, 396 / 702 / 2349 anual.
    """
    p = (plan or "").strip().lower()
    iv = (interval or "month").strip().lower()
    if iv in ("year", "yearly", "annual", "anio", "año"):
        iv = "year"
    else:
        iv = "month"
    cur = (currency or "USD").strip().upper()
    if cur not in ("USD", "EUR"):
        cur = "USD"
    prices = {
        "USD": {
            "month": {PLAN_INICIAL: 49.0, PLAN_PROFESIONAL: 89.0, PLAN_AGENCIA: 299.0},
            "year": {PLAN_INICIAL: 441.0, PLAN_PROFESIONAL: 801.0, PLAN_AGENCIA: 2691.0},
        },
        "EUR": {
            "month": {PLAN_INICIAL: 44.0, PLAN_PROFESIONAL: 78.0, PLAN_AGENCIA: 261.0},
            "year": {PLAN_INICIAL: 396.0, PLAN_PROFESIONAL: 702.0, PLAN_AGENCIA: 2349.0},
        },
    }
    return prices.get(cur, {}).get(iv, {}).get(p)


def can_export_white_label_analysis_pdf(user: Optional["User"]) -> bool:
    """Informe PDF con la marca del cliente: planes Agencia y Admin."""
    if not user:
        return False
    return effective_plan(user) in (PLAN_AGENCIA, PLAN_ADMIN)


def plan_display_name(plan: str) -> str:
    return {
        PLAN_PRUEBA: "Prueba gratis",
        PLAN_INICIAL: "Inicial",
        PLAN_PROFESIONAL: "Profesional",
        PLAN_AGENCIA: "Agencia",
        PLAN_ADMIN: "Admin",
        PLAN_EQUIPO: "Equipo interno",
        PLAN_CORTESIA: "Inicial incluido",
    }.get(plan, plan)


CHATGPT_ADS_PLANS = frozenset({PLAN_INICIAL, PLAN_PROFESIONAL, PLAN_ADMIN, PLAN_EQUIPO, PLAN_CORTESIA})


def plan_shows_chatgpt_ads(plan: str) -> bool:
    """Anuncios de ChatGPT en el análisis: Inicial, Profesional, Admin y Equipo interno."""
    return (plan or "").strip().lower() in CHATGPT_ADS_PLANS


def user_shows_chatgpt_ads(user: Optional["User"]) -> bool:
    if user is None:
        return False
    return plan_shows_chatgpt_ads(effective_plan(user))


def plan_receives_weekly_auto_scan(plan: str) -> bool:
    """Compat UI: planes con auto-scan semanal (no equipo interno, ni cortesía, ni prueba vencida)."""
    p = (plan or "").strip().lower()
    return p in (PLAN_INICIAL, PLAN_PROFESIONAL, PLAN_AGENCIA, PLAN_ADMIN, PLAN_PRUEBA)


def user_eligible_for_weekly_auto_scan(user: Optional["User"]) -> bool:
    """
    Cron semanal: acceso activo (has_active_subscription_access) salvo Equipo interno y Cortesía.
    Incluye Inicial, Profesional, Agencia, Admin y Prueba con trial vigente.
    Excluye Equipo interno, Cortesía (PACS: lo lanzan a mano) y Prueba con trial vencido.
    """
    if not user:
        return False
    if _plan_from_user(user) in (PLAN_EQUIPO, PLAN_CORTESIA):
        return False
    return has_active_subscription_access(user)


AUTOPILOT_PLANS = frozenset({PLAN_PROFESIONAL, PLAN_AGENCIA, PLAN_ADMIN})


def plan_includes_autopilot(plan: str) -> bool:
    """Autopilot desde Profesional (Agencia y Admin también)."""
    return (plan or "").strip().lower() in AUTOPILOT_PLANS


def user_eligible_for_autopilot(user: Optional["User"]) -> bool:
    """Ciclo Autopilot: plan Profesional+ con acceso activo (admin de plataforma incluido)."""
    if not user:
        return False
    if not has_active_subscription_access(user):
        return False
    return plan_includes_autopilot(effective_plan(user))
