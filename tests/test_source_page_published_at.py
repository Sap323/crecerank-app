"""Extracción conservadora de fechas publicadas desde metadatos de páginas."""

from app.dashboard.source_page_fetch import extract_published_at_from_html, normalize_published_at


def test_extracts_article_published_time_meta():
    html = """
    <html><head>
      <meta content="2026-07-14T10:30:00Z" property="article:published_time">
    </head></html>
    """
    assert extract_published_at_from_html(html) == "2026-07-14T10:30:00+00:00"


def test_extracts_date_published_from_nested_json_ld():
    html = """
    <script type="application/ld+json">
      {"@graph": [{"@type": "NewsArticle", "datePublished": "2025-11-03"}]}
    </script>
    """
    assert extract_published_at_from_html(html) == "2025-11-03"


def test_does_not_use_modified_or_unrelated_dates():
    html = """
    <meta property="article:modified_time" content="2026-08-01T12:00:00Z">
    <script type="application/ld+json">
      {"@type": "Article", "dateModified": "2026-08-01"}
    </script>
    """
    assert extract_published_at_from_html(html) is None


def test_normalize_rejects_invalid_date():
    assert normalize_published_at("not-a-date") is None
