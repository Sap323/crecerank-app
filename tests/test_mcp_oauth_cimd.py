"""PKCE and loopback redirect matching (Claude Code / Cursor)."""
from __future__ import annotations

from app.mcp.pkce import s256_challenge, verify_s256, is_valid_code_verifier
from app.mcp.redirects import is_loopback_redirect, redirect_uri_allowed


def test_pkce_s256_roundtrip():
    verifier = "a" * 43
    challenge = s256_challenge(verifier)
    assert verify_s256(verifier, challenge)
    assert not verify_s256(verifier + "x", challenge)
    assert is_valid_code_verifier(verifier)
    assert not is_valid_code_verifier("short")


def test_loopback_port_agnostic():
    registered = ["http://127.0.0.1/callback"]
    assert redirect_uri_allowed("http://127.0.0.1:54321/callback", registered)
    assert redirect_uri_allowed("http://localhost:9999/callback", registered)
    assert not redirect_uri_allowed("http://127.0.0.1:54321/other", registered)
    assert not redirect_uri_allowed("https://evil.example/callback", registered)


def test_https_redirect_exact_only():
    registered = ["https://claude.ai/api/mcp/auth_callback"]
    assert redirect_uri_allowed("https://claude.ai/api/mcp/auth_callback", registered)
    assert not redirect_uri_allowed("https://claude.ai/api/mcp/auth_callback/extra", registered)


def test_loopback_flag():
    assert is_loopback_redirect("http://127.0.0.1:9/cb")
    assert is_loopback_redirect("http://localhost/callback")
    assert not is_loopback_redirect("https://claude.ai/api/mcp/auth_callback")
