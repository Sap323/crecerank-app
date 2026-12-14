"""Clasificación heurística de dominios de fuentes."""
from app.dashboard.source_insights import heuristic_url_category


def test_editorial_listing_and_news_domains():
    assert heuristic_url_category("https://www.g2.com/products/foo", [], "") == "editorial"
    assert heuristic_url_category("https://techradar.com/reviews/best", [], "") == "editorial"
    assert heuristic_url_category("https://www.capterra.com/p/123", [], "") == "editorial"


def test_reference_still_wikipedia():
    assert heuristic_url_category("https://es.wikipedia.org/wiki/Foo", [], "") == "reference"


def test_unknown_stays_other():
    assert heuristic_url_category("https://random-unknown-site.xyz/page", [], "") == "other"


def test_youtube_domains_and_labels_are_ugc():
    assert heuristic_url_category("https://www.youtube.com/watch?v=abc", [], "") == "ugc"
    assert heuristic_url_category("https://youtu.be/abc123", [], "") == "ugc"
    assert heuristic_url_category("https://m.youtube.com/watch?v=abc", [], "") == "ugc"
