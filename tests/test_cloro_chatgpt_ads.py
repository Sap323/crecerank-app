"""ChatGPT ads extract (Cloro include.ads) + previous comparable scan helper."""
from types import SimpleNamespace

from app.dashboard.cloro_api import (
    CHATGPT_AD_FOLLOWUP_EN,
    CHATGPT_AD_FOLLOWUP_ES,
    CHATGPT_AD_FOLLOWUP_PT,
    chatgpt_ad_followup_prompt,
    chatgpt_scan_payload,
    cloro_monitor_extracts,
    collapse_chatgpt_monitor_result,
)
from app.dashboard.cloro_async import build_async_payload, build_scan_async_payload
from app.plans import (
    PLAN_ADMIN,
    PLAN_AGENCIA,
    PLAN_CORTESIA,
    PLAN_EQUIPO,
    PLAN_INICIAL,
    PLAN_PROFESIONAL,
    PLAN_PRUEBA,
    plan_shows_chatgpt_ads,
    user_shows_chatgpt_ads,
)
from app.setup.ai_logic import COUNTRY_NAMES


def test_chatgpt_ads_extracted_from_result():
    res = {
        "text": "Here are shoes…",
        "ads": [
            {
                "brand": {
                    "name": "Acme Shoes",
                    "url": "https://www.acmeshoes.com?utm_source=chatgpt.com",
                    "favicon": "https://images.openai.com/favicon.ico",
                },
                "cards": [
                    {
                        "title": "Premium Running Shoes",
                        "body": "Lightweight",
                        "url": "https://www.acmeshoes.com/running?utm_source=chatgpt.com",
                        "image": "https://images.openai.com/product.jpg",
                    }
                ],
                "visibility": "allowed",
                "adsResponseIndex": 0,
                "rendered": True,
            },
            {
                "brand": {"name": "Other", "url": "https://other.example"},
                "cards": [{"title": "X", "body": "Y", "url": "https://other.example/x"}],
                "visibility": "allowed",
                "adsResponseIndex": 1,
                "rendered": False,
            },
        ],
    }
    out = cloro_monitor_extracts("chatgpt", res)
    assert out is not None
    assert len(out["ads"]) == 2
    assert out["ads"][0]["rendered"] is True
    assert out["ads"][0]["brand"]["name"] == "Acme Shoes"


def test_multiturn_ads_come_from_the_followup():
    first = {
        "text": "Aquí van opciones de celulares.",
        "sources": [{"url": "https://example.com/celulares"}],
        "ads": [
            {
                "brand": {"name": "No deberia contarse", "url": "https://fake.example"},
                "cards": [{"title": "X", "url": "https://fake.example/x"}],
                "rendered": True,
            }
        ],
    }
    second = {
        "text": "Esta está en oferta.",
        "ads": [
            {
                "brand": {"name": "Telcel", "url": "https://www.telcel.com"},
                "cards": [{"title": "Plan", "url": "https://www.telcel.com/plan"}],
                "rendered": True,
                "adsResponseIndex": 0,
            }
        ],
    }
    collapsed = collapse_chatgpt_monitor_result([first, second])
    out = cloro_monitor_extracts("chatgpt", collapsed)
    assert collapsed["text"] == "Aquí van opciones de celulares."
    assert collapsed["sources"] == [{"url": "https://example.com/celulares"}]
    assert out["ads"][0]["brand"]["name"] == "Telcel"
    assert "No deberia contarse" not in str(out["ads"])


def test_async_task_reads_ads_from_followup_turn():
    from app.dashboard.cloro_async import normalize_async_task_response

    body = {
        "task": {"status": "COMPLETED"},
        "response": [
            {"text": "Opciones.", "ads": []},
            {
                "text": "Esta está en oferta.",
                "ads": [
                    {
                        "brand": {"name": "Telcel", "url": "https://www.telcel.com"},
                        "cards": [{"title": "Plan", "url": "https://www.telcel.com/plan"}],
                        "rendered": True,
                    }
                ],
            },
        ],
        "credits": {"creditsCharged": 10},
    }
    out = normalize_async_task_response("chatgpt", "seguros", body, cloro_task_id="task-1")
    assert out["success"] is True
    assert out["text"] == "Opciones."
    assert out["credits_charged"] == 10
    assert out["cloro_extracts"]["ads"][0]["brand"]["name"] == "Telcel"


def test_single_turn_result_stays_unchanged():
    single = {"text": "hola", "ads": []}
    assert collapse_chatgpt_monitor_result(single) is single


def test_scan_payload_requests_ads_for_every_available_country():
    assert COUNTRY_NAMES
    for code in COUNTRY_NAMES:
        payload = chatgpt_scan_payload("mejores hoteles", code.lower())
        assert build_async_payload(
            "chatgpt", "mejores hoteles", code.lower(), include_ad_followup=True
        ) == payload
        assert payload["country"] == code
        assert payload["legacy"] is True
        assert payload["include"]["ads"] is True
        assert "legacy" not in payload["include"]
        assert payload["prompt"] == ["mejores hoteles", chatgpt_ad_followup_prompt(code)]
        plain = build_async_payload("chatgpt", "mejores hoteles", code.lower())
        assert plain["prompt"] == "mejores hoteles"
        assert "legacy" not in plain
        assert plain["include"]["ads"] is True
    assert chatgpt_ad_followup_prompt("US") == CHATGPT_AD_FOLLOWUP_EN
    assert chatgpt_ad_followup_prompt("CA") == CHATGPT_AD_FOLLOWUP_EN
    assert chatgpt_ad_followup_prompt("IE") == CHATGPT_AD_FOLLOWUP_EN
    assert chatgpt_ad_followup_prompt("BR") == CHATGPT_AD_FOLLOWUP_PT
    assert chatgpt_ad_followup_prompt("ES") == CHATGPT_AD_FOLLOWUP_ES
    assert chatgpt_ad_followup_prompt("VE") == CHATGPT_AD_FOLLOWUP_ES


def test_chatgpt_ad_conversation_only_for_selected_plans_and_chatgpt():
    for plan in (PLAN_INICIAL, PLAN_PROFESIONAL, PLAN_ADMIN, PLAN_EQUIPO, PLAN_CORTESIA):
        assert plan_shows_chatgpt_ads(plan) is True
    for plan in (PLAN_PRUEBA, PLAN_AGENCIA, "", "demo"):
        assert plan_shows_chatgpt_ads(plan) is False
    assert user_shows_chatgpt_ads(None) is False
    assert user_shows_chatgpt_ads(SimpleNamespace(plan=PLAN_INICIAL, email="marca@ejemplo.com")) is True
    assert user_shows_chatgpt_ads(SimpleNamespace(plan=PLAN_EQUIPO, email="interno@ejemplo.com")) is True
    assert user_shows_chatgpt_ads(SimpleNamespace(plan=PLAN_PRUEBA, email="trial@ejemplo.com")) is False
    assert user_shows_chatgpt_ads(SimpleNamespace(plan=PLAN_AGENCIA, email="agencia@ejemplo.com")) is False

    enabled = build_scan_async_payload(True)
    chatgpt = enabled("chatgpt", "hoteles", "uy")
    assert chatgpt["legacy"] is True
    assert chatgpt["prompt"][0] == "hoteles"
    gemini = enabled("gemini", "hoteles", "uy")
    assert gemini == {"prompt": "hoteles", "country": "UY"}

    disabled = build_scan_async_payload(False)
    plain = disabled("chatgpt", "hoteles", "es")
    assert plain["prompt"] == "hoteles"
    assert "legacy" not in plain
    assert plain["include"]["ads"] is True


def test_chatgpt_ads_absent_when_empty():
    empty = cloro_monitor_extracts("chatgpt", {"text": "hi", "ads": []})
    assert empty is None or "ads" not in empty
    out = cloro_monitor_extracts("chatgpt", {"text": "hi", "map": [{"name": "Place"}]})
    assert out is not None
    assert "ads" not in out
    assert out["map"]
