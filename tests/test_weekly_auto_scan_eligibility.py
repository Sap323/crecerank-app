"""Elegibilidad cron semanal alineada con acceso activo a la app."""

from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

from app.plans import (
    PLAN_CORTESIA,
    PLAN_EQUIPO,
    PLAN_INICIAL,
    PLAN_PRUEBA,
    has_active_subscription_access,
    is_trial_period_expired,
    max_brands_for_plan,
    max_prompt_slots_for_plan,
    user_eligible_for_weekly_auto_scan,
)


def test_paid_user_eligible_for_weekly_scan():
    u = SimpleNamespace(plan=PLAN_INICIAL, email="a@b.com", trial_ends_at=None, created_at=None)
    assert has_active_subscription_access(u)
    assert user_eligible_for_weekly_auto_scan(u)


def test_cortesia_has_inicial_limits_and_no_weekly_scan():
    u = SimpleNamespace(plan=PLAN_CORTESIA, email="pacs@b.com", trial_ends_at=None, created_at=None)
    assert has_active_subscription_access(u)
    assert not user_eligible_for_weekly_auto_scan(u)
    assert max_brands_for_plan(PLAN_CORTESIA) == max_brands_for_plan(PLAN_INICIAL) == 1
    assert max_prompt_slots_for_plan(PLAN_CORTESIA) == max_prompt_slots_for_plan(PLAN_INICIAL) == 10


def test_equipo_interno_not_eligible():
    u = SimpleNamespace(plan=PLAN_EQUIPO, email="team@b.com", trial_ends_at=None, created_at=None)
    assert has_active_subscription_access(u)
    assert not user_eligible_for_weekly_auto_scan(u)


def test_expired_trial_not_eligible():
    past = datetime.now(timezone.utc) - timedelta(days=1)
    u = SimpleNamespace(
        plan=PLAN_PRUEBA,
        email="trial@b.com",
        trial_ends_at=past,
        created_at=past - timedelta(days=20),
    )
    assert is_trial_period_expired(u)
    assert not has_active_subscription_access(u)
    assert not user_eligible_for_weekly_auto_scan(u)
