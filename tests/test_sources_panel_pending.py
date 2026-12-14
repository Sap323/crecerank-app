from app.dashboard.sources_panel import (
    _panel_response,
    _sac_brand_mentions_pending,
    _stale_http_sources_rebuilding,
)


def test_sac_brand_mentions_pending_from_flag():
    assert _sac_brand_mentions_pending({"brand_mentions_pending": True}) is True
    assert _sac_brand_mentions_pending({"brand_mentions_pending": False}) is False


def test_sac_brand_mentions_pending_from_enrichment_incomplete():
    assert _sac_brand_mentions_pending({"enrichment_complete": False}) is True
    assert _sac_brand_mentions_pending({"enrichment_complete": True}) is False
    assert _sac_brand_mentions_pending({}) is False
    assert _sac_brand_mentions_pending(None) is False


def test_panel_response_includes_brand_mentions_pending():
    payload = _panel_response(
        "scan-1",
        [{"url": "https://example.com"}],
        [],
        sources_rebuilding=False,
        brand_mentions_pending=True,
    )
    assert payload["brand_mentions_pending"] is True
    assert payload["sources_rebuilding"] is False
    assert payload["scan_id"] == "scan-1"


def test_stale_http_cache_with_rows_does_not_advertise_rebuilding():
    assert _stale_http_sources_rebuilding(True) is False
    assert _stale_http_sources_rebuilding(False) is True
