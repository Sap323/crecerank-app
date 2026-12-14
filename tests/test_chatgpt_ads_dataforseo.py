import pytest

from app.dashboard.chatgpt_ad_library import iter_normalized_ads
from app.dashboard.chatgpt_ads_dataforseo import (
    ads_from_dfs_items,
    language_code_for_prompt,
    resolve_chatgpt_scraper_location,
)


def test_spain_and_mexico_use_real_scraper_locations():
    assert resolve_chatgpt_scraper_location("ES") == (2724, "es")
    assert resolve_chatgpt_scraper_location("MX") == (2484, "es")
    assert language_code_for_prompt("ES", "es-ES") == "es"


def test_new_spanish_speaking_markets_use_scraper_locations():
    assert resolve_chatgpt_scraper_location("BO") == (2068, "es")
    assert resolve_chatgpt_scraper_location("CO") == (2170, "es")
    assert resolve_chatgpt_scraper_location("CR") == (2188, "es")
    assert resolve_chatgpt_scraper_location("DO") == (2214, "es")
    assert resolve_chatgpt_scraper_location("EC") == (2218, "es")
    assert resolve_chatgpt_scraper_location("GT") == (2320, "es")
    assert resolve_chatgpt_scraper_location("PA") == (2591, "es")
    assert resolve_chatgpt_scraper_location("PY") == (2600, "es")
    assert resolve_chatgpt_scraper_location("SV") == (2222, "es")
    with pytest.raises(ValueError, match="PR"):
        resolve_chatgpt_scraper_location("PR")


def test_dfs_chat_gpt_ad_maps_is_rendered_into_cloro_shape():
    ads = ads_from_dfs_items(
        [
            {"type": "chat_gpt_text", "markdown": "hola"},
            {
                "type": "chat_gpt_ad",
                "rank_absolute": 2,
                "is_rendered": True,
                "title": "Iconic American Classics",
                "snippet": "Timeless looks for summer events.",
                "url": "https://www.ralphlauren.com/search?q=flag",
                "domain": "www.ralphlauren.com",
                "image_url": "https://bzrcdn.openai.com/d4429929ff2eb9cb.jpg",
                "advertiser": {
                    "name": "Ralph Lauren",
                    "url": "https://www.ralphlauren.com/",
                    "favicon_url": "https://bzrcdn.openai.com/c50749d8985a3cad.png",
                },
            },
            {
                "type": "chat_gpt_ad",
                "rank_absolute": 3,
                "is_rendered": False,
                "title": "Served but hidden",
                "snippet": "Not shown",
                "url": "https://ads.example/x",
                "advertiser": {"name": "Ads Co", "url": "https://ads.example"},
            },
        ]
    )
    assert len(ads) == 2
    assert ads[0]["rendered"] is True
    assert ads[0]["adsResponseIndex"] == 2
    assert ads[0]["source"] == "dataforseo"
    assert ads[1]["rendered"] is False

    shown = next(iter(iter_normalized_ads([ads[0]])))
    assert shown.advertiser_name == "Ralph Lauren"
    assert shown.advertiser_domain == "ralphlauren.com"
    assert shown.rendered is True
    assert shown.title == "Iconic American Classics"
    assert shown.body.startswith("Timeless")


def test_dfs_items_without_title_or_url_are_skipped():
    assert ads_from_dfs_items(
        [
            {"type": "chat_gpt_ad", "title": "", "url": "https://x.example"},
            {"type": "chat_gpt_ad", "title": "Hi", "url": ""},
        ]
    ) == []
