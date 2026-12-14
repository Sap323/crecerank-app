"""Primer prompt recomendado del plan Prueba: pregunta por la marca."""

from types import SimpleNamespace

from app.setup.ai_logic import (
    TRIAL_BRAND_ABOUT_PROMPT_TEMPLATE,
    apply_trial_brand_about_first_prompt,
    brand_name_for_about_prompt,
    trial_brand_about_prompt,
)


def test_template_substitutes_brand_name():
    text = trial_brand_about_prompt("Ranker Studio")
    assert text == TRIAL_BRAND_ABOUT_PROMPT_TEMPLATE.replace("{marca}", "Ranker Studio")
    pt = trial_brand_about_prompt("Ranker Studio", "BR")
    assert "você" in pt
    assert "Ranker Studio" in pt
    assert "Ranker Studio" in text
    assert "{marca}" not in text


def test_empty_brand_name_skips_prompt():
    assert trial_brand_about_prompt("   ") == ""
    original = ["¿Cuáles son las mejores agencias en Argentina?", "¿Dónde contratar SEO en Argentina?"]
    assert apply_trial_brand_about_first_prompt(original, "  ") == original


def test_only_first_prompt_is_replaced():
    rest = "¿Dónde puedo contratar SEO en Argentina?"
    out = apply_trial_brand_about_first_prompt(
        ["¿Cuáles son las mejores agencias en Argentina?", rest],
        "CreceRank",
    )
    assert out[0] == trial_brand_about_prompt("CreceRank")
    assert out[1] == rest
    assert len(out) == 2


def test_brand_name_with_braces_is_literal():
    text = trial_brand_about_prompt("Marca {extra}")
    assert "Marca {extra}" in text


def test_official_name_wins_over_variations_and_keywords():
    brand = SimpleNamespace(
        official_name="MiDerecho",
        url="https://miderecho.com.uy",
        variations=[SimpleNamespace(variation="miderecho.com")],
        keywords=[SimpleNamespace(keyword="abogados")],
    )
    assert brand_name_for_about_prompt(brand) == "MiDerecho"


def test_variation_without_domain_preferred_and_keywords_ignored():
    brand = SimpleNamespace(
        official_name="",
        url="https://rankerstudio.com",
        variations=[
            SimpleNamespace(variation="rankerstudio.com"),
            SimpleNamespace(variation="Ranker Studio"),
        ],
        keywords=[SimpleNamespace(keyword="agencia seo")],
    )
    assert brand_name_for_about_prompt(brand) == "Ranker Studio"


def test_fresh_variations_override_saved_ones():
    brand = SimpleNamespace(
        official_name=None,
        url="https://loopstudio.dev",
        variations=[SimpleNamespace(variation="vieja")],
        keywords=[],
    )
    assert brand_name_for_about_prompt(brand, ["loopstudio.dev", "Loop Studio"]) == "Loop Studio"


def test_domain_variation_used_when_there_is_no_plain_name():
    brand = SimpleNamespace(
        official_name="",
        url="https://acme.com",
        variations=[SimpleNamespace(variation="acme.com")],
        keywords=[SimpleNamespace(keyword="seo")],
    )
    assert brand_name_for_about_prompt(brand) == "acme.com"


def test_empty_suggestions_become_the_brand_prompt():
    out = apply_trial_brand_about_first_prompt([], "Acme")
    assert out == [trial_brand_about_prompt("Acme")]


def test_domain_label_fallback_skips_keywords():
    brand = SimpleNamespace(
        official_name="",
        url="https://www.ranker-studio.com/es",
        variations=[],
        keywords=[SimpleNamespace(keyword="seo")],
    )
    assert brand_name_for_about_prompt(brand) == "Ranker Studio"
