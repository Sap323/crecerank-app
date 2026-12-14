"""Tests for brand URL validation."""

from unittest.mock import MagicMock, patch

from app.setup.brand_url_validate import (
    _http_responded,
    _site_reachable,
    blocked_brand_host_reason,
    validate_brand_url,
)


def test_blocked_instagram():
    assert blocked_brand_host_reason("instagram.com")
    assert blocked_brand_host_reason("www.instagram.com")
    ok, msg = validate_brand_url("https://www.instagram.com/mimarca")
    assert not ok
    assert "Instagram" in msg


def test_blocked_instagram_malformed_double_protocol():
    ok, msg = validate_brand_url(
        "https://https://www.instagram.com/bcopopular?igsh=c3NyMzVoMTJ2dm5r"
    )
    assert not ok
    assert "Instagram" in msg


def test_blocked_youtube():
    ok, _ = validate_brand_url("https://youtube.com/@canal")
    assert not ok
    ok, msg = validate_brand_url("https://youtu.be/abc123")
    assert not ok
    assert "YouTube" in msg


def test_blocked_netlify():
    ok, msg = validate_brand_url("https://mi-marca.netlify.app")
    assert not ok
    assert "Netlify" in msg


@patch("app.setup.brand_url_validate._site_reachable", return_value=True)
def test_valid_url_when_reachable(mock_reach):
    ok, msg = validate_brand_url("https://example.com")
    assert ok
    assert msg == ""
    mock_reach.assert_called_once()


@patch("app.setup.brand_url_validate._site_reachable", return_value=False)
def test_unreachable_site(_mock_reach):
    ok, msg = validate_brand_url("https://example.com")
    assert not ok
    assert "acceder" in msg.lower()


def test_http_responded_accepts_waf_forbidden():
    response = MagicMock(status_code=403)
    client = MagicMock()
    client.request.return_value = response
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    with patch("app.setup.brand_url_validate.httpx.Client", return_value=client):
        assert _http_responded("https://example.com", timeout=1.0) is True


def test_http_responded_accepts_captcha_challenge_status():
    response = MagicMock(status_code=202)
    client = MagicMock()
    client.request.return_value = response
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    with patch("app.setup.brand_url_validate.httpx.Client", return_value=client):
        assert _http_responded("https://example.com", timeout=1.0) is True


@patch("app.setup.brand_url_validate._http_responded", return_value=False)
@patch("app.setup.brand_url_validate._host_tcp_reachable", return_value=True)
def test_site_reachable_tcp_fallback(_mock_tcp, _mock_http):
    assert _site_reachable("https://example.com") is True


@patch("app.setup.brand_url_validate._http_responded", return_value=False)
@patch("app.setup.brand_url_validate._host_tcp_reachable", return_value=False)
def test_site_reachable_fails_without_http_or_tcp(_mock_tcp, _mock_http):
    assert _site_reachable("https://no-such-host.invalid") is False
