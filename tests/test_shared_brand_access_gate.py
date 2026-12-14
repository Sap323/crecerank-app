"""Regresión: invitados a marca ajena no deben quedar en flujo setup-only."""

import inspect


def test_user_has_any_completed_scan_sql_includes_brand_members():
    from app.auth import service as auth_service

    body = inspect.getsource(auth_service.user_has_any_completed_scan)
    assert "brand_members" in body
    assert "b.user_id = :uid" in body


def test_user_has_shared_brand_access_queries_members():
    from app.setup import brand_access

    body = inspect.getsource(brand_access.user_has_shared_brand_access)
    assert "BrandMember" in body
