"""Las páginas más vistas enlazan al host que midió GA4, no al dominio de la marca."""
from app.dashboard.ga4_service import accumulate_ai_top_pages, page_url_from_ga4_host


def test_same_path_on_two_hosts_stays_two_pages():
    pages = accumulate_ai_top_pages(
        [
            ("app.crecerank.com", "/dashboard", "Crecerank | Aumenta la visibilidad IA de tu marca", "chatgpt.com", 10),
            ("app.crecerank.com", "/prompts", "Crecerank | Aumenta la visibilidad IA de tu marca", "perplexity.ai", 8),
            ("crecerank.com", "/", "Crecerank - Aumenta la visibilidad IA de tu marca", "chatgpt.com", 4),
            ("app.crecerank.com", "/dashboard", "Crecerank | Aumenta la visibilidad IA de tu marca", "perplexity.ai", 3),
        ]
    )
    assert [page["url"] for page in pages] == [
        "https://app.crecerank.com/dashboard",
        "https://app.crecerank.com/prompts",
        "https://crecerank.com/",
    ]
    assert pages[0]["views"] == 13
    assert pages[0]["by_source"][0]["views"] == 10


def test_absolute_path_is_not_prefixed_again():
    assert page_url_from_ga4_host("crecerank.com", "https://app.crecerank.com/prompts") == (
        "https://app.crecerank.com/prompts"
    )
    assert page_url_from_ga4_host("(not set)", "/dashboard") is None
