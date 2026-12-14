"""Polar admin discounts + HTTPException JSON/CORS."""
from fastapi import FastAPI, HTTPException
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException


def test_catch_all_http_exception_not_plain_500():
    mini = FastAPI()
    mini.add_middleware(
        CORSMiddleware,
        allow_origins=["https://app.crecerank.com"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @mini.exception_handler(Exception)
    async def catch_all(request, exc):
        if isinstance(exc, StarletteHTTPException):
            return await http_exception_handler(request, exc)
        raise exc

    @mini.get("/probe")
    def probe():
        raise HTTPException(status_code=502, detail="probe")

    r = TestClient(mini, raise_server_exceptions=False).get(
        "/probe",
        headers={"Origin": "https://app.crecerank.com"},
    )
    assert r.status_code == 502
    assert r.json() == {"detail": "probe"}
    assert r.headers.get("access-control-allow-origin") == "https://app.crecerank.com"


def test_polar_discounts_list_import_without_create_models_at_module_level():
    """list_discounts debe importarse sin cargar modelos *DurationCreate (import perezoso)."""
    from app.billing.polar_discounts import list_discounts, polar_json_response

    assert callable(list_discounts)
    assert callable(polar_json_response)


def test_load_discount_create_classes_available():
    from app.billing.polar_discounts import _load_discount_create_classes

    classes = _load_discount_create_classes()
    assert len(classes) == 6


def test_is_discount_active_respects_dates_and_redemptions():
    from datetime import datetime, timedelta, timezone

    from app.billing.polar_discounts import is_discount_active

    now = datetime(2026, 6, 14, 12, 0, tzinfo=timezone.utc)
    assert is_discount_active({"starts_at": None, "ends_at": None, "max_redemptions": None}, now=now)
    assert is_discount_active(
        {
            "starts_at": (now - timedelta(days=1)).isoformat(),
            "ends_at": (now + timedelta(days=1)).isoformat(),
            "redemptions_count": 2,
            "max_redemptions": 10,
        },
        now=now,
    )
    assert not is_discount_active(
        {"starts_at": (now + timedelta(hours=1)).isoformat(), "ends_at": None},
        now=now,
    )
    assert not is_discount_active(
        {"starts_at": None, "ends_at": (now - timedelta(minutes=1)).isoformat()},
        now=now,
    )
    assert not is_discount_active(
        {"starts_at": None, "ends_at": None, "redemptions_count": 5, "max_redemptions": 5},
        now=now,
    )
