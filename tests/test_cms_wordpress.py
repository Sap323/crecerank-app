"""Conector WordPress / site_connections (cosas sencillas)."""
from unittest.mock import MagicMock, patch

import pytest

from app.dashboard.cms.crypto import decrypt_site_secret, encrypt_site_secret
from app.dashboard.cms.publish import strip_cs_chrome
from app.dashboard.cms.wordpress import WordPressError, create_draft_post, normalize_site_url, probe_connection


def test_normalize_site_url_strips_wp_admin():
    assert normalize_site_url("https://crm-demo.com/wp-admin/") == "https://crm-demo.com"
    assert normalize_site_url("crm-demo.com") == "https://crm-demo.com"
    assert normalize_site_url("https://blog.example.com/news/") == "https://blog.example.com/news"


def test_encrypt_site_secret_roundtrip(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-cms-unit-tests-32")
    enc = encrypt_site_secret("abcd efgh ijkl mnop")
    assert enc
    assert decrypt_site_secret(enc) == "abcd efgh ijkl mnop"
    assert decrypt_site_secret("not-valid") == ""


def test_strip_cs_chrome_removes_disclaimer():
    html = (
        '<article class="cs-article"><h1>Hola</h1>'
        '<aside class="cs-disclaimer"><p>aviso</p></aside>'
        '<p>Cuerpo</p></article>'
    )
    out = strip_cs_chrome(html)
    assert "cs-disclaimer" not in out
    assert "Cuerpo" in out


def test_probe_connection_ok(monkeypatch):
    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "id": 3,
                "name": "Editor CRMDemo",
                "roles": ["editor"],
                "capabilities": {"edit_posts": True},
            }

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None):
            assert "users/me" in url
            return FakeResp()

    monkeypatch.setattr("app.dashboard.cms.wordpress.httpx.Client", FakeClient)
    out = probe_connection(
        site_url="https://crm-demo.com",
        username="editor",
        app_password="xxxx xxxx xxxx xxxx xxxx xxxx",
    )
    assert out["ok"] is True
    assert out["display_name"] == "Editor CRMDemo"
    assert out["can_edit_posts"] is True


def test_probe_connection_unauthorized(monkeypatch):
    class FakeResp:
        status_code = 401
        headers = {"content-type": "application/json"}
        text = '{"code":"incorrect_password"}'

        def json(self):
            return {"code": "incorrect_password", "message": "App password invalid"}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None):
            return FakeResp()

    monkeypatch.setattr("app.dashboard.cms.wordpress.httpx.Client", FakeClient)
    with pytest.raises(WordPressError, match="Application Password"):
        probe_connection(site_url="https://x.com", username="a", app_password="bbbbbbbb")


def test_probe_falls_back_when_users_me_blocked(monkeypatch):
    class Html403:
        status_code = 403
        headers = {"content-type": "text/html"}
        text = "<html><title>403 Forbidden</title></html>"

        def json(self):
            raise ValueError("not json")

    class PostsOk:
        status_code = 200
        headers = {"content-type": "application/json"}
        text = "[]"

        def json(self):
            return []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None):
            if "users/me" in url:
                return Html403()
            assert "posts" in url
            return PostsOk()

    monkeypatch.setattr("app.dashboard.cms.wordpress.httpx.Client", FakeClient)
    out = probe_connection(
        site_url="https://www.mediterraneanroutes.com",
        username="Sebastian Alvarez",
        app_password="aaaa bbbb cccc dddd eeee ffff",
    )
    assert out["ok"] is True
    assert out["probed_via"] == "posts"
    assert out["site_url"] == "https://mediterraneanroutes.com"


def test_create_draft_post(monkeypatch):
    class FakeResp:
        status_code = 201

        def json(self):
            return {
                "id": 99,
                "status": "draft",
                "link": "https://crm-demo.com/?p=99",
            }

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None):
            assert json["status"] == "draft"
            assert "Hola" in json["title"]
            return FakeResp()

    monkeypatch.setattr("app.dashboard.cms.wordpress.httpx.Client", FakeClient)
    out = create_draft_post(
        site_url="https://crm-demo.com",
        username="editor",
        app_password="passwordxx",
        title="Hola mundo",
        content_html="<p>Cuerpo</p>",
    )
    assert out["post_id"] == 99
    assert out["status"] == "draft"
    assert "post.php?post=99" in out["edit_url"]


def test_apply_and_measure_records_cms(monkeypatch):
    from app.dashboard.autopilot import measure

    project = MagicMock()
    project.id = "p1"
    project.code = "PRJ-1"
    project.type = "new_page"
    project.brand_id = "b1"
    project.evidence = {}
    project.measurement = None

    monkeypatch.setattr(
        measure.pipe,
        "mark_applied",
        lambda db, p: setattr(p, "status", "applied"),
    )
    monkeypatch.setattr(
        measure,
        "start_measurement",
        lambda db, p: {"baseline_visibility_pct": 10.0},
    )

    def fake_draft(db, brand, proj):
        return {"published": True, "as": "draft", "post_id": 7, "edit_url": "https://x/edit"}

    monkeypatch.setattr(
        "app.dashboard.cms.publish.create_wordpress_draft_for_project",
        fake_draft,
    )
    brand = MagicMock()
    brand.id = "b1"
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = brand

    out = measure.apply_and_measure(db, project)
    assert out.measurement["cms"]["published"] is True
    assert out.measurement["cms"]["post_id"] == 7
