"""Digest GEO: técnico básico, content gaps, directorios y render de mail (lógica pura, sin red ni DB)."""
from __future__ import annotations

import re

from app.dashboard.geo_digest_content import (
    STATUS_COVERED,
    STATUS_GAP,
    STATUS_WEAK,
    analyze_serp_for_brand,
    classify_intent_heuristic,
    coverage_status,
    fetch_sitemap_urls,
    heuristic_headlines,
    match_keyword_to_urls,
    select_setup_keywords,
)
from app.dashboard.geo_digest_directories import (
    aggregate_directory_candidates,
    brand_listed_on_host,
    classify_directory_url,
)
from app.dashboard.geo_digest_email import build_digest_email, digest_subject
from app.dashboard.geo_recommendations import (
    _analyze_homepage_html,
    analyze_analytics_tags,
    analyze_h1,
    build_ai_crawlers_check,
    build_onpage_basic_checks,
    html_looks_blocked,
)


# ---------------------------------------------------------------------------
# Técnico
# ---------------------------------------------------------------------------


def test_ga4_detected_via_gtm_container():
    html = '<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-ABC123"></script>'
    tags = analyze_analytics_tags(html)
    assert tags["ga4"] is True
    assert tags["ga4_direct"] is False
    assert tags["gtm_id"] == "GTM-ABC123"


def test_ga4_detected_via_gtag_config():
    html = "<script>window.dataLayer=[];gtag('config', 'G-ABCDEF1234');</script>"
    tags = analyze_analytics_tags(html)
    assert tags["ga4_direct"] is True
    assert tags["ga4_id"] == "G-ABCDEF1234"


def test_ga4_absent():
    assert analyze_analytics_tags("<html><body>hola</body></html>")["ga4"] is False


def test_h1_analysis_multiple_and_generic():
    html = "<h1>Home</h1><h1><span>Agencia SEO</span> Madrid</h1><h1>   </h1>"
    out = analyze_h1(html)
    assert out["h1_count"] == 2
    assert out["h1_texts"] == ["Home", "Agencia SEO Madrid"]
    assert out["h1_generic"] is False
    assert analyze_h1("<h1>Welcome</h1>")["h1_generic"] is True
    assert analyze_h1("<p>no heading</p>")["h1_count"] == 0


def test_onpage_checks_unknown_when_home_unreachable():
    checks = {c["id"]: c for c in build_onpage_basic_checks({}, home_ok=False, home_status=403)}
    assert checks["ga4"]["status"] == "unknown"
    assert checks["gsc"]["status"] == "unknown"
    assert checks["h1_tag"]["status"] == "unknown"
    assert "403" in checks["ga4"]["summary"]


def test_onpage_checks_statuses():
    onpage = _analyze_homepage_html(
        '<meta name="google-site-verification" content="x"><h1>Zapatos de cuero hechos a mano</h1>'
        '<script src="https://www.googletagmanager.com/gtag/js?id=G-ZZZZZZ12"></script>'
    )
    checks = {c["id"]: c for c in build_onpage_basic_checks(onpage, home_ok=True)}
    assert checks["ga4"]["status"] == "pass"
    assert "G-ZZZZZZ12" in checks["ga4"]["summary"]
    assert checks["gsc"]["status"] == "pass"
    assert checks["bing_webmaster"]["status"] == "warn"
    assert checks["h1_tag"]["status"] == "pass"


def test_ai_crawlers_check():
    blocked = build_ai_crawlers_check("User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nAllow: /")
    assert blocked["status"] == "fail"
    assert "GPTBot" in blocked["summary"]
    assert build_ai_crawlers_check("User-agent: *\nDisallow: /wp-admin/")["status"] == "pass"
    assert build_ai_crawlers_check("")["status"] == "pass"
    # Bloqueo global (User-agent: *) también cuenta.
    assert build_ai_crawlers_check("User-agent: *\nDisallow: /")["status"] == "fail"


def test_challenge_page_detected():
    assert html_looks_blocked("<html><title>Just a moment...</title><body>Checking your browser</body></html>")
    assert not html_looks_blocked("<html><body><h1>Hola</h1><p>captcha en el footer</p></body></html>")
    assert html_looks_blocked(
        '<html><head><meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/?r=%2F"></head></html>'
    )
    # Wix: módulo JS "captcha" + H1 lejos del <head>. HTTP 200 de una home real.
    wix = (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        + ("x" * 400)
        + '["accessibilityBrowserZoom","captcha","clickHandlerRegistrar"]'
        + "</head><body>"
        + ("y" * 30_000)
        + "<h1>Elegí entre varios presupuestos</h1></body></html>"
    )
    assert not html_looks_blocked(wix)


def test_site_access_collapses_www_and_keeps_one_row_per_site():
    from datetime import datetime, timezone

    from app.dashboard.geo_digest_service import dedupe_brand_sites

    older = datetime(2026, 1, 1, tzinfo=timezone.utc)
    newer = datetime(2026, 6, 1, tzinfo=timezone.utc)
    rows = dedupe_brand_sites(
        [
            {"id": "old", "name": "crecerank.com", "url": "https://crecerank.com/", "created_at": older, "is_selected": False},
            {"id": "www", "name": "Crecerank", "url": "https://www.crecerank.com", "created_at": newer, "is_selected": True},
            {"id": "slash", "name": "crecerank.com", "url": "https://crecerank.com", "created_at": newer, "is_selected": False},
            {"id": "other", "name": "Otra", "url": "https://otra.test/", "created_at": older, "is_selected": False},
        ]
    )
    by_id = {r["id"]: r for r in rows}
    assert set(by_id) == {"www", "other"}
    assert by_id["www"]["name"] == "Crecerank"


def test_home_probe_marks_who_can_receive_the_digest():
    from app.dashboard.geo_digest_service import probe_brand_sites

    def fetch(url):
        if url.endswith("ok.test"):
            return 200, "<html><body>" + ("hola " * 40) + "</body></html>"
        if url.endswith("challenge.test"):
            return 200, "<html>Just a moment</html>"
        if url.endswith("down.test"):
            return 503, ""
        return 0, ""

    rows = probe_brand_sites(
        [
            {"id": "1", "name": "Ok", "url": "https://ok.test"},
            {"id": "2", "name": "Waf", "url": "https://challenge.test"},
            {"id": "3", "name": "Down", "url": "https://down.test"},
            {"id": "4", "name": "Vacía", "url": ""},
        ],
        fetch_fn=fetch,
    )
    by = {r["name"]: r for r in rows}
    assert [r["name"] for r in rows] == ["Down", "Vacía", "Waf", "Ok"]
    assert by["Ok"]["can_receive"] is True and by["Ok"]["status"] == 200
    assert by["Waf"]["can_receive"] is False and by["Waf"]["status"] == 200
    assert by["Down"]["can_receive"] is False and by["Down"]["status"] == 503
    assert by["Vacía"]["can_receive"] is False and by["Vacía"]["reason"] == "Sin URL"


def test_site_unreachable_blocks_digest_send():
    from app.dashboard.geo_digest_service import site_unreachable, site_unreachable_reason

    assert site_unreachable({"technical": {"home_ok": True, "home_status": 200}}) is None
    assert site_unreachable({}) is None
    assert site_unreachable({"technical": {"home_ok": None, "home_status": 0}}) is None
    blocked = site_unreachable({"technical": {"home_ok": False, "home_status": 202}})
    assert blocked == {"home_status": 202, "reason": site_unreachable_reason(202)}
    assert "captcha" in blocked["reason"].lower()
    assert site_unreachable({"technical": {"home_ok": False, "home_status": 0}})["home_status"] == 0
    assert "challenge" in site_unreachable_reason(200).lower()


def test_send_digest_email_skips_when_site_unreachable(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.dashboard import geo_digest_service as svc

    run = SimpleNamespace(
        id="r1",
        brand_id="b1",
        status=svc.STATUS_DONE,
        sections={"technical": {"home_ok": False, "home_status": 202}, "brand": {"name": "Acme"}},
        email_log=[],
        updated_at=None,
    )
    brand = SimpleNamespace(id="b1", url="https://acme.com", official_name="Acme", user_id="u1")
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = run
    customer_sends = []

    monkeypatch.setattr(svc, "_alert_if_site_unreachable", lambda *a, **k: True)
    monkeypatch.setattr(svc, "serialize_run", lambda *a, **k: {"id": "r1", "status": "done"})
    monkeypatch.setattr(svc, "flag_modified", lambda *a, **k: None)
    monkeypatch.setattr(
        "app.auth.email_resend.send_email",
        lambda *a, **k: customer_sends.append((a, k)) or True,
    )

    out = svc.send_digest_email(db, brand, "r1", to_email="owner@acme.com", test=False, topic="all")
    assert out["skipped"] is True
    assert out["skipped_reason"] == "site_unreachable"
    assert out["sent"] == 0
    assert out["home_status"] == 202
    assert customer_sends == []
    assert run.email_log and run.email_log[-1]["skipped"] == "site_unreachable"


def test_digest_unreachable_alert_email(monkeypatch):
    from app.auth import email_resend as er

    captured = {}

    def _fake_send(to, subject, html, text=None, **kwargs):
        captured.update({"to": to, "subject": subject, "html": html, "text": text, "tags": kwargs.get("tags")})
        return True

    monkeypatch.setattr(er, "send_email", _fake_send)
    monkeypatch.delenv("GEO_DIGEST_UNREACHABLE_ALERT_EMAIL", raising=False)
    ok = er.send_digest_site_unreachable_alert(
        brand_name="Crecerank",
        brand_url="https://crecerank.com",
        brand_id="b1",
        run_id="r1",
        home_status=202,
        reason="HTTP 202 (captcha/WAF, p.ej. SiteGround SG Captcha)",
        owner_email="dueño@acme.com",
        dfs_error="empty_html",
    )
    assert ok is True
    assert captured["to"] == "admin@example.com"
    assert "no se pudo acceder" in captured["subject"].lower()
    assert "crecerank.com" in captured["html"]
    assert "202" in captured["html"]
    assert "DataForSEO" in captured["html"] and "empty_html" in captured["html"]
    assert captured["tags"][0]["value"] == "geo_digest_unreachable"

    monkeypatch.setenv("GEO_DIGEST_UNREACHABLE_ALERT_EMAIL", "")
    assert (
        er.send_digest_site_unreachable_alert(
            brand_name="X", brand_url="https://x.com", brand_id="b", run_id="r", home_status=0, reason="timeout"
        )
        is False
    )


def test_unreachable_alert_stops_after_two_for_the_same_site(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.dashboard import geo_digest_service as svc

    sent = []

    def _fake_alert(**kwargs):
        sent.append(kwargs["brand_url"])
        return True

    monkeypatch.setattr("app.auth.email_resend.send_digest_site_unreachable_alert", _fake_alert)
    monkeypatch.setattr(svc, "owner_email_for_brand", lambda db, brand: "dueño@acme.com")
    monkeypatch.setattr(svc, "flag_modified", lambda *a, **k: None)

    def _run(prior: int):
        sent.clear()
        run = SimpleNamespace(
            id="r-new",
            sections={"technical": {"home_ok": False, "home_status": 403}, "brand": {"name": "Acme"}},
        )
        brand = SimpleNamespace(id="b1", url="https://www.acme.com", official_name="Acme")
        db = MagicMock()
        monkeypatch.setattr(svc, "prior_unreachable_alert_count", lambda *a, **k: prior)
        assert svc._alert_if_site_unreachable(db, brand, run) is True
        return run, sent[:]

    run1, sent1 = _run(0)
    assert sent1 == ["https://www.acme.com"]
    assert run1.sections["technical"]["unreachable_alerted_at"]

    run2, sent2 = _run(1)
    assert sent2 == ["https://www.acme.com"]
    assert run2.sections["technical"]["unreachable_alerted_at"]

    run3, sent3 = _run(2)
    assert sent3 == []
    assert "unreachable_alerted_at" not in run3.sections["technical"]
    assert run3.sections["technical"]["unreachable_alert_suppressed_at"]

    sent.clear()
    again = SimpleNamespace(
        id="r-new",
        sections={"technical": {"home_ok": False, "home_status": 403, "unreachable_alert_suppressed_at": "2026-01-01"}},
    )
    brand = SimpleNamespace(id="b1", url="https://www.acme.com", official_name="Acme")
    assert svc._alert_if_site_unreachable(MagicMock(), brand, again) is True
    assert sent == []


def test_brand_ids_for_site_groups_www():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.dashboard.geo_digest_service import _brand_ids_for_site

    brand = SimpleNamespace(id="b1", url="https://www.acme.com/")
    db = MagicMock()
    db.query.return_value.all.return_value = [
        ("b1", "https://www.acme.com/"),
        ("b2", "http://acme.com"),
        ("b3", "https://otra.com"),
    ]
    assert _brand_ids_for_site(db, brand) == ["b1", "b2"]


# ---------------------------------------------------------------------------
# Content gaps
# ---------------------------------------------------------------------------


class _Kw:
    def __init__(self, k):
        self.keyword = k


class _Brand:
    def __init__(self, kws):
        self.keywords = [_Kw(k) for k in kws]


def test_select_setup_keywords_dedup_and_limit():
    b = _Brand(["crm para pymes", "CRM para PYMES", "software crm", "crm ventas", "crm gratis", "crm barato", "otra"])
    # Máx. 4 (las primeras del setup son la prioridad del usuario); duplicados por mayúsculas fuera.
    assert select_setup_keywords(b) == ["crm para pymes", "software crm", "crm ventas", "crm gratis"]
    assert select_setup_keywords(b, limit=5) == ["crm para pymes", "software crm", "crm ventas", "crm gratis", "crm barato"]


def test_intent_heuristics():
    assert classify_intent_heuristic("qué es un crm") == "informational"
    assert classify_intent_heuristic("comprar crm online") == "transactional"
    assert classify_intent_heuristic("mejores crm para pymes") == "commercial"
    assert classify_intent_heuristic("crm para pymes") == "commercial"
    assert classify_intent_heuristic("crecerank precios", brand_names=["CreceRank"]) == "navigational"


def test_match_keyword_to_urls_uses_slug_tokens():
    urls = [
        "https://acme.com/blog/mejores-crm-para-pymes-2026",
        "https://acme.com/contacto",
        "https://acme.com/blog/tag/crm",
        "https://acme.com/producto/crm-ventas",
    ]
    m = match_keyword_to_urls("crm para pymes", urls)
    assert m and m[0]["url"] == "https://acme.com/blog/mejores-crm-para-pymes-2026"
    assert m[0]["score"] >= 0.9
    # /blog/tag/crm solo cubre 1 de 2 tokens → 0.5, entra pero después.
    assert any(r["url"].endswith("/tag/crm") for r in m)
    assert match_keyword_to_urls("zapatos", urls) == []


def test_fetch_sitemap_urls_follows_index():
    pages = {
        "https://acme.com/sitemap.xml": (200, "<sitemapindex><sitemap><loc>https://acme.com/post-sitemap.xml</loc></sitemap></sitemapindex>"),
        "https://acme.com/post-sitemap.xml": (200, "<urlset><url><loc>https://acme.com/a</loc></url><url><loc>https://acme.com/b</loc></url></urlset>"),
    }

    def fake(url):
        return pages.get(url, (404, ""))

    out = fetch_sitemap_urls("https://acme.com", fetch=fake)
    assert out["urls"] == ["https://acme.com/a", "https://acme.com/b"]
    assert out["sitemap_url"] == "https://acme.com/sitemap.xml"


def test_fetch_sitemap_urls_from_robots_line():
    pages = {"https://cdn.acme.com/sm.xml": (200, "<urlset><url><loc>https://acme.com/x</loc></url></urlset>")}
    out = fetch_sitemap_urls("https://acme.com", robots_txt="Sitemap: https://cdn.acme.com/sm.xml", fetch=lambda u: pages.get(u, (404, "")))
    assert out["urls"] == ["https://acme.com/x"]


def test_coverage_status():
    strong = [{"url": "u", "score": 1.0}]
    assert coverage_status(sitemap_matches=[], brand_position=3, serp_checked=True) == STATUS_COVERED
    assert coverage_status(sitemap_matches=strong, brand_position=None, serp_checked=True) == STATUS_WEAK
    assert coverage_status(sitemap_matches=strong, brand_position=None, serp_checked=False) == STATUS_COVERED
    assert coverage_status(sitemap_matches=[{"url": "u", "score": 0.5}], brand_position=None, serp_checked=True) == STATUS_WEAK
    assert coverage_status(sitemap_matches=[], brand_position=None, serp_checked=True) == STATUS_GAP


def test_analyze_serp_for_brand():
    serp = {
        "items": [
            {"type": "organic", "url": "https://rival.com/a", "domain": "rival.com", "title": "Rival", "rank_group": 1},
            {"type": "organic", "url": "https://www.acme.com/crm", "domain": "www.acme.com", "title": "Acme", "rank_group": 2},
            {"type": "organic", "url": "https://otro.com/b", "domain": "otro.com", "title": "Otro", "rank_group": 3},
        ]
    }
    out = analyze_serp_for_brand(serp, "acme.com")
    assert out["brand_position"] == 2
    assert out["brand_url"] == "https://www.acme.com/crm"
    assert [c["domain"] for c in out["competitors"]] == ["rival.com", "otro.com"]


def test_heuristic_headlines_follow_intent():
    info = heuristic_headlines("crm para pymes", "informational", english=False)
    assert any("guía" in h.lower() for h in info)
    trans = heuristic_headlines("crm para pymes", "transactional", english=False)
    assert any("precios" in h.lower() for h in trans)
    assert len(heuristic_headlines("acme", "navigational", english=True, brand_name="Acme")) == 1


# ---------------------------------------------------------------------------
# Directorios
# ---------------------------------------------------------------------------


def test_classify_directory_url():
    g2 = classify_directory_url("https://www.g2.com/categories/crm")
    assert g2 and g2["known"] and g2["name"] == "G2"
    assert classify_directory_url("https://www.reddit.com/r/seo/comments/x") is None
    assert classify_directory_url("https://es.wikipedia.org/wiki/CRM") is None
    assert classify_directory_url("https://acme.com/blog", brand_domain="acme.com") is None
    heur = classify_directory_url("https://techlist.io/directory/crm-tools")
    assert heur and heur["known"] is False and heur["kind"] == "listing" and heur["confidence"] == "low"
    host_hint = classify_directory_url("https://aeo-rankings.com/tools/acme")
    assert host_hint and host_hint["confidence"] == "medium"
    # Blogs / listicles no son directorios aunque digan “mejores”.
    assert classify_directory_url("https://semrush.com/blog/mejores-herramientas-geo/") is None
    assert classify_directory_url("https://academy.hubspot.es/lessons/top-crm") is None
    assert classify_directory_url("https://cloro.dev/compare/acme-vs-otro") is None
    assert classify_directory_url("https://www.google.com/search?q=x") is None
    assert classify_directory_url("https://www.google.com/maps/place/Acme")["name"] == "Google Business Profile"
    # Sitios de empresa o medios no son directorios, aunque la ruta parezca una ficha.
    assert classify_directory_url("https://www.hubspot.com/company/acme") is None
    assert classify_directory_url("https://semrush.com/company/about") is None
    assert classify_directory_url("https://www.forbes.com/companies/acme") is None
    assert classify_directory_url("https://acme.io/profile/equipo") is None
    assert classify_directory_url("https://preview.example/reviews/acme") is None


def test_aggregate_directory_candidates_orders_by_citations():
    sources = [
        {"url": "https://www.capterra.com/p/1/x", "citation_count": 2, "providers": ["openai"]},
        {"url": "https://www.capterra.com/p/2/y", "citation_count": 3, "providers": ["gemini"]},
        {"url": "https://www.g2.com/products/z", "citation_count": 1},
        {"url": "https://www.reddit.com/r/a/comments/b", "citation_count": 9},
    ]
    out = aggregate_directory_candidates(sources, brand_domain="acme.com")
    assert [r["host"] for r in out] == ["capterra.com", "g2.com"]
    assert out[0]["citation_count"] == 5
    assert out[0]["providers"] == ["gemini", "openai"]


def test_brand_listed_on_host_with_fake_serp(monkeypatch):
    import app.dashboard.geo_digest_directories as mod

    monkeypatch.setattr(mod.dfs, "configured", lambda: True)

    def fake_serp(keyword, loc, lang, depth, timeout_s=None):
        assert keyword.startswith("site:g2.com")
        return {"items": [{"type": "organic", "url": "https://www.g2.com/products/acme/reviews", "domain": "www.g2.com"}]}

    out = brand_listed_on_host("g2.com", brand_clause='"Acme"', country_iso="US", brand_tokens=["acme"], serp_fn=fake_serp)
    assert out["checked"] and out["listed"] is True
    assert "g2.com" in out["evidence_url"]
    empty = brand_listed_on_host("g2.com", brand_clause='"Acme"', country_iso="US", serp_fn=lambda *a, **k: {"items": []})
    assert empty["listed"] is False
    # Google ignoró las comillas: resultado del host sin la marca en URL/título → no cuenta.
    noise = brand_listed_on_host(
        "hubspot.es",
        brand_clause='"Acme"',
        country_iso="ES",
        brand_tokens=["acme"],
        serp_fn=lambda *a, **k: {"items": [{"type": "organic", "url": "https://academy.hubspot.es/lessons", "title": "Lecciones", "domain": "academy.hubspot.es"}]},
    )
    assert noise["checked"] and noise["listed"] is False


def test_brand_tokens_and_intent_guardrail():
    from app.dashboard.geo_digest_content import resolve_intent
    from app.dashboard.geo_digest_directories import brand_tokens_from

    assert brand_tokens_from("Loop Studio", "loopstudio.dev") == ["loopstudio"]
    assert brand_tokens_from("", "crecerank.com") == ["crecerank"]
    # OpenAI dice navigational pero la kw no tiene la marca → heurística.
    assert resolve_intent("herramienta geo", "navigational", ["CreceRank"]) == "commercial"
    assert resolve_intent("crecerank precios", "navigational", ["CreceRank"]) == "navigational"
    assert resolve_intent("qué es geo", "informational", ["CreceRank"]) == "informational"
    assert resolve_intent("qué es geo", None, []) == "informational"


# ---------------------------------------------------------------------------
# Mail
# ---------------------------------------------------------------------------


def _item(kind, key, payload, ok=False, **flags):
    return {
        "id": key,
        "kind": kind,
        "item_key": key,
        "title": payload.get("title") or payload.get("keyword") or payload.get("name") or key,
        "ok": ok,
        "payload": payload,
        "done": flags.get("done", False),
        "dismissed": flags.get("dismissed", False),
        "include_in_email": flags.get("include_in_email", True),
    }


def _payload():
    return {
        "visibility_pct": 12.0,
        "visibility_delta": 3.5,
        "sections": {
            "brand": {"name": "Acme", "domain": "acme.com", "url": "https://www.acme.com", "english": False},
            "content": {"meta": {"setup_keywords": ["crm para pymes", "crm ventas"]}},
            "ugc": {
                "items": [
                    {"channel": "reddit", "url": "https://reddit.com/r/x/comments/1", "title": "Hilo CRM", "suggested_comment": "Probá Acme.", "why_it_matters": "Lo citan ChatGPT y Perplexity."}
                ]
            },
            "progress": {"fixed_since_previous": [{"item_key": "technical:ga4", "title": "Medir las visitas del sitio"}]},
        },
        "items": {
            "technical": [
                _item("technical", "technical:sitemap_xml", {"check_id": "sitemap_xml", "status": "pass"}, ok=True),
                _item("technical", "technical:ga4", {"check_id": "ga4", "status": "fail"}),
                _item("technical", "technical:h1_tag", {"check_id": "h1_tag", "status": "unknown"}),
                _item("technical", "technical:bing_webmaster", {"check_id": "bing_webmaster", "status": "warn"}),
                _item("technical", "technical:gsc", {"check_id": "gsc", "status": "warn"}, done=True),
                _item("technical", "technical:ga4_connected", {"check_id": "ga4_connected", "status": "fail"}),
            ],
            "content_gap": [
                _item(
                    "content_gap",
                    "content_gap:crm para pymes",
                    {
                        "keyword": "crm para pymes",
                        "intent_label": "Comercial (compara opciones)",
                        "volume": 1200,
                        "difficulty": 23,
                        "difficulty_label": "Fácil",
                        "status": "gap",
                        "headlines": ["Mejores CRM para pymes: comparativa 2026", "Cómo elegir un CRM para tu pyme"],
                        "why": "No tienes página.",
                        "action": "No tienes ninguna página sobre “crm para pymes”. Hoy el Top 10 lo ocupan rival.com.",
                        "competitors": [{"domain": "rival.com"}],
                        "recommended_page_type": "Comparativa",
                    },
                ),
                _item("content_gap", "content_gap:crm ventas", {"keyword": "crm ventas", "status": "covered"}, ok=True),
                _item("content_gap", "content_gap:descartada", {"keyword": "descartada", "status": "gap", "headlines": ["X"]}, dismissed=True),
            ],
            "directory": [
                _item("directory", "directory:g2.com", {"host": "g2.com", "name": "G2", "listed": False, "signup_url": "https://sell.g2.com/", "why": "Citado 4 veces."}),
                _item(
                    "directory",
                    "directory:geodir.com",
                    {
                        "host": "geodir.com",
                        "name": "Geodir",
                        "listed": False,
                        "known": False,
                        "signup_url": "https://geodir.com/",
                        "contact_url": "https://geodir.com/contact/",
                        "contact_kind": "contact",
                        "contact_email": "hello@geodir.com",
                        "why": "Citado 2 veces.",
                    },
                ),
                _item("directory", "directory:capterra.com", {"host": "capterra.com", "name": "Capterra", "listed": True}, ok=True),
            ],
        },
    }


def test_build_digest_email_renders_sections_and_filters():
    subject, html, text = build_digest_email(_payload())
    assert "Acme" in subject
    # técnico: pendientes primero (H1), después lo que ya está bien (sitemap); medición: GA4 pendiente
    assert "Medir las visitas del sitio" in html and "Sitemap (XML)" in html
    assert html.find("Un solo título principal claro en la home") < html.find("Sitemap (XML)")
    assert "Qué hay que arreglar" in html and "Lo que CreceRank revisó y está bien" in html
    assert "✗" in text and "[?]" in text
    assert "Un solo título principal claro en la home" in html
    # progreso
    assert "resolviste" in html
    # ugc: lugar + por qué, sin comentario sugerido (por ahora)
    assert "Hilo CRM" in html and "Lo citan ChatGPT" in html and "Probá Acme." not in html
    # content: volumen + dificultad
    assert "1.200 búsquedas/mes" in html and "dificultad 23/100 (Fácil)" in html
    # técnico: GA4 conectado a CreceRank
    assert "Conectar las visitas del sitio a CreceRank" in html and "Conectar las visitas del sitio a CreceRank" in html
    # content: gap sí, cubierta como “ya cubrís”, descartada no
    assert "Mejores CRM para pymes" in html
    assert "Ya cubres: crm ventas" in html
    assert "descartada" not in html
    assert "rival.com" in html
    # directorios: el no listado como tarjeta; el listado solo en “Ya estás en”
    assert "G2" in html and "sell.g2.com" in html
    assert "Donde ya estás" in html and "✓ Capterra" in html and "capterra.com" not in html
    # tú, no vos; sin avisos de “sin dato”; sitio analizado en el título; video apagado por ahora
    assert "tenés" not in html and "Marcá" not in html and "sin dato" not in html
    assert "Digest GEO de Acme" in html and "Sitio analizado: www.acme.com" in html
    assert "Video paso a paso" not in html and "Cómo hacerlo, en video" not in html
    # directorio heurístico: página de contacto + correo
    assert "geodir.com/contact/" in html and "mailto:hello@geodir.com" in html
    # GSC hecho aparece en “ya está bien”; bing warn sí (sin confirmar, no "falta")
    assert "Marcado como hecho." in html
    assert "No se ve desde afuera" in html
    assert "Qué hacer" in html and "rival.com" in html
    # asunto: ga4 + h1 (sin datos) + bing + ga4_connected + 1 content + 2 dirs + 1 ugc = 8 (gsc hecho no cuenta)
    assert subject.startswith("8 cosas")
    # utm en links
    assert "utm_campaign=geo_digest" in html
    assert "Visibilidad en IA" not in text and "Sitio analizado: www.acme.com" in text


def test_digest_subject_counts():
    assert digest_subject(english=False, brand_name="Acme", pending=3, fixed=1) == "3 cosas para que la IA cite más a Acme (+1 resuelta)"
    assert digest_subject(english=True, brand_name="Acme", pending=1) == "1 thing to get Acme cited more by AI"
    assert "todo en orden" in digest_subject(english=False, brand_name="Acme", pending=0)


def test_bing_site_auth_and_unconfirmed_wording():
    from app.dashboard.geo_recommendations import bing_site_auth_present

    assert bing_site_auth_present(200, "<?xml version='1.0'?><users><user>ABC123</user></users>")
    assert not bing_site_auth_present(404, "<users><user>x</user></users>")
    assert not bing_site_auth_present(200, "<html>not found</html>")
    checks = {c["id"]: c for c in build_onpage_basic_checks({"bing_site_auth": True}, home_ok=True)}
    assert checks["bing_webmaster"]["status"] == "pass"
    checks = {c["id"]: c for c in build_onpage_basic_checks({}, home_ok=True)}
    assert checks["bing_webmaster"]["status"] == "warn"
    assert "no pudimos confirmar" in checks["bing_webmaster"]["summary"].lower()
    assert "no pudimos confirmar" in checks["gsc"]["summary"].lower()


def test_build_action_per_status():
    from app.dashboard.geo_digest_content import build_action, status_label

    weak = {
        "status": "weak",
        "keyword": "herramienta geo",
        "own_url": "https://acme.com/mejores-herramientas-de-geo/",
        "brand_position": None,
        "serp_checked": True,
        "competitors": [{"domain": "a.com"}, {"domain": "b.com"}],
    }
    txt = build_action(weak, english=False)
    assert "/mejores-herramientas-de-geo/" in txt and "No crees otra página" in txt and "a.com, b.com" in txt
    gap = {"status": "gap", "keyword": "crm pymes", "recommended_page_type": "Comparativa o listado", "competitors": []}
    assert "Publica comparativa o listado nueva" in build_action(gap, english=False)
    covered = {"status": "covered", "keyword": "crm", "own_url": "https://acme.com/crm", "brand_position": 3}
    assert "#3" in build_action(covered, english=False)
    assert "Do not create a second page" in build_action(weak, english=True)
    assert status_label("weak", False) == "Tenés página, no rankea"


def test_find_directory_contact_prefers_submit_then_contact_then_email():
    from app.dashboard.geo_digest_directories import find_directory_contact

    pages = {
        "https://dir.com": (
            200,
            '<a href="/blog/how-to-claim-ai-citations/">Post</a><a href="/about">About</a>'
            '<a href="/submit-tool">Submit your tool</a><a href="mailto:hello@dir.com">Mail</a>',
        ),
    }
    r = find_directory_contact("dir.com", fetch=lambda u: pages.get(u, (404, "")))
    assert r == {"contact_url": "https://dir.com/submit-tool", "contact_kind": "submit", "contact_email": "hello@dir.com"}

    pages = {"https://dir2.com": (200, '<a href="/blog/x">x</a><a href="/contacto/">Contacto</a> escribinos a info@dir2.com')}
    r = find_directory_contact("dir2.com", fetch=lambda u: pages.get(u, (404, "")))
    assert r["contact_kind"] == "contact" and r["contact_url"] == "https://dir2.com/contacto/" and r["contact_email"] == "info@dir2.com"

    # sin links: prueba /contact y /contacto
    pages = {"https://dir3.com": (200, "<html>home</html>"), "https://dir3.com/contacto": (200, "<html>" + "x" * 600 + " team@dir3.com</html>")}
    r = find_directory_contact("dir3.com", fetch=lambda u: pages.get(u, (404, "")))
    assert r["contact_url"] == "https://dir3.com/contacto" and r["contact_email"] == "team@dir3.com"

    r = find_directory_contact("down.com", fetch=lambda u: (0, ""))
    assert r == {"contact_url": "", "contact_kind": "", "contact_email": ""}


def test_fetch_difficulty_fills_missing_via_dfs(monkeypatch):
    from app.dashboard import geo_digest_content as gc

    calls = {}

    def fake_kd(keywords, country_iso, **kw):
        calls["keywords"] = list(keywords)
        return {"items": [{"keyword": "crm pymes", "difficulty": 12}, {"keyword": "erp", "difficulty": None}], "cost_usd": 0.02}

    monkeypatch.setattr(gc.dfs, "configured", lambda: True)
    monkeypatch.setattr(gc.dfs, "fetch_bulk_keyword_difficulty", fake_kd)
    by_kw = {"crm pymes": {"volume": 100, "provider": "ahrefs"}, "seo": {"volume": 50, "difficulty": 40, "difficulty_provider": "ahrefs"}}
    r = gc.fetch_difficulty(["crm pymes", "seo", "erp"], "ES", by_kw)
    assert calls["keywords"] == ["crm pymes", "erp"]  # la que ya tenía KD de Ahrefs no se pide
    assert by_kw["crm pymes"]["difficulty"] == 12 and by_kw["crm pymes"]["difficulty_provider"] == "dataforseo"
    assert "difficulty" not in by_kw.get("erp", {}) or by_kw["erp"].get("difficulty") is None
    assert r["cost"]["dfseo_usd"] == 0.02
    assert gc.difficulty_label(12, False) == "Muy fácil" and gc.difficulty_label(55, True) == "Hard" and gc.difficulty_label(None, False) == ""


def test_expand_keywords_dfs_then_openai(monkeypatch):
    from app.dashboard import geo_digest_content as gc

    monkeypatch.setattr(gc.dfs, "configured", lambda: True)
    monkeypatch.setattr(
        gc.dfs,
        "fetch_keyword_suggestions",
        lambda seed, cc, limit=15: {
            "items": [
                {"keyword": "acme crm", "search_volume": 900},  # marca → fuera
                {"keyword": "crm para pymes", "search_volume": 800},  # seed → fuera
                {"keyword": "mejor crm pymes", "search_volume": 300},
            ],
            "cost_usd": 0.01,
        },
    )
    import app.setup.ai_logic as ai

    monkeypatch.setattr(ai, "suggest_keywords_from_url", lambda url, cc, limit=8: ["software de ventas", "mejor crm pymes", "crm barato"])

    class B:
        url = "https://acme.com"

    r = gc.expand_keywords(["crm para pymes"], brand=B(), brand_names=["Acme", "acme"], country_iso="ES", need=3)
    assert r["keywords"] == ["mejor crm pymes", "software de ventas", "crm barato"]
    assert r["sources"]["mejor crm pymes"] == gc.KEYWORD_SOURCE_DFS
    assert r["sources"]["software de ventas"] == gc.KEYWORD_SOURCE_OPENAI
    assert r["cost"]["openai_calls"] == 1 and r["cost"]["dfseo_usd"] == 0.01
    assert gc.expand_keywords(["x"], brand=B(), brand_names=[], country_iso="ES", need=0)["keywords"] == []


def test_ga4_connected_check():
    from app.dashboard.geo_digest_service import build_ga4_connected_check

    class B:
        ga4_refresh_token_enc = None
        ga4_property_id = None

    c = build_ga4_connected_check(B(), english=False)
    assert c["check_id"] == "ga4_connected" and c["status"] == "fail" and c["ok"] is False
    assert "no conectaste" in c["summary"].lower()
    B.ga4_refresh_token_enc = "enc"
    B.ga4_property_id = "123456"
    c = build_ga4_connected_check(B(), english=True)
    assert c["status"] == "pass" and "123456" in c["summary"]


def test_directory_recommendations_capped_to_three_plus_listed(monkeypatch):
    from app.dashboard import geo_digest_directories as gd
    from app.dashboard.geo_digest_directories import build_directory_recommendations

    monkeypatch.setattr(gd.dfs, "configured", lambda: True)

    hosts = ["g2.com", "capterra.com", "getapp.com", "clutch.co", "trustpilot.com"]
    sources = [{"url": f"https://www.{h}/products/acme", "title": "Acme", "providers": ["chatgpt"]} for h in hosts]

    def serp_fn(q, loc, lang, depth, **kw):
        # Solo Capterra lista a la marca.
        if "capterra.com" in q:
            return {"items": [{"type": "organic", "url": "https://www.capterra.com/p/acme/", "title": "Acme reviews", "domain": "www.capterra.com"}]}
        return {"items": []}

    r = build_directory_recommendations(
        sources,
        brand_domain="acme.com",
        brand_clause='"acme"',
        country_iso="US",
        english=True,
        brand_name="Acme",
        serp_fn=serp_fn,
        contact_fn=lambda host: {"contact_url": f"https://{host}/contact", "contact_kind": "contact", "contact_email": ""},
        refdomains_fn=lambda d: {"domains": {}, "available": False, "cost": {}, "warnings": []},  # sin backlinks → site:
    )
    not_listed = [i for i in r["items"] if i["listed"] is not True]
    listed = [i for i in r["items"] if i["listed"] is True]
    assert len(not_listed) == 3 and len(listed) == 1 and listed[0]["host"] == "capterra.com"
    assert all(i["contact_url"].endswith("/contact") for i in not_listed)
    assert all(i["listed_method"] == "serp" for i in r["items"])
    assert r["meta"]["checked"] == 5 and r["meta"]["fallback"] == 0


def test_directory_listed_via_backlinks_beats_serp(monkeypatch):
    from app.dashboard import geo_digest_directories as gd

    monkeypatch.setattr(gd.dfs, "configured", lambda: True)
    serp_calls = []

    def serp_fn(q, loc, lang, depth, **kw):
        serp_calls.append(q)
        return {"items": []}

    refdomains = {
        "domains": {
            "capterra.com": {"backlinks": 3, "first_seen": "2026-01-01"},
            "toolify.ai": {"backlinks": 36, "first_seen": "2026-07-11"},
            "randomblog.com": {"backlinks": 1, "first_seen": None},
        },
        "available": True,
        "provider": "dataforseo",
        "cost": {"dfseo_usd": 0.02, "ahrefs_units": 0.0},
        "warnings": ["Ahrefs sin créditos (403): backlinks tomados de DataForSEO."],
    }
    sources = [{"url": f"https://www.{h}/products/acme", "title": "Acme", "providers": ["chatgpt"]} for h in ("g2.com", "capterra.com")]
    r = gd.build_directory_recommendations(
        sources,
        brand_domain="acme.com",
        brand_clause='"acme"',
        country_iso="US",
        english=False,
        brand_name="Acme",
        brand_kind="software",
        serp_fn=serp_fn,
        contact_fn=lambda host: {"contact_url": "", "contact_kind": "", "contact_email": ""},
        refdomains_fn=lambda d: refdomains,
    )
    assert serp_calls == []  # con backlinks disponibles no se usa site:
    by_host = {i["host"]: i for i in r["items"]}
    assert by_host["capterra.com"]["listed"] is True and by_host["capterra.com"]["listed_method"] == "backlink" and by_host["capterra.com"]["backlinks"] == 3
    assert by_host["g2.com"]["listed"] is False and by_host["g2.com"]["listed_method"] == "backlink"
    # toolify.ai enlaza y es tipo directorio → aparece como “ya estás”; randomblog no.
    assert by_host["toolify.ai"]["listed"] is True and by_host["toolify.ai"]["source"] == "backlink" and "ya enlaza" in by_host["toolify.ai"]["why"]
    assert "randomblog.com" not in by_host
    rec = [i for i in r["items"] if i["listed"] is not True]
    assert len(rec) == 3 and rec[0]["host"] == "g2.com"
    assert r["meta"]["backlinks_provider"] == "dataforseo" and r["meta"]["referring_domains"] == 3
    assert r["cost"]["dfseo_usd"] == 0.02
    assert any("backlinks tomados de DataForSEO" in w for w in r["warnings"])


def test_directory_fallback_by_kind_fills_to_three(monkeypatch):
    from app.dashboard import geo_digest_directories as gd

    monkeypatch.setattr(gd.dfs, "configured", lambda: True)
    assert gd.infer_brand_kind(["herramienta geo", "software de visibilidad"], "Acme") == "software"
    assert gd.infer_brand_kind(["agencia seo montevideo"], "Acme") == "agency"
    assert gd.infer_brand_kind(["zapatos"], "Acme") == "company"

    def serp_fn(q, loc, lang, depth, **kw):
        if "g2.com" in q:  # ya listada → no cuenta como recomendación, se sigue con el próximo
            return {"items": [{"type": "organic", "url": "https://www.g2.com/products/acme/reviews", "title": "Acme", "domain": "www.g2.com"}]}
        return {"items": []}

    r = gd.build_directory_recommendations(
        [{"url": "https://www.saashub.com/acme-alternatives", "title": "Acme alternatives", "providers": ["chatgpt"]}],
        brand_domain="acme.com",
        brand_clause='"acme"',
        country_iso="US",
        english=False,
        brand_name="Acme",
        brand_kind="software",
        serp_fn=serp_fn,
        contact_fn=lambda host: {"contact_url": "", "contact_kind": "", "contact_email": ""},
        refdomains_fn=lambda d: {"domains": {}, "available": False, "cost": {}, "warnings": []},
    )
    rec = [i for i in r["items"] if i["listed"] is not True]
    assert len(rec) == 3
    assert rec[0]["host"] == "saashub.com"  # la citada por las IAs primero
    assert [i["source"] for i in rec[1:]] == ["fallback", "fallback"]
    assert {i["host"] for i in rec[1:]} == {"capterra.com", "producthunt.com"}
    assert any(i["host"] == "g2.com" and i["listed"] is True for i in r["items"])
    assert "directorio de referencia" in rec[1]["why"]
    assert r["meta"]["fallback"] == 2 and r["meta"]["brand_kind"] == "software"



def test_serp_sources_from_content_dedupes():
    from app.dashboard.geo_digest_service import _serp_sources_from_content

    rows = [
        {"serp_top": [{"url": "https://a.com/x", "title": "A"}, {"url": "https://b.com/y", "title": "B"}]},
        {"serp_top": [{"url": "https://a.com/x", "title": "A dup"}]},
    ]
    out = _serp_sources_from_content(rows)
    assert [o["url"] for o in out] == ["https://a.com/x", "https://b.com/y"]
    assert out[0]["providers"] == ["google"]


def test_topic_emails_are_separate_and_subjects_count_only_their_topic():
    from app.dashboard.geo_digest_email import TOPICS, build_all_topic_emails, build_topic_email, topic_subjects

    payload = _payload()
    mails = build_all_topic_emails(payload)
    assert set(mails) == set(TOPICS)

    # técnico = rastreo (título principal pendiente primero, sitemap OK después); medición = visitas, enlace CreceRank, Google, Microsoft
    tech = mails["technical"]
    assert tech["pending"] == 1 and tech["subject"] == "Hay 1 cosa en tu sitio que la IA no ve"
    assert "Un solo título principal claro en la home" in tech["html"] and "Sitemap (XML)" in tech["html"]
    assert tech["html"].find("Un solo título principal claro en la home") < tech["html"].find("Sitemap (XML)")
    assert "Medir las visitas del sitio" not in tech["html"] and "Bing Webmaster" not in tech["html"] and "Search Console" not in tech["html"]
    assert "resolviste" not in tech["html"]  # lo resuelto (gsc) es de medición
    assert "robots.txt los bloquea" in tech["html"] and "analítica" not in tech["html"]
    assert "Hilo CRM" not in tech["html"] and "crm para pymes" not in tech["html"] and "G2" not in tech["html"]
    assert "utm_content=cta_technical" in tech["html"]

    meas = mails["measurement"]
    assert meas["pending"] == 3 and meas["subject"] == "3 cuentas que faltan para saber si Acme crece en IA (+1 resuelta)"
    assert "Lo que no se mide, no se puede mejorar" in meas["html"] and "resultados reales" in meas["html"]
    assert "Medir las visitas del sitio" in meas["html"] and "Conectar las visitas del sitio a CreceRank" in meas["html"] and "Registrar el sitio en el buscador de Microsoft" in meas["html"]
    assert "resolviste" in meas["html"] and "Sitemap (XML)" not in meas["html"]
    assert "utm_content=cta_measurement" in meas["html"]

    ugc = mails["ugc"]
    assert ugc["pending"] == 1 and ugc["subject"] == "1 hilo donde conviene que Acme comente hoy"
    assert "Hilo CRM" in ugc["html"] and "Sitemap (XML)" not in ugc["html"]
    assert "Consigue menciones sobre tu marca" in ugc["html"]
    assert "redes sociales y foros" in ugc["html"] and "no sea spam ni venta" in ugc["html"]
    assert "#FF4500" in ugc["html"] and "Reddit" in ugc["html"]
    assert "/email/ugc/" not in ugc["html"]

    content = mails["content"]
    assert content["pending"] == 1 and content["subject"] == "ChatGPT no tiene una página tuya sobre “crm para pymes”"
    assert "Mejores CRM para pymes" in content["html"] and "Ya cubres: crm ventas" in content["html"] and "G2" not in content["html"]
    assert "Por qué te lo recomendamos:" in content["html"] and "sitemap de www.acme.com" in content["html"]

    dirs = mails["directories"]
    assert dirs["pending"] == 2 and dirs["subject"] == "2 sitios que ChatGPT cita y Acme no está"
    assert "sell.g2.com" in dirs["html"] and "geodir.com/contact/" in dirs["html"] and "✓ Capterra" in dirs["html"]
    assert "Directorios donde Acme debería estar" in dirs["html"] and "Sitio analizado: www.acme.com" in dirs["html"]
    assert "Hilo CRM" not in dirs["html"]

    subs = topic_subjects(payload)
    assert subs["directories"]["pending"] == 2 and subs["technical"]["subject"] == tech["subject"]

    combined = build_topic_email(payload, "all")
    assert combined["topic"] == "all" and combined["pending"] == 8 and combined["subject"].startswith("8 cosas")
    assert "2 · Base técnica" in combined["html"] and "3 · Medición" in combined["html"] and "7 · Directorios" in combined["html"]
    assert "3 · Credibilidad" not in combined["html"]  # sin checks de credibilidad en el fixture → no se muestra la sección

    # sin pendientes: asunto “en orden”
    empty = dict(payload)
    empty["items"] = {"technical": [], "content_gap": [], "directory": []}
    empty["sections"] = {**payload["sections"], "ugc": {"items": []}, "progress": {}}
    assert build_topic_email(empty, "technical")["subject"] == "Acme: base técnica en orden"
    assert build_topic_email(empty, "measurement")["subject"] == "Acme: medición en orden"

    from app.dashboard.geo_digest_email import select_topic_mails

    # Al enviar: sin pendientes de valor no se manda ese correo (ni un fallback).
    assert {m["topic"] for m in select_topic_mails(payload, "all")} == {"technical", "measurement", "ugc", "content", "directories"}
    assert select_topic_mails(payload, "ugc")[0]["pending"] == 1
    empty_ugc = dict(payload)
    empty_ugc["sections"] = {**payload["sections"], "ugc": {"items": []}}
    assert select_topic_mails(empty_ugc, "ugc") == []
    assert select_topic_mails(empty, "all") == []
    assert select_topic_mails(empty, "combined") == []

    # Trial: no contenido / UGC / directorios.
    assert {m["topic"] for m in select_topic_mails(payload, "all", paid=False)} == {"technical", "measurement"}
    assert select_topic_mails(payload, "ugc", paid=False) == []
    assert select_topic_mails(payload, "content", paid=False) == []
    assert select_topic_mails(payload, "directories", paid=False) == []


def test_digest_topic_send_order_and_weekdays():
    from datetime import datetime

    from app.dashboard.geo_digest_email import (
        DIGEST_SEND_WEEKDAYS,
        DIGEST_SEND_WEEKDAYS_PREFERRED,
        MAILERLITE_SKIP_DAYS,
        PAID_ONLY_TOPICS,
        TOPICS,
        TRIAL_TOPICS,
    )

    assert TOPICS == (
        "competitors",
        "technical",
        "measurement",
        "credibility",
        "content",
        "ugc",
        "directories",
    )
    assert TRIAL_TOPICS == ("competitors", "technical", "measurement", "credibility")
    assert PAID_ONLY_TOPICS == ("content", "ugc", "directories")
    # 0=lun, 1=mar reservados al análisis semanal.
    assert 0 not in DIGEST_SEND_WEEKDAYS and 1 not in DIGEST_SEND_WEEKDAYS
    assert DIGEST_SEND_WEEKDAYS == (2, 3, 4)
    assert DIGEST_SEND_WEEKDAYS_PREFERRED == (2, 4)
    assert MAILERLITE_SKIP_DAYS == (0, 2, 7)
    assert datetime(2026, 9, 16).weekday() == 2  # mié
    assert datetime(2026, 9, 18).weekday() == 4  # vie


def test_technical_basics_falls_back_to_dataforseo(monkeypatch):
    from app.dashboard import dataforseo_client as dfs
    from app.dashboard import geo_recommendations as gr

    monkeypatch.setattr(gr, "fetch_home_html", lambda url, timeout=15.0: (202, "<html>sgcaptcha</html>"))
    monkeypatch.setattr(gr, "_fetch_url_text", lambda url, timeout=15.0, headers=None: (200, "User-agent: *\nAllow: /"))
    monkeypatch.setattr(
        dfs,
        "fetch_home_html_via_dataforseo",
        lambda url, timeout_s=None: {
            "html": "<html><body><h1>Acme CRM para pymes</h1></body></html>",
            "status_code": 200,
            "error": None,
            "cost_usd": 0.0002,
        },
    )
    out = gr.technical_basics_for_url("https://acme.com", dfs_fallback=True)
    assert out["home_ok"] is True
    assert out["home_source"] == "dataforseo"
    assert out["home_direct_status"] == 202
    assert out["dfs_cost_usd"] == 0.0002

    monkeypatch.setattr(
        dfs,
        "fetch_home_html_via_dataforseo",
        lambda url, timeout_s=None: {"html": "", "status_code": 202, "error": "empty_html", "cost_usd": 0.0},
    )
    failed = gr.technical_basics_for_url("https://acme.com", dfs_fallback=True)
    assert failed["home_ok"] is False
    assert failed["dfs_fallback_error"] == "empty_html"
    assert failed["home_source"] == "failed"


def test_wix_home_200_with_captcha_js_is_ok(monkeypatch):
    from app.dashboard import geo_recommendations as gr

    wix = (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        + ("x" * 400)
        + '["accessibilityBrowserZoom","captcha","clickHandlerRegistrar"]'
        + "</head><body>"
        + ("y" * 30_000)
        + "<h1>Elegí entre varios presupuestos</h1></body></html>"
    )
    monkeypatch.setattr(gr, "fetch_home_html", lambda url, timeout=15.0: (200, wix))
    monkeypatch.setattr(gr, "_fetch_url_text", lambda url, timeout=15.0, headers=None: (200, "User-agent: *\nAllow: /"))
    out = gr.technical_basics_for_url("https://www.arreglatodo.uy", dfs_fallback=True)
    assert out["home_ok"] is True
    assert out["home_status"] == 200
    assert out["home_source"] == "direct"


def test_next_digest_topic_rotates_trial_cycle():
    from app.dashboard.geo_digest_service import next_digest_topic_for_payload

    payload = _payload()
    first = next_digest_topic_for_payload(payload, paid=False, last_topics=[])
    second = next_digest_topic_for_payload(payload, paid=False, last_topics=[first])
    assert first in ("competitors", "technical", "measurement", "credibility")
    assert second in ("competitors", "technical", "measurement", "credibility")
    assert first != second


def test_step_progress_keeps_auto_send_through_done():
    from types import SimpleNamespace

    from app.dashboard.geo_digest_service import _step_progress_payload

    run = SimpleNamespace(step_progress={"step": "queued", "auto_send": True})
    mid = _step_progress_payload(run, "technical")
    assert mid["step"] == "technical"
    assert mid["auto_send"] is True
    run.step_progress = mid
    done = _step_progress_payload(run, "done")
    assert done["step"] == "done"
    assert done["auto_send"] is True
    admin = SimpleNamespace(step_progress={"step": "queued", "auto_send": False})
    assert "auto_send" not in _step_progress_payload(admin, "done")


def test_geo_digest_cron_requires_env_flag(monkeypatch):
    from app.dashboard.geo_digest_cron import geo_digest_cron_enabled, run_geo_digest_cron

    monkeypatch.delenv("GEO_DIGEST_CRON_ENABLED", raising=False)
    assert geo_digest_cron_enabled() is False
    out = run_geo_digest_cron(None, dry_run=True, force_weekday=True)
    assert out["skipped"] is True
    assert out["reason"] == "Set GEO_DIGEST_CRON_ENABLED=1"


def test_geo_digest_cron_dry_run_queues_one_topic_per_brand(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.dashboard import geo_digest_cron as cron

    monkeypatch.setenv("GEO_DIGEST_CRON_ENABLED", "1")
    user = SimpleNamespace(email="ana@acme.com", created_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    brand = SimpleNamespace(id="b1", url="https://acme.com")
    monkeypatch.setattr(cron, "_eligible_owned_brands", lambda db: [(user, brand)])
    monkeypatch.setattr(cron, "_sent_real_digest_today", lambda *a, **k: False)
    monkeypatch.setattr(cron, "users_sent_digest_this_month", lambda *a, **k: set())
    user.id = "u1"
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    out = cron.run_geo_digest_cron(db, dry_run=True, force_weekday=True)
    assert out["skipped"] is False
    assert out["dry_run"] is True
    assert out["queued"] == 1
    assert out["brand_ids"] == ["b1"]

    skipped_mail = cron.run_geo_digest_cron(db, dry_run=True, force_weekday=False, now=datetime(2026, 9, 15, 15, 0, tzinfo=timezone.utc))
    assert skipped_mail["skipped"] is True
    assert skipped_mail["reason"] == "weekday"


def test_geo_digest_cron_enqueues_auto_send(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.dashboard import geo_digest_cron as cron

    monkeypatch.setenv("GEO_DIGEST_CRON_ENABLED", "1")
    cron._batch_running = False
    user = SimpleNamespace(email="ana@acme.com", created_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
    brand = SimpleNamespace(id="b1", url="https://acme.com")
    monkeypatch.setattr(cron, "_eligible_owned_brands", lambda db: [(user, brand)])
    monkeypatch.setattr(cron, "_sent_real_digest_today", lambda *a, **k: False)
    monkeypatch.setattr(cron, "users_sent_digest_this_month", lambda *a, **k: set())
    user.id = "u1"
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    started = {}

    class _Thread:
        def __init__(self, target, args, daemon, name):
            started["target"] = target
            started["args"] = args
            started["name"] = name

        def start(self):
            started["started"] = True

    monkeypatch.setattr(cron.threading, "Thread", _Thread)
    out = cron.run_geo_digest_cron(db, dry_run=False, force_weekday=True)
    assert out["queued"] == 1
    assert "una vez por cliente al mes" in out["note"]
    assert started["started"] is True
    assert started["args"] == (["b1"],)
    assert started["name"] == "geo-digest-cron"
    cron._batch_running = False


def test_digest_cron_sends_one_brand_per_client_each_month():
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app.dashboard import geo_digest_cron as cron

    user = SimpleNamespace(id="u1", email="ana@acme.com", created_at=datetime(2020, 1, 1, tzinfo=timezone.utc), active_brand_id="b2")
    first = SimpleNamespace(id="b1", url="https://a.com")
    active = SimpleNamespace(id="b2", url="https://b.com")
    other = SimpleNamespace(id="u2", email="otro@acme.com", created_at=datetime(2020, 1, 1, tzinfo=timezone.utc), active_brand_id="b3")
    third = SimpleNamespace(id="b3", url="https://c.com")

    original_eligible = cron._eligible_owned_brands
    original_today = cron._sent_real_digest_today
    original_month = cron.users_sent_digest_this_month
    cron._eligible_owned_brands = lambda _db: [(user, first), (user, active), (other, third)]
    cron._sent_real_digest_today = lambda *a, **k: False
    try:
        cron.users_sent_digest_this_month = lambda *a, **k: set()
        pairs, skipped = cron.digest_cron_candidates(None, datetime(2026, 10, 7, 15, 0, tzinfo=timezone.utc))
        assert [(u.email, b.id) for u, b in pairs] == [("ana@acme.com", "b2"), ("otro@acme.com", "b3")]
        assert skipped["already_sent_this_month"] == 1

        cron.users_sent_digest_this_month = lambda *a, **k: {"u1"}
        pairs, skipped = cron.digest_cron_candidates(None, datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc))
        assert [(u.email, b.id) for u, b in pairs] == [("otro@acme.com", "b3")]
        assert skipped["already_sent_this_month"] == 2
    finally:
        cron._eligible_owned_brands = original_eligible
        cron._sent_real_digest_today = original_today
        cron.users_sent_digest_this_month = original_month


def test_run_sent_this_month_ignores_tests():
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from app.dashboard.geo_digest_cron import _month_start_uy, _run_sent_this_month

    month = _month_start_uy(datetime(2026, 10, 8, 12, 0, tzinfo=ZoneInfo("America/Montevideo")))
    test_only = SimpleNamespace(email_sent_at=None, email_log=[{"test": True, "sent_at": "2026-10-02T13:00:00+00:00"}])
    real = SimpleNamespace(email_sent_at=None, email_log=[{"sent_at": "2026-10-02T13:00:00+00:00", "topic": "technical"}])
    last_month = SimpleNamespace(email_sent_at=datetime(2026, 9, 30, 15, 0, tzinfo=ZoneInfo("America/Montevideo")), email_log=[])
    assert _run_sent_this_month(test_only, month) is False
    assert _run_sent_this_month(real, month) is True
    assert _run_sent_this_month(last_month, month) is False


def test_digest_cron_skips_tuesday_and_mailerlite_day():
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from app.dashboard.geo_digest_cron import digest_cron_weekday_ok, mailerlite_collision_today

    uy = ZoneInfo("America/Montevideo")
    wed = datetime(2026, 9, 16, 12, 0, tzinfo=uy)
    tue = datetime(2026, 9, 15, 12, 0, tzinfo=uy)
    fri = datetime(2026, 9, 18, 12, 0, tzinfo=uy)
    assert digest_cron_weekday_ok(wed) is True
    assert digest_cron_weekday_ok(fri) is True
    assert digest_cron_weekday_ok(tue) is False
    user = SimpleNamespace(created_at=datetime(2026, 9, 14, 15, 0, tzinfo=uy))
    assert mailerlite_collision_today(user, wed) is True  # día 2 = Datos
    assert mailerlite_collision_today(user, fri) is False


def test_instant_pages_html_extract():
    from app.dashboard.dataforseo_client import _html_from_instant_pages_meta, _instant_pages_html

    assert "<h1>" in _instant_pages_html({"custom_js_response": "<html><h1>Hola</h1></html>"})
    assert "<h1>" in _instant_pages_html({"custom_js_response": {"html": "<html><h1>Hola</h1></html>"}})
    assert _instant_pages_html({}) == ""
    reconstructed = _html_from_instant_pages_meta(
        {
            "status_code": 200,
            "meta": {
                "title": "ArreglaTodo",
                "description": "Servicios a domicilio",
                "htags": {"h1": ["Elegí entre varios presupuestos"]},
            },
        }
    )
    assert "<h1>Elegí entre varios presupuestos</h1>" in reconstructed
    assert "<title>ArreglaTodo</title>" in reconstructed
    from app.dashboard.geo_digest_email import build_topic_email

    payload = _payload()
    payload["recipient"] = {"is_trial": True, "trial_days_left": 6, "paid": False}
    html = build_topic_email(payload, "technical")["html"]
    text = build_topic_email(payload, "technical")["text"]
    assert "Ver más accionables para mejorar mi GEO" in html
    assert "Te quedan 6 días de prueba." in html
    assert "Si quieres seguir recibiendo estas recomendaciones" in html
    assert "/pagos?reason=geo_digest" in html
    assert "utm_content=cta_pagos" in html
    assert "/accionables-geo" not in html
    assert "Contratar plan" not in html
    assert "Te quedan 6 días de prueba." in text
    # Plan pago: mismo texto de botón, pero a accionables y sin días de trial.
    payload["recipient"] = {"is_trial": False, "trial_days_left": None, "paid": True}
    html_paid = build_topic_email(payload, "technical")["html"]
    assert "Ver más accionables para mejorar mi GEO" in html_paid
    assert "/accionables-geo" in html_paid
    assert "utm_content=cta_technical" in html_paid
    assert "/pagos?reason=geo_digest" not in html_paid
    assert "días de prueba" not in html_paid


def test_recipient_context_only_active_free_trial():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from app.dashboard.geo_digest_service import recipient_context
    from app.plans import PLAN_INICIAL, PLAN_PRUEBA

    now = datetime.now(timezone.utc)
    trial = SimpleNamespace(
        plan=PLAN_PRUEBA,
        email="t@x.com",
        trial_ends_at=now + timedelta(days=6, hours=2),
        created_at=now,
    )
    ctx = recipient_context(trial)
    assert ctx["is_trial"] is True and ctx["paid"] is False
    assert ctx["trial_days_left"] == 7

    paid = SimpleNamespace(plan=PLAN_INICIAL, email="p@x.com", trial_ends_at=None, created_at=now)
    assert recipient_context(paid) == {"is_trial": False, "trial_days_left": None, "paid": True}

    expired = SimpleNamespace(
        plan=PLAN_PRUEBA,
        email="e@x.com",
        trial_ends_at=now - timedelta(hours=1),
        created_at=now - timedelta(days=15),
    )
    assert recipient_context(expired)["is_trial"] is False
    assert recipient_context(None)["paid"] is True
    fake = recipient_context(paid, as_trial=True)
    assert fake == {"is_trial": True, "trial_days_left": 8, "paid": False}


def test_trial_days_remaining_ceil():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from app.plans import PLAN_INICIAL, PLAN_PRUEBA, trial_days_remaining

    now = datetime.now(timezone.utc)
    trial = SimpleNamespace(plan=PLAN_PRUEBA, email="t@x.com", trial_ends_at=now + timedelta(hours=30), created_at=now)
    assert trial_days_remaining(trial) == 2
    trial.trial_ends_at = now - timedelta(hours=1)
    assert trial_days_remaining(trial) == 0
    paid = SimpleNamespace(plan=PLAN_INICIAL, email="p@x.com", trial_ends_at=None, created_at=now)
    assert trial_days_remaining(paid) is None


def test_topic_email_english_subjects():
    from app.dashboard.geo_digest_email import topic_subject

    assert topic_subject("technical", english=True, brand_name="Acme", pending=1) == "There's 1 thing on your site that AI can't see"
    assert topic_subject("directories", english=True, brand_name="Acme", pending=2) == "2 sites ChatGPT cites that Acme isn't on"
    assert topic_subject("content", english=True, brand_name="Acme", pending=0) == "Acme: your key content is covered"
    assert topic_subject("measurement", english=True, brand_name="Acme", pending=2) == "2 accounts still missing to know if Acme is growing in AI"
    assert (
        topic_subject("content", english=True, brand_name="Acme", pending=1, content_keyword="plumber Montevideo")
        == "ChatGPT has no page of yours on “plumber Montevideo”"
    )
    assert (
        topic_subject("competitors", english=True, brand_name="Acme", pending=1, competitor_names=["Semrush"])
        == "Semrush shows up more than Acme in ChatGPT"
    )
    assert (
        topic_subject("competitors", english=False, brand_name="Acme", pending=2, competitor_names=["Semrush", "Otterly.AI"])
        == "Semrush y Otterly.AI aparecen más que Acme en ChatGPT"
    )
    assert (
        topic_subject("competitors", english=False, brand_name="Acme", pending=1, brand_leads=True, competitor_names=["Niche"])
        == "Aunque vas 1º, Niche te gana en este prompt"
    )


def test_topic_email_video_block_is_off(monkeypatch):
    from app.dashboard.geo_digest_email import DIGEST_VIDEO_ENABLED, build_topic_email, youtube_id

    assert DIGEST_VIDEO_ENABLED is False
    assert youtube_id("https://www.youtube.com/watch?v=abc123XYZ_-") == "abc123XYZ_-"
    assert youtube_id("https://youtu.be/abc123XYZ_-?t=5") == "abc123XYZ_-"
    assert youtube_id("https://www.youtube.com/shorts/abc123XYZ_-") == "abc123XYZ_-"
    assert youtube_id("https://vimeo.com/1") == ""

    payload = _payload()
    monkeypatch.setenv("GEO_DIGEST_VIDEO_URL_TECHNICAL", "https://www.youtube.com/watch?v=abc123XYZ_-")
    html = build_topic_email(payload, "technical")["html"]
    assert "Cómo hacerlo, en video" not in html
    assert "Video paso a paso" not in html
    assert "img.youtube.com" not in html
    assert "Ver el video en YouTube" not in html


def test_extended_technical_analyzers():
    from app.dashboard import geo_digest_technical as gt

    html = """<html><head>
      <meta name="robots" content="index, follow, max-snippet:0">
      <link rel="canonical" href="https://other.example/">
      <script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"Acme"}</script>
      </head><body><div id="root"></div>
      <nav><a href="/a">a</a><a href="/b">b</a><a href="https://acme.com/c">c</a><a href="https://x.com/">x</a><a href="mailto:a@b.c">m</a></nav>
      <p data-nosnippet>uno</p><p data-nosnippet>dos</p><p data-nosnippet>tres</p>
      </body></html>"""
    sn = gt.analyze_snippets(html, "noarchive")
    assert sn["max_snippet_zero"] is True and sn["nosnippet"] is False and sn["data_nosnippet_count"] == 3
    assert gt.analyze_snippets("<html></html>", "nosnippet")["nosnippet"] is True

    ix = gt.analyze_indexability(html, "User-agent: *\nDisallow: /\n", "", "https://www.acme.com/")
    assert ix["noindex"] is False and ix["disallow_all"] is True and ix["canonical_other_host"] is True
    ix2 = gt.analyze_indexability(html, "User-agent: Badbot\nDisallow: /\n\nUser-agent: *\nAllow: /", "noindex", "https://www.acme.com/")
    assert ix2["disallow_all"] is False and ix2["noindex"] is True

    links = gt.analyze_internal_links(html, "https://www.acme.com/")
    assert links["internal_unique"] == 3 and links["external_domains"] == 1 and links["has_nav"] is True

    sd = gt.analyze_structured_data(html)
    assert sd["ld_blocks"] == 1 and sd["types"] == ["Organization"]

    ssr = gt.analyze_ssr(html)
    assert ssr["words"] < gt.SSR_WORDS_WARN and ssr["spa_shell"] is True
    rich = "<html><body>" + " ".join(["palabra"] * 300) + "</body></html>"
    assert gt.analyze_ssr(rich)["words"] == 300 and gt.analyze_ssr(rich)["spa_shell"] is False

    sm = "<urlset>" + "".join(f"<loc>https://www.acme.com/p{i}</loc>" for i in range(30)) + "<loc>https://www.acme.com/sub.xml</loc><loc>https://cdn.x.com/a</loc></urlset>"
    urls = gt.sitemap_sample_urls(sm, site_url="https://www.acme.com/", limit=8)
    assert len(urls) == 8 and urls[0] == "https://www.acme.com/p0" and all("acme.com" in u and not u.endswith(".xml") for u in urls)


def test_extended_technical_checks_statuses():
    from app.dashboard import geo_digest_technical as gt

    home = "<html><head><title>Acme</title></head><body>" + " ".join(["texto"] * 300) + "".join(f'<a href="/s{i}">s</a>' for i in range(25)) + "</body></html>"
    sm = "<urlset>" + "".join(f"<loc>https://www.acme.com/p{i}</loc>" for i in range(4)) + "</urlset>"
    statuses = {"https://www.acme.com/": (200, {"x-robots-tag": "all"}), "https://www.acme.com/p1": (404, {}), "https://www.acme.com/p3": (500, {})}
    checks = gt.build_extended_technical_checks(
        site_url="https://www.acme.com/",
        home_status=200,
        home_html=home,
        home_ok=True,
        robots_txt="User-agent: *\nAllow: /",
        sitemap_xml=sm,
        fetch_status_fn=lambda u: statuses.get(u, (200, {})),
    )
    by = {c["id"]: c for c in checks}
    assert [c["id"] for c in checks] == list(gt.EXTENDED_TECHNICAL_ORDER)
    assert by["snippet_directives"]["status"] == "pass"
    assert by["indexability"]["status"] == "pass"
    assert by["http_errors"]["status"] == "fail" and "2 de 4" in by["http_errors"]["summary"] and "/p1 (404)" in by["http_errors"]["summary"]
    assert by["ssr_content"]["status"] == "pass"
    assert by["structured_data"]["status"] == "fail"
    assert by["internal_linking"]["status"] == "pass"

    # sitemap índice → se muestrean los sub-sitemaps
    idx = "<sitemapindex><sitemap><loc>https://www.acme.com/post-sitemap.xml</loc></sitemap><sitemap><loc>https://www.acme.com/page-sitemap.xml</loc></sitemap></sitemapindex>"
    children = {
        "https://www.acme.com/post-sitemap.xml": (200, "<urlset>" + "".join(f"<loc>https://www.acme.com/b{i}</loc>" for i in range(10)) + "</urlset>"),
        "https://www.acme.com/page-sitemap.xml": (200, "<urlset><loc>https://www.acme.com/about</loc></urlset>"),
    }
    seen = []
    checks = gt.build_extended_technical_checks(
        site_url="https://www.acme.com/", home_status=200, home_html=home, home_ok=True, robots_txt="", sitemap_xml=idx,
        fetch_status_fn=lambda u: (seen.append(u), (200, {}))[1], fetch_text_fn=lambda u: children[u],
    )
    by = {c["id"]: c for c in checks}
    assert by["http_errors"]["status"] == "pass" and "5 páginas del sitemap" in by["http_errors"]["summary"]
    assert "https://www.acme.com/about" in seen and "https://www.acme.com/b0" in seen

    # home caída → unknown en los de HTML, fail en http_errors
    checks = gt.build_extended_technical_checks(
        site_url="https://www.acme.com/", home_status=503, home_html="", home_ok=False, robots_txt="", sitemap_xml=sm, fetch_status_fn=lambda u: (503, {})
    )
    by = {c["id"]: c for c in checks}
    assert by["ssr_content"]["status"] == "unknown" and by["http_errors"]["status"] == "fail" and "HTTP 503" in by["http_errors"]["summary"]


def test_technical_order_and_mail_explanations():
    from app.dashboard.geo_digest_email import _TECH_ACTION_ES, _TECH_TITLE_EN, _TECH_WHAT_ES, MEASUREMENT_CHECKS, build_topic_email
    from app.dashboard.geo_digest_technical import EXTENDED_TECHNICAL_ORDER
    from app.dashboard.geo_recommendations import AI_CRAWLERS_THAT_MATTER, TECHNICAL_BASICS_ORDER

    assert "CCBot" in AI_CRAWLERS_THAT_MATTER
    assert set(EXTENDED_TECHNICAL_ORDER) <= set(TECHNICAL_BASICS_ORDER)
    assert TECHNICAL_BASICS_ORDER.index("http_errors") < TECHNICAL_BASICS_ORDER.index("h1_tag") < TECHNICAL_BASICS_ORDER.index("ga4")
    # cada check tiene explicación, título EN y acción
    for cid in TECHNICAL_BASICS_ORDER:
        assert cid in _TECH_WHAT_ES and cid in _TECH_TITLE_EN and cid in _TECH_ACTION_ES, cid
    assert not (set(EXTENDED_TECHNICAL_ORDER) & MEASUREMENT_CHECKS)

    payload = _payload()
    payload["items"]["technical"].append(
        {"id": "t9", "kind": "technical", "item_key": "technical:ssr_content", "title": "Contenido visible en el HTML", "ok": False, "done": False,
         "payload": {"check_id": "ssr_content", "status": "warn", "summary": "~120 palabras en el HTML crudo."}}
    )
    html = build_topic_email(payload, "technical")["html"]
    # pendientes primero (H1, SSR), sitemap OK después
    assert "quién eres y qué haces" in html and "La lista de todas tus páginas" in html
    assert html.find("H1 de la home") < html.find("Sitemap (XML)")
    assert "~120 palabras en el HTML crudo." in html and "Renderiza el contenido clave desde el servidor" in html


def test_credibility_analyzers_and_checks():
    from app.dashboard import geo_digest_credibility as gc

    art_good = """<html><head><title>x</title>
      <script type="application/ld+json">{"@type":"Article","author":{"@type":"Person","name":"Ana Pérez"}}</script>
      <script type="application/ld+json">{"@type":"FAQPage"}</script></head><body>
      <h1>Guía GEO</h1><p>Por Ana Pérez</p><h2>En resumen</h2><p>tres frases</p>
      <nav><a href="#a">A</a><a href="#b">B</a><a href="#c">C</a><a href="#d">D</a></nav>
      <h2 id="a">A</h2><h3>a1</h3><h2 id="b">B</h2><h2>Preguntas frecuentes</h2></body></html>"""
    a = gc.analyze_article("https://www.acme.com/blog/guia-geo", art_good)
    assert a["author"] and a["toc"] and a["tldr"] and a["faq"] and a["headings_ok"] and a["url_ok"]

    art_bad = "<html><body><h1>Uno</h1><h1>Dos</h1><h3>salto</h3><h2></h2><p>texto sin firma</p></body></html>"
    # headings del pie/widgets (fuera de <article>, o tras <footer>) no cuentan como saltos
    art_footer = "<html><body><h1>T</h1><article><h2>A</h2><h3>a</h3><h2>B</h2></article><footer><h6>Servicios</h6></footer></body></html>"
    assert gc.analyze_article("https://www.acme.com/blog/x", art_footer)["headings_ok"] is True
    b = gc.analyze_article("https://www.acme.com/blog/Post_Final?id=3", art_bad)
    assert not b["author"] and not b["toc"] and not b["tldr"] and not b["faq"]
    assert not b["headings_ok"] and "2 H1" in b["heading_problems"] and any("salto" in p for p in b["heading_problems"])
    assert set(b["url_issues"]) >= {"parámetros (?)", "mayúsculas", "guiones bajos"}

    home = '<html><body><a href="/sobre-nosotros">Sobre nosotros</a><a href="/blog/">Blog</a><a href="/legal/privacidad">Política de privacidad</a></body></html>'
    sm = ("<urlset><url><loc>https://www.acme.com/</loc></url><url><loc>https://www.acme.com/blog/</loc></url>"
          "<url><loc>https://www.acme.com/blog/viejo</loc><lastmod>2025-01-01</lastmod></url>"
          "<url><loc>https://www.acme.com/blog/guia-geo</loc><lastmod>2026-09-01</lastmod></url>"
          "<url><loc>https://www.acme.com/blog/Post_Final?id=3</loc><lastmod>2026-08-01</lastmod></url></urlset>")
    assert gc.blog_article_urls(sm, site_url="https://www.acme.com/") == [
        "https://www.acme.com/blog/guia-geo", "https://www.acme.com/blog/Post_Final?id=3", "https://www.acme.com/blog/viejo"]

    pages = {
        "https://www.acme.com/sobre-nosotros": {"status": 200, "html": "x" * 600, "elapsed_s": 0.3, "bytes": 600},
        "https://www.acme.com/legal/privacidad": {"status": 404, "html": "", "elapsed_s": 0.2, "bytes": 0},
        "https://www.acme.com/blog/guia-geo": {"status": 200, "html": art_good, "elapsed_s": 0.8, "bytes": 1000},
        "https://www.acme.com/blog/Post_Final?id=3": {"status": 200, "html": art_bad, "elapsed_s": 2.4, "bytes": 500},
        "https://www.acme.com/blog/viejo": {"status": 200, "html": art_good, "elapsed_s": 1.0, "bytes": 900},
    }
    out = gc.build_credibility_checks(site_url="https://www.acme.com/", home_html=home, home_ok=True, sitemap_xml=sm,
                                      fetch_fn=lambda u: pages.get(u, {"status": 404, "html": "", "elapsed_s": 0.1, "bytes": 0}))
    by = {c["id"]: c for c in out["checks"]}
    assert [c["id"] for c in out["checks"]] == list(gc.CREDIBILITY_ORDER)
    assert by["about_page"]["status"] == "pass" and "enlazada desde la home" in by["about_page"]["summary"]
    assert by["privacy_page"]["status"] == "fail" and "HTTP 404" in by["privacy_page"]["summary"]
    assert by["blog_presence"]["status"] == "pass"
    assert by["blog_authors"]["status"] == "warn" and "1 de 3" in by["blog_authors"]["summary"]
    assert by["blog_headings"]["status"] == "warn" and "2 H1" in by["blog_headings"]["summary"]
    assert by["blog_urls"]["status"] == "warn" and "guiones bajos" in by["blog_urls"]["summary"]
    assert by["blog_speed"]["status"] == "pass" and out["meta"]["articles"] == 3

    # post-sitemap.xml de WordPress: posts en la raíz cuentan como artículos
    idx = "<sitemapindex><sitemap><loc>https://www.acme.com/post-sitemap.xml</loc></sitemap></sitemapindex>"
    child = "<urlset><url><loc>https://www.acme.com/</loc></url><url><loc>https://www.acme.com/como-medir-ia/</loc></url><url><loc>https://www.acme.com/mejores-herramientas/</loc></url></urlset>"
    out3 = gc.build_credibility_checks(
        site_url="https://www.acme.com/", home_html=home, home_ok=True, sitemap_xml=idx,
        fetch_fn=lambda u: {"status": 200, "html": art_good, "elapsed_s": 0.5, "bytes": 800} if u in ("https://www.acme.com/como-medir-ia/", "https://www.acme.com/mejores-herramientas/") else pages.get(u, {"status": 404, "html": "", "elapsed_s": 0.1, "bytes": 0}),
        fetch_text_fn=lambda u: (200, child) if u.endswith("post-sitemap.xml") else (404, ""),
    )
    assert out3["meta"]["article_urls"] == ["https://www.acme.com/como-medir-ia/", "https://www.acme.com/mejores-herramientas/"]

    # sin artículos (ni sitemap ni RSS) → una sola falta de blog (no 7 checks de autor/FAQ)
    out2 = gc.build_credibility_checks(site_url="https://www.acme.com/", home_html=home, home_ok=True, sitemap_xml="<urlset><url><loc>https://www.acme.com/</loc></url></urlset>",
                                       fetch_fn=lambda u: pages.get(u, {"status": 404, "html": "", "elapsed_s": 0.1, "bytes": 0}))
    assert out2["meta"]["articles"] == 0
    assert [c["id"] for c in out2["checks"]] == ["about_page", "privacy_page", "blog_presence"]
    assert out2["checks"][2]["status"] == "fail"
    assert "sitemap ni en el RSS" in out2["checks"][2]["summary"]

    # Sin home: lo que se encuentra queda como bien hecho; el resto es "No data", no un fallo.
    def _fetch_text(url):
        if url.rstrip("/").endswith("/nosotros"):
            return 200, "<html><body>" + ("texto " * 120) + "</body></html>"
        return 0, ""

    out_down = gc.build_credibility_checks(
        site_url="https://www.acme.com/",
        home_html="",
        home_ok=False,
        sitemap_xml="",
        fetch_fn=lambda u: {"status": 0, "html": "", "elapsed_s": 0, "bytes": 0},
        fetch_text_fn=_fetch_text,
    )
    down = {c["id"]: c for c in out_down["checks"]}
    assert set(down) == set(gc.CREDIBILITY_ORDER)
    assert down["about_page"]["status"] == "pass" and "nosotros" in down["about_page"]["summary"]
    assert down["privacy_page"]["status"] == "unknown" and down["privacy_page"]["summary"] == "No data"
    assert down["blog_presence"]["status"] == "unknown" and down["blog_presence"]["summary"] == "No data"
    assert down["blog_authors"]["status"] == "unknown" and down["blog_authors"]["summary"] == "No data"

    # WordPress sin /blog/ en la URL: el RSS de la home descubre los posts
    rss = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>GEO</title><link>https://www.acme.com/es/por-que-aparecer-en-ia/</link></item>
      <item><title>E-E-A-T</title><link>https://www.acme.com/es/contenido-ia/</link></item>
      <item><title>comments</title><link>https://www.acme.com/es/contenido-ia/feed/</link></item>
    </channel></rss>"""
    home_rss = home + '<link rel="alternate" type="application/rss+xml" href="https://www.acme.com/es/feed/" />'
    pages_rss = {
        **pages,
        "https://www.acme.com/es/feed/": {"status": 200, "html": rss, "elapsed_s": 0.1, "bytes": 400},
        "https://www.acme.com/es/por-que-aparecer-en-ia/": {"status": 200, "html": art_good, "elapsed_s": 0.4, "bytes": 800},
        "https://www.acme.com/es/contenido-ia/": {"status": 200, "html": art_good, "elapsed_s": 0.4, "bytes": 800},
    }
    out_rss = gc.build_credibility_checks(
        site_url="https://www.acme.com/", home_html=home_rss, home_ok=True,
        sitemap_xml="<urlset><url><loc>https://www.acme.com/</loc></url></urlset>",
        fetch_fn=lambda u: pages_rss.get(u, {"status": 404, "html": "", "elapsed_s": 0.1, "bytes": 0}),
    )
    assert out_rss["meta"]["article_urls"] == [
        "https://www.acme.com/es/por-que-aparecer-en-ia/",
        "https://www.acme.com/es/contenido-ia/",
    ]
    assert {c["id"] for c in out_rss["checks"]} == set(gc.CREDIBILITY_ORDER)
    assert gc.feed_urls_from_home(home_rss, site_url="https://www.acme.com/") == ["https://www.acme.com/es/feed/"]
    assert gc.article_urls_from_rss(rss, site_url="https://www.acme.com/") == [
        "https://www.acme.com/es/por-que-aparecer-en-ia/",
        "https://www.acme.com/es/contenido-ia/",
    ]


def test_credibility_topic_email():
    from app.dashboard.geo_digest_email import CREDIBILITY_CHECKS, _TECH_ACTION_ES, _TECH_TITLE_EN, _TECH_WHAT_ES, build_topic_email, topic_subject
    from app.dashboard.geo_digest_credibility import CREDIBILITY_ORDER
    from app.dashboard.geo_recommendations import TECHNICAL_BASICS_ORDER

    assert set(CREDIBILITY_ORDER) == CREDIBILITY_CHECKS <= set(TECHNICAL_BASICS_ORDER)
    for cid in CREDIBILITY_ORDER:
        assert cid in _TECH_WHAT_ES and cid in _TECH_TITLE_EN and cid in _TECH_ACTION_ES, cid

    payload = _payload()
    payload["sections"]["credibility"] = {"meta": {"articles": 3}}
    payload["items"]["technical"] += [
        {"id": "c1", "kind": "technical", "item_key": "technical:about_page", "title": "Página “Sobre nosotros”", "ok": True, "done": False, "payload": {"check_id": "about_page", "status": "pass", "summary": "Encontrada: /nosotros."}},
        {"id": "c2", "kind": "technical", "item_key": "technical:blog_authors", "title": "Autor visible", "ok": False, "done": False, "payload": {"check_id": "blog_authors", "status": "fail", "summary": "3 de 3 artículos no muestran autor."}},
        {"id": "c3", "kind": "technical", "item_key": "technical:blog_tldr", "title": "TL;DR", "ok": False, "done": False, "payload": {"check_id": "blog_tldr", "status": "warn", "summary": "1 de 3 artículos no tienen resumen al inicio."}},
    ]
    m = build_topic_email(payload, "credibility")
    assert m["pending"] == 2 and m["subject"] == "A ChatGPT le faltan 2 señales para confiar en Acme"
    assert "Credibilidad de Acme y su blog" in m["html"] and "3 artículo(s) recientes" in m["html"]
    # sin “Visibilidad en IA” ni intro genérica en ningún mail
    for t in ("technical", "measurement", "credibility", "ugc", "content", "directories", "all"):
        h = build_topic_email(payload, t)["html"]
        assert "Visibilidad en IA" not in h and "señales básicas. Abajo el detalle" not in h and "Las IAs ya citan estos" not in h
    assert "Autor visible en los artículos" in m["html"] and "Completa la ficha del autor" in m["html"]
    assert "1 de 3 artículos no tienen resumen" in m["html"]
    assert "Sobre nosotros" in m["html"]  # OK también: primero lo pendiente, después lo revisado
    assert "Encontrada: /nosotros." in m["html"]
    assert "Lo que CreceRank revisó y está bien" in m["html"]
    assert m["html"].find("Autor visible") < m["html"].find("Sobre nosotros")
    assert "Sitemap (XML)" not in m["html"] and "Medir las visitas del sitio" not in m["html"]
    # los checks de credibilidad no contaminan el mail técnico
    assert "Sobre nosotros" not in build_topic_email(payload, "technical")["html"]
    assert topic_subject("credibility", english=True, brand_name="Acme", pending=0) == "Acme: credibility in place"

    # título nuevo de medición y justificación en 2 párrafos
    meas = build_topic_email(payload, "measurement")["html"]
    assert "Mejorar las mediciones de Acme" in meas
    assert meas.count("Lo que no se mide, no se puede mejorar") >= 1 and '<p style="margin:8px 0 0 0;">La medición de visitas (conectada a CreceRank)' in meas


def test_content_brand_relevance_and_current_year():
    from datetime import date

    from app.dashboard import geo_digest_content as gc

    class K:
        def __init__(self, k):
            self.keyword = k

    class P:
        def __init__(self, t, deleted=None):
            self.text, self.deleted_at = t, deleted

    class B:
        keywords = [K("herramienta geo"), K("visibilidad en ia")]
        analysis_prompts = [P("¿Qué herramientas GEO recomiendas para medir visibilidad en ChatGPT?"), P("prompt borrado sobre recetas", deleted="x")]

    core = gc.brand_core_tokens(B(), brand_names=["Crecerank"])
    assert "herram" in core and "visibi" in core and "recet" not in core and "crecer" not in core
    assert gc.brand_relevance("mejores herramientas geo", core) >= 1
    assert gc.brand_relevance("marketing digital", core) == 0

    y = date.today().year
    assert gc.fix_headline_year("Guía SEO para IA: completa para el 2023", y) == f"Guía SEO para IA: completa para el {y}"
    assert gc.fix_headline_year(f"Tendencias {y + 1}", y) == f"Tendencias {y + 1}"  # años futuros se respetan
    assert gc.fix_headline_year("Sin año", y) == "Sin año"


def test_content_rows_sorted_by_brand_tier_then_status():
    from app.dashboard import geo_digest_content as gc

    rows = [
        {"keyword": "marketing digital", "keyword_source": gc.KEYWORD_SOURCE_OPENAI, "brand_relevance": 0, "status": gc.STATUS_GAP, "volume": 5000},
        {"keyword": "herramienta geo", "keyword_source": gc.KEYWORD_SOURCE_SETUP, "brand_relevance": 1, "status": gc.STATUS_WEAK, "volume": 50},
        {"keyword": "medir visibilidad ia", "keyword_source": gc.KEYWORD_SOURCE_DFS, "brand_relevance": 2, "status": gc.STATUS_GAP, "volume": 100},
    ]
    order = {gc.STATUS_GAP: 0, gc.STATUS_WEAK: 1, gc.STATUS_COVERED: 2}

    def _tier(r):
        return 2 if r["keyword_source"] == gc.KEYWORD_SOURCE_SETUP else (1 if r["brand_relevance"] > 0 else 0)

    rows.sort(key=lambda r: (-_tier(r), order[r["status"]], -(r.get("volume") or 0)))
    assert [r["keyword"] for r in rows] == ["herramienta geo", "medir visibilidad ia", "marketing digital"]


# ---------------------------------------------------------------------------
# Competidores
# ---------------------------------------------------------------------------


def test_pick_competitors_above_brand_with_domain():
    from app.dashboard import geo_digest_competitors as gc

    comps = [
        {"name": "Peec AI", "visibility_pct": 75.0, "avg_position": 2.6},  # sin dominio → se salta
        {"name": "Semrush", "domain": "semrush.com", "visibility_pct": 66.7, "avg_position": 4.1},
        {"name": "Otterly.AI", "domain": "www.otterly.ai", "visibility_pct": 58.3, "avg_position": 2.4},
        {"name": "Profound", "domain": "frictionai.co", "visibility_pct": 50.0, "avg_position": 1.8},  # igual → no
        {"name": "Acme", "domain": "acme.com", "visibility_pct": 90.0, "is_own_brand": True},
        {"name": "HubSpot", "domain": "hubspot.com", "visibility_pct": 33.3},
    ]
    chosen, skipped = gc.pick_competitors(comps, brand_visibility=50.0, brand_domain="https://www.acme.com")
    assert [c["domain"] for c in chosen] == ["semrush.com", "otterly.ai"]
    assert skipped == ["Peec AI"]
    closest, _ = gc.pick_competitors(comps, brand_visibility=80.0, brand_domain="acme.com")
    assert [c["domain"] for c in closest] == ["semrush.com", "otterly.ai"]


def test_social_platforms_from_html_ignores_share_links():
    from app.dashboard import geo_digest_competitors as gc

    html = """
    <a href="https://www.instagram.com/crecerank/">IG</a>
    <a href="https://www.linkedin.com/company/crecerank">LI</a>
    <a href="https://twitter.com/intent/tweet?text=x">share</a>
    <a href="https://www.facebook.com/sharer/sharer.php?u=x">share</a>
    <a href="https://youtube.com/">home yt</a>
    <a href="https://crecerank.com/blog">own</a>
    """
    assert gc.social_platforms_from_html(html, own_host="crecerank.com") == ["Instagram", "LinkedIn"]


def test_compare_builds_reasons_sorted_by_impact_with_copy():
    from app.dashboard import geo_digest_competitors as gc

    brand = {"metrics": {"domain_rating": 23, "referring_domains": 120, "backlinks": 800, "organic_traffic": 300, "organic_keywords": 150, "pages": 60, "technical_ok": 12, "technical_total": 15, "social_platforms": 3, "pagespeed": 55}, "technical_fail": ["structured_data", "h1_tag"], "social": ["Instagram", "LinkedIn", "YouTube"]}
    comp = {"metrics": {"domain_rating": 92, "referring_domains": 250000, "backlinks": 9000000, "organic_traffic": 5000000, "organic_keywords": 900000, "pages": 4000, "technical_ok": 14, "technical_total": 15, "social_platforms": 4, "pagespeed": 58}, "technical_pass": ["structured_data", "sitemap"], "social": ["Instagram", "LinkedIn", "YouTube", "TikTok"]}
    reasons = gc.compare(brand, comp, english=False, comp_name="Semrush", brand_name="Acme")
    metrics = [r["metric"] for r in reasons]
    assert metrics[0] == "domain_rating" and "pagespeed" not in metrics  # 58 vs 55: sin margen
    assert "technical_ok" in metrics and next(r for r in reasons if r["metric"] == "technical_ok")["checks"] == ["structured_data"]
    social = next(r for r in reasons if r["metric"] == "social_platforms")
    assert social["platforms"] == ["TikTok"] and "TikTok" in social["text"]
    dr = reasons[0]
    assert dr["text"] == "Autoridad de dominio: Semrush tiene DR 92/100 y tú 23/100." and dr["tip"]
    assert all(r["text"] and r["tip"] for r in reasons)
    # Sin datos → sin razones; misma métrica en inglés
    assert gc.compare({"metrics": {}}, {"metrics": {}}, english=True, comp_name="X", brand_name="Y") == []


def test_build_competitor_comparison_with_stub_profiles():
    from app.dashboard import geo_digest_competitors as gc

    calls = []

    def _profile(domain, *, country_iso, known_dr=None, tech=None, sitemap_count=None, **_kw):
        calls.append((domain, known_dr, tech is not None, sitemap_count))
        big = domain != "acme.com"
        return {
            "domain": domain,
            "url": f"https://{domain}",
            "metrics": {"domain_rating": known_dr if known_dr is not None else (80 if big else 20), "referring_domains": 5000 if big else 100, "pages": 900 if big else 40, "technical_ok": 13 if big else 11, "technical_total": 15},
            "technical_pass": ["structured_data"] if big else [],
            "technical_fail": [] if big else ["structured_data"],
            "social": ["LinkedIn"],
            "cost": {"dfseo_usd": 0.03, "ahrefs_units": 0.0},
            "errors": [],
        }

    out = gc.build_competitor_comparison(
        brand_name="Acme",
        brand_domain="acme.com",
        brand_url="https://www.acme.com",
        brand_visibility=50.0,
        brand_avg_position=3.0,
        brand_dr=23.0,
        brand_tech={"checks": []},
        brand_sitemap_count=40,
        competitors=[
            {"name": "Semrush", "domain": "semrush.com", "visibility_pct": 66.7, "domain_rating": 92.0},
            {"name": "Otterly.AI", "domain": "otterly.ai", "visibility_pct": 58.3},
            {"name": "Peec AI", "visibility_pct": 75.0},
        ],
        country_iso="ES",
        english=False,
        profile=_profile,
    )
    assert [i["name"] for i in out["items"]] == ["Semrush", "Otterly.AI"]
    assert calls[0] == ("acme.com", 23.0, True, 40)  # la marca reutiliza tech + sitemap + DR conocidos
    assert {c[0] for c in calls[1:]} == {"semrush.com", "otterly.ai"}
    sem = out["items"][0]
    assert sem["metrics"]["domain_rating"] == 92.0 and sem["reasons"][0]["metric"] == "domain_rating"
    assert any(r["metric"] == "technical_ok" for r in sem["reasons"])
    assert round(out["cost"]["dfseo_usd"], 2) == 0.09 and out["meta"]["skipped_no_domain"] == ["Peec AI"]
    assert out["warnings"] and "Peec AI" in out["warnings"][0]
    assert out["brand"]["name"] == "Acme" and out["brand"]["metrics"]["domain_rating"] == 23.0


def test_pick_competitors_prefers_prompt_winners_when_brand_leads():
    from app.dashboard import geo_digest_competitors as gc

    comps = [
        {"name": "Big", "domain": "big.com", "visibility_pct": 40.0},
        {"name": "Niche", "domain": "niche.com", "visibility_pct": 20.0},
        {"name": "Tiny", "domain": "tiny.com", "visibility_pct": 10.0},
    ]
    by_prompt = {
        "p1": [{"name": "Niche", "domain": "niche.com", "visibility_pct": 80.0}],
        "p2": [{"name": "Niche", "domain": "niche.com", "visibility_pct": 70.0}],
    }
    brand_by = {"p1": 10.0, "p2": 20.0, "p3": 90.0}
    chosen, _ = gc.pick_competitors(
        comps,
        brand_visibility=90.0,
        brand_domain="acme.com",
        competitors_by_prompt=by_prompt,
        brand_visibility_by_prompt=brand_by,
    )
    assert [c["domain"] for c in chosen] == ["niche.com", "big.com"]


def test_prompt_wins_become_email_reasons():
    from app.dashboard import geo_digest_competitors as gc
    from app.dashboard.geo_digest_email import build_topic_email

    wins = gc.prompt_wins_for_competitor(
        {"name": "Niche", "domain": "niche.com"},
        competitors_by_prompt={"p1": [{"name": "Niche", "domain": "www.niche.com", "visibility_pct": 80.0}]},
        brand_visibility_by_prompt={"p1": 20.0},
        prompt_labels={"p1": "mejor plomero en Montevideo"},
    )
    assert len(wins) == 1 and wins[0]["prompt"].startswith("mejor plomero")
    reason = gc.prompt_win_reason(wins[0], english=False, comp_name="Niche", brand_name="Acme")
    assert "mejor plomero" in reason["text"] and reason["metric"] == "ai_prompts"

    def _profile(domain, **_kw):
        return {
            "domain": domain,
            "url": f"https://{domain}",
            "metrics": {"domain_rating": 40, "referring_domains": 80, "pages": 30, "technical_ok": 10, "technical_total": 15},
            "technical_pass": [],
            "technical_fail": [],
            "social": [],
            "cost": {"dfseo_usd": 0.0, "ahrefs_units": 0.0},
            "errors": [],
        }

    out = gc.build_competitor_comparison(
        brand_name="Acme",
        brand_domain="acme.com",
        brand_url="https://acme.com",
        brand_visibility=90.0,
        brand_avg_position=1.2,
        brand_dr=50.0,
        brand_tech={"checks": []},
        brand_sitemap_count=40,
        competitors=[{"name": "Niche", "domain": "niche.com", "visibility_pct": 20.0, "domain_rating": 40.0}],
        country_iso="UY",
        english=False,
        profile=_profile,
        competitors_by_prompt={"p1": [{"name": "Niche", "domain": "niche.com", "visibility_pct": 80.0}]},
        brand_visibility_by_prompt={"p1": 20.0},
        prompt_labels={"p1": "mejor plomero en Montevideo"},
    )
    assert out["meta"]["brand_leads"] is True
    assert out["items"][0]["ranks_above"] is False
    assert out["items"][0]["reasons"][0]["metric"] == "ai_prompts"

    payload = _payload()
    payload["items"]["competitor"] = [
        {
            "kind": "competitor",
            "item_key": "competitor:niche.com",
            "title": "Niche",
            "ok": False,
            "done": False,
            "dismissed": False,
            "include_in_email": True,
            "payload": out["items"][0],
        }
    ]
    payload["sections"]["competitors"] = {"brand": out["brand"], "meta": out["meta"]}
    payload["visibility_pct"] = 90.0
    mail = build_topic_email(payload, "competitors")
    assert mail["pending"] == 1
    assert "vas 1º" in mail["subject"] and "Niche" in mail["subject"]
    assert "mejor plomero" in mail["html"]
    assert "En el conjunto de prompts" in mail["html"]


def test_competitors_topic_email_and_subjects():
    from app.dashboard.geo_digest_email import build_topic_email

    payload = _payload()
    payload["items"]["competitor"] = [
        {
            "kind": "competitor",
            "item_key": "competitor:semrush.com",
            "title": "Semrush",
            "ok": False,
            "done": False,
            "dismissed": False,
            "include_in_email": True,
            "payload": {
                "name": "Semrush",
                "domain": "semrush.com",
                "visibility_pct": 66.7,
                "metrics": {"domain_rating": 92, "referring_domains": 250000, "pages": 4000},
                "reasons": [{"metric": "domain_rating", "text": "Autoridad de dominio: Semrush tiene DR 92/100 y tú 23/100.", "tip": "Consigue enlaces."}],
            },
        }
    ]
    payload["sections"]["competitors"] = {"brand": {"name": "Acme", "metrics": {"domain_rating": 23, "referring_domains": 120, "pages": 60}}, "meta": {}}
    m = build_topic_email(payload, "competitors")
    assert m["subject"] == "Semrush aparece más que Acme en ChatGPT" and m["pending"] == 1
    assert "Quién aparece arriba de Acme en la IA" in m["html"]
    assert "nombran a Semrush más veces que a Acme" in m["html"]
    assert "Semrush aparece en el 67% de las respuestas; Acme, en el 12%." in m["text"]
    assert "DR 92/100" in m["html"]
    assert "Qué hacer" not in m["html"] and "Qué hacer" not in m["text"]
    assert "DataForSEO" not in m["html"] and "Lighthouse" not in m["html"]
    assert "Consigue enlaces." not in m["text"]
    assert "Autoridad (DR): Acme: 23/100 | Semrush: 92/100" in m["text"]
    assert "Backlinks" not in m["text"]  # filas sin datos no se muestran
    assert "Visibilidad en IA" not in m["html"]
    # El combinado incluye la sección; sin competidores el mail dice que nadie te supera.
    assert "Competidores que aparecen arriba" in build_topic_email(payload, "all")["html"]
    payload["items"]["competitor"] = []
    none = build_topic_email(payload, "competitors")
    assert none["subject"] == "Acme: ningún competidor te supera en la IA esta semana" and "ningún competidor" in none["html"]


def test_for_user_payload_strips_email_and_keeps_five_sections():
    from app.dashboard.geo_digest_service import for_user_payload

    payload = {
        "id": "r1",
        "status": "done",
        "email_subject": "Asunto",
        "email_to": "a@b.com",
        "email_sent_at": "2026-01-01T00:00:00Z",
        "email_test_sent_at": None,
        "email_log": [{"to": "a@b.com"}],
        "email_subjects": {"technical": {"subject": "x"}},
        "cost_summary": {"dfseo_usd": 0.2},
        "recipient": {"is_trial": True},
        "sections": {"ugc": {"items": [{"title": "Hilo"}]}, "email_subjects": {"technical": {}}},
        "items": {
            "technical": [{"id": "t1", "title": "GA4", "include_in_email": True}],
            "content_gap": [{"id": "c1", "include_in_email": False}],
            "directory": [],
            "competitor": [],
        },
        "summary": {"technical_ok": 1, "ugc_pending": 1},
    }
    out = for_user_payload(payload)
    assert out["id"] == "r1"
    assert out["summary"]["ugc_pending"] == 1
    assert out["sections"]["ugc"]["items"][0]["title"] == "Hilo"
    assert "email_subject" not in out
    assert "email_subjects" not in out
    assert "email_to" not in out
    assert "email_log" not in out
    assert "recipient" not in out
    assert "cost_summary" not in out
    assert "email_subjects" not in out["sections"]
    assert "include_in_email" not in out["items"]["technical"][0]
    assert for_user_payload(None) is None


def test_ugc_rows_from_social_citations_ignore_the_brand_site(monkeypatch):
    from app.dashboard.geo_digest_service import ugc_rows_from_citation_sources

    monkeypatch.setattr(
        "app.dashboard.content_plan_reddit_serp._reddit_thread_meta",
        lambda url: {"title": "Mejores herramientas", "author": "alice"},
    )
    rows = ugc_rows_from_citation_sources(
        [
            {"url": "https://www.reddit.com/r/seo/comments/abc123/mejores_herramientas/", "title": "Mejores herramientas", "citation_count": 4, "providers": ["openai"]},
            {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "Video GEO", "citation_count": 2, "providers": ["gemini"]},
            {"url": "https://acme.com/", "title": "Home de la marca", "citation_count": 9},
            {"url": "https://www.hubspot.com/company/acme", "title": "HubSpot", "citation_count": 3},
            {"url": "https://www.reddit.com/r/seo/", "title": "r/seo", "url_category": "ugc", "citation_count": 2},
        ]
    )
    urls = [r["url"] for r in rows]
    assert any("reddit.com" in u for u in urls)
    assert any(u.rstrip("/").endswith("/r/seo") for u in urls)
    assert any("youtube.com" in u for u in urls)
    assert all("acme.com" not in u and "hubspot.com" not in u for u in urls)
    assert rows[0]["why_it_matters"]
    assert all(not r["suggested_comment"] for r in rows)


def test_ugc_rows_skip_archived_or_removed_reddit_threads(monkeypatch):
    from app.dashboard.geo_digest_service import ugc_rows_from_citation_sources

    def meta(url):
        if "archivado" in url:
            return {"title": "Hilo viejo", "author": "alice", "archived": True}
        if "borrado" in url:
            return {"title": "[removed]", "author": "[deleted]", "selftext": "[removed]"}
        return {"title": "Hilo abierto", "author": "alice"}

    monkeypatch.setattr("app.dashboard.content_plan_reddit_serp._reddit_thread_meta", meta)
    rows = ugc_rows_from_citation_sources(
        [
            {"url": "https://www.reddit.com/r/seo/comments/archivado/hilo_viejo/", "title": "Hilo viejo", "citation_count": 8},
            {"url": "https://www.reddit.com/r/seo/comments/borrado/hilo_borrado/", "title": "[removed]", "citation_count": 6},
            {"url": "https://www.reddit.com/r/seo/comments/abierto1/hilo_abierto/", "title": "Hilo abierto", "citation_count": 3},
            {"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "Video", "citation_count": 1},
        ]
    )
    urls = [r["url"] for r in rows]
    assert any("abierto1" in u for u in urls)
    assert all("archivado" not in u and "borrado" not in u for u in urls)


def test_pick_digest_ugc_items_round_robins_two_or_three_channels():
    from app.dashboard.geo_digest_service import pick_digest_ugc_items

    rows = []
    for i in range(8):
        rows.append({"channel": "reddit", "url": f"https://reddit.com/{i}", "relevance_score": 90 - i})
    for i in range(5):
        rows.append({"channel": "youtube", "url": f"https://youtube.com/{i}", "relevance_score": 70 - i})
    for i in range(4):
        rows.append({"channel": "linkedin", "url": f"https://linkedin.com/{i}", "relevance_score": 50 - i})
    for i in range(3):
        rows.append({"channel": "instagram", "url": f"https://instagram.com/{i}", "relevance_score": 20 - i})
    picked = pick_digest_ugc_items(rows, limit=6, max_channels=3)
    assert len(picked) == 6
    channels = [r["channel"] for r in picked]
    unique = set(channels)
    assert unique <= {"reddit", "youtube", "linkedin"}
    assert 2 <= len(unique) <= 3
    assert channels.count("reddit") >= 2
    assert "instagram" not in unique


def test_pick_digest_ugc_items_fills_from_one_channel():
    from app.dashboard.geo_digest_service import pick_digest_ugc_items

    rows = [{"channel": "reddit", "url": f"https://reddit.com/{i}", "relevance_score": 10 - i} for i in range(10)]
    picked = pick_digest_ugc_items(rows, limit=6, max_channels=3)
    assert len(picked) == 6
    assert {r["channel"] for r in picked} == {"reddit"}


def test_pick_digest_ugc_items_keeps_other_channels_when_reddit_dominates():
    from app.dashboard.geo_digest_service import pick_digest_ugc_items

    rows = [{"channel": "reddit", "url": f"https://reddit.com/{i}", "relevance_score": 90 - i} for i in range(40)]
    rows.append({"channel": "youtube", "url": "https://youtube.com/1", "relevance_score": 5})
    rows.append({"channel": "linkedin", "url": "https://linkedin.com/1", "relevance_score": 4})
    picked = pick_digest_ugc_items(rows, limit=6, max_channels=3)
    assert {r["channel"] for r in picked} == {"reddit", "youtube", "linkedin"}


def test_pick_digest_ugc_items_spreads_reddit_subreddits_when_only_reddit():
    from app.dashboard.geo_digest_service import pick_digest_ugc_items

    rows = []
    for sub in ("seo", "marketing", "geo", "saas"):
        for i in range(4):
            rows.append(
                {
                    "channel": "reddit",
                    "url": f"https://www.reddit.com/r/{sub}/comments/{i}",
                    "relevance_score": 80 - i,
                }
            )
    picked = pick_digest_ugc_items(rows, limit=6, max_channels=3)
    assert len(picked) == 6
    subs = {re.search(r"/r/([^/]+)", r["url"]).group(1) for r in picked}
    assert 2 <= len(subs) <= 3

