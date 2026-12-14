"""Accionables de contenido: Jev solo cuando el texto ya está y la respuesta es clara."""
from __future__ import annotations

from app.dashboard import geo_jev_checks as jev
from app.dashboard import jev_client


_HOME = "<html><body>" + ("CreceRank ayuda a marcas a medir si la IA las recomienda. " * 30) + "</body></html>"
_PRICING = "<html><body>" + ("Plan Inicial US$49 al mes, 20 prompts y 5 motores. " * 20) + "</body></html>"


def _answers(**nouls):
    return {"answers": {key: {"type": "noul", "noul": value} for key, value in nouls.items()}}


def test_finds_same_site_pricing_link_and_skips_external():
    html = """
    <a href="https://otro.com/precios">Precios</a>
    <a href="/blog/nota">Nota</a>
    <a href="/precios?plan=inicial">Ver planes</a>
    """
    assert jev.find_pricing_page_url(html, "https://crecerank.com") == "https://crecerank.com/precios"


def test_finds_pricing_by_link_label_when_path_is_generic():
    html = '<a href="/es/comercial">Precios</a>'
    assert jev.find_pricing_page_url(html, "https://crecerank.com") == "https://crecerank.com/es/comercial"


def test_short_home_does_not_call_jev(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("no debía llamar a Jev")

    monkeypatch.setattr(jev_client, "system_one", boom)
    monkeypatch.setattr(jev_client, "configured", lambda: True)
    assert jev.build_jev_geo_checks(home_url="https://acme.com", home_html="<p>hola</p>") == []


def test_missing_key_does_not_call_jev(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("no debía llamar a Jev")

    monkeypatch.setattr(jev_client, "system_one", boom)
    monkeypatch.setattr(jev_client, "configured", lambda: False)
    assert jev.build_jev_geo_checks(home_url="https://acme.com", home_html=_HOME, pricing_html=_PRICING) == []


def test_clear_conflict_and_clear_pages_become_checks(monkeypatch):
    monkeypatch.setattr(jev_client, "configured", lambda: True)
    monkeypatch.setattr(
        jev_client,
        "system_one",
        lambda *_a, **_k: _answers(pricing_conflict=0.91, unattributed_proof=0.04, direct_answer=0.95),
    )
    rows = {
        c["id"]: c
        for c in jev.build_jev_geo_checks(
            home_url="https://acme.com",
            home_html=_HOME,
            pricing_url="https://acme.com/precios",
            pricing_html=_PRICING,
        )
    }
    assert rows["pricing_consistency"]["status"] == "fail"
    assert "precios" in rows["pricing_consistency"]["detail"]
    assert rows["homepage_proof"]["status"] == "pass"
    assert rows["homepage_direct_answer"]["status"] == "pass"
    assert all(c["category"] == "content" for c in rows.values())


def test_unsure_answers_are_omitted(monkeypatch):
    monkeypatch.setattr(jev_client, "configured", lambda: True)
    monkeypatch.setattr(
        jev_client,
        "system_one",
        lambda *_a, **_k: _answers(pricing_conflict=0.5, unattributed_proof=0.48, direct_answer=0.55),
    )
    assert (
        jev.build_jev_geo_checks(
            home_url="https://acme.com",
            home_html=_HOME,
            pricing_url="https://acme.com/precios",
            pricing_html=_PRICING,
        )
        == []
    )


def test_missing_direct_answer_fails_and_empty_proof_fails(monkeypatch):
    monkeypatch.setattr(jev_client, "configured", lambda: True)
    monkeypatch.setattr(
        jev_client,
        "system_one",
        lambda *_a, **_k: _answers(unattributed_proof=0.88, direct_answer=0.1),
    )
    rows = {
        c["id"]: c["status"]
        for c in jev.build_jev_geo_checks(home_url="https://acme.com", home_html=_HOME, pricing_html="")
    }
    assert "pricing_consistency" not in rows
    assert rows["homepage_proof"] == "fail"
    assert rows["homepage_direct_answer"] == "fail"


def test_jev_error_returns_no_checks(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("timeout")

    monkeypatch.setattr(jev_client, "configured", lambda: True)
    monkeypatch.setattr(jev_client, "system_one", boom)
    assert jev.build_jev_geo_checks(home_url="https://acme.com", home_html=_HOME, pricing_html=_PRICING) == []


def test_pricing_fetch_stops_at_two_and_keeps_the_first_readable():
    calls = []

    def fetch(url):
        calls.append(url)
        if url.endswith("/precios"):
            return 200, "x" * 500
        return 404, ""

    url, html = jev.first_readable_pricing(
        ["https://acme.com/planes", "https://acme.com/precios", "https://acme.com/pricing"],
        fetch,
    )
    assert calls == ["https://acme.com/planes", "https://acme.com/precios"]
    assert url.endswith("/precios")
    assert len(html) == 500
