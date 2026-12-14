"""Tests for brand display name resolution."""

from types import SimpleNamespace

from app.setup.brand_display import brand_display_name, _ai_name_from_summary


def test_official_name_wins():
    brand = SimpleNamespace(
        id="b1",
        official_name="MiDerecho Uruguay",
        url="https://miderecho.com.uy",
        variations=[],
        keywords=[],
    )
    assert brand_display_name(None, brand, scan=None) == "MiDerecho Uruguay"  # type: ignore[arg-type]


def test_ai_name_from_scan_summary():
    brand = SimpleNamespace(
        id="b1",
        official_name="",
        url="https://miderecho.com.uy",
        variations=[],
        keywords=[],
    )
    scan = SimpleNamespace(summary={"brand_display_name_ai": "MiDerecho Uruguay"})
    assert brand_display_name(None, brand, scan=scan) == "MiDerecho Uruguay"  # type: ignore[arg-type]


def test_ai_name_from_summary_helper():
    assert _ai_name_from_summary({"brand_display_name_ai": "  Ranker Studio  "}) == "Ranker Studio"
    assert _ai_name_from_summary({}) is None
