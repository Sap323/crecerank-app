"""Mapeo de product IDs Polar (mensual/anual) y precios de lista."""

from app.billing.polar_checkout import (
    billing_interval_from_polar_product_id,
    normalize_billing_interval,
    normalize_checkout_currency,
    plan_from_polar_product_id,
    product_id_for_plan,
)
from app.plans import (
    default_runs_per_llm_for_plan,
    max_brands_for_plan,
    max_prompt_slots_for_plan,
    plan_display_name,
    plan_list_price,
)


def test_normalize_billing_interval():
    assert normalize_billing_interval("year") == "year"
    assert normalize_billing_interval("annual") == "year"
    assert normalize_billing_interval("month") == "month"
    assert normalize_billing_interval(None) == "month"


def test_normalize_checkout_currency():
    assert normalize_checkout_currency("EUR") == "eur"
    assert normalize_checkout_currency("usd") == "usd"
    assert normalize_checkout_currency("xxx") == "usd"


def test_product_id_for_plan_yearly(monkeypatch):
    monkeypatch.setenv("POLAR_PRODUCT_ID_INICIAL", "month-ini")
    monkeypatch.setenv("POLAR_PRODUCT_ID_PROFESIONAL", "month-pro")
    monkeypatch.setenv("POLAR_PRODUCT_ID_AGENCIA", "month-age")
    monkeypatch.setenv("POLAR_PRODUCT_ID_INICIAL_YEARLY", "year-ini")
    monkeypatch.setenv("POLAR_PRODUCT_ID_PROFESIONAL_YEARLY", "year-pro")
    monkeypatch.setenv("POLAR_PRODUCT_ID_AGENCIA_YEARLY", "year-age")
    assert product_id_for_plan("inicial", "month") == "month-ini"
    assert product_id_for_plan("inicial", "year") == "year-ini"
    assert product_id_for_plan("profesional", "year") == "year-pro"
    assert product_id_for_plan("agencia", "month") == "month-age"
    assert product_id_for_plan("agencia", "year") == "year-age"
    assert plan_from_polar_product_id("year-ini") == "inicial"
    assert plan_from_polar_product_id("year-pro") == "profesional"
    assert plan_from_polar_product_id("year-age") == "agencia"
    assert billing_interval_from_polar_product_id("year-ini") == "year"
    assert billing_interval_from_polar_product_id("year-age") == "year"
    assert billing_interval_from_polar_product_id("month-ini") == "month"


def test_plan_list_price_annual():
    assert plan_list_price("inicial", interval="month") == 49.0
    assert plan_list_price("inicial", interval="year") == 441.0
    assert plan_list_price("inicial", interval="month", currency="EUR") == 44.0
    assert plan_list_price("inicial", interval="year", currency="EUR") == 396.0
    assert plan_list_price("profesional", interval="month") == 89.0
    assert plan_list_price("profesional", interval="year") == 801.0
    assert plan_list_price("profesional", interval="month", currency="EUR") == 78.0
    assert plan_list_price("profesional", interval="year", currency="EUR") == 702.0
    assert plan_list_price("agencia", interval="month") == 299.0
    assert plan_list_price("agencia", interval="year") == 2691.0
    assert plan_list_price("agencia", interval="month", currency="EUR") == 261.0
    assert plan_list_price("agencia", interval="year", currency="EUR") == 2349.0


def test_paid_plan_limits_and_names():
    assert max_brands_for_plan("inicial") == 1
    assert max_brands_for_plan("profesional") == 2
    assert max_brands_for_plan("agencia") == 5
    assert max_prompt_slots_for_plan("inicial") == 10
    assert max_prompt_slots_for_plan("profesional") == 20
    assert max_prompt_slots_for_plan("agencia") == 20
    assert plan_display_name("agencia") == "Agencia"
    assert default_runs_per_llm_for_plan("inicial") == 2
    assert default_runs_per_llm_for_plan("profesional") == 3
    assert default_runs_per_llm_for_plan("agencia") == 3
    assert default_runs_per_llm_for_plan("prueba") == 2
