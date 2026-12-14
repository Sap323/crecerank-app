"""Dominio desnudo en la prosa: el literal no cuenta, Jev dice si es la marca."""
from __future__ import annotations

from types import SimpleNamespace

from app.dashboard.analytics import (
    _literal_brand_appears_in_text,
    ambiguous_brand_candidates,
    bare_domain_name_candidates,
    get_brand_mention_and_position_batch,
    linked_brand_name_candidates,
)
from app.dashboard.brand_mention_jev import (
    clear_brand_mention_jev_cache,
    jev_brand_named,
    mention_view,
    mention_views_for_responses,
)
from app.dashboard import jev_client


_TEXT = (
    "1. Empresas Especializadas en Pádel (Soluciones Llave en Mano)\n"
    "• piranhapadelcompany.com (Valencia / Cobertura Nacional): Es una de "
    "las empresas referentes en España en este sector."
)
_VARIATIONS = ["piranhapadelcompany", "Piranha Padel Company", "piranhapadelcompany.com"]


def setup_function() -> None:
    clear_brand_mention_jev_cache()


def test_prose_domain_is_candidate_cited_url_is_not() -> None:
    found = bare_domain_name_candidates(_TEXT, _VARIATIONS)
    assert "piranhapadelcompany.com" in found
    assert "piranhapadelcompany" in found
    assert "Piranha Padel Company" not in found
    assert _literal_brand_appears_in_text(_TEXT, _VARIATIONS) is False

    cited = "Ver [ficha](https://piranhapadelcompany.com/ruido). Recomendamos Inerco."
    assert bare_domain_name_candidates(cited, _VARIATIONS) == []
    bare = "Más datos en https://piranhapadelcompany.com/ruido y en la web de Inerco."
    assert bare_domain_name_candidates(bare, _VARIATIONS) == []


def test_written_name_is_literal_not_a_jev_case() -> None:
    text = "Recomiendo Piranha Padel Company en Valencia."
    assert bare_domain_name_candidates(text, _VARIATIONS) == []
    assert _literal_brand_appears_in_text(text, _VARIATIONS) is True


def _patch_jev(monkeypatch, noul: float, calls: list) -> None:
    monkeypatch.setattr(jev_client, "configured", lambda: True)

    def system_one(state, questions, timeout=None):
        calls.append(state)
        assert "VARIANTES DE LA MARCA" in state
        assert questions["brand_named"]["type"] == "noul"
        return {"answers": {"brand_named": {"type": "noul", "noul": noul}}}

    monkeypatch.setattr(jev_client, "system_one", system_one)


def test_jev_yes_counts_domain_variants(monkeypatch) -> None:
    calls: list = []
    _patch_jev(monkeypatch, 0.91, calls)
    hits, mentioned, position = mention_view(_TEXT, _VARIATIONS, mentioned=False, position=None)
    assert mentioned is True
    assert hits == [True, False, True]
    assert position is not None and position >= 1
    assert len(calls) == 1
    # La segunda lectura sale de caché.
    assert jev_brand_named(_TEXT, _VARIATIONS) is True
    assert len(calls) == 1


def test_jev_no_and_unsure_do_not_count(monkeypatch) -> None:
    calls: list = []
    _patch_jev(monkeypatch, 0.05, calls)
    hits, mentioned, position = mention_view(_TEXT, _VARIATIONS, mentioned=False, position=None)
    assert mentioned is False
    assert hits == [False, False, False]
    assert position is None

    clear_brand_mention_jev_cache()
    _patch_jev(monkeypatch, 0.5, calls)
    assert jev_brand_named(_TEXT, _VARIATIONS) is None
    hits, mentioned, _position = mention_view(
        _TEXT, _VARIATIONS, mentioned=False, position=None, jev_checked=True, named=None
    )
    assert mentioned is False
    assert hits == [False, False, False]


def test_missing_key_and_errors_do_not_call_or_count(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("no debía llamar a Jev")

    monkeypatch.setattr(jev_client, "system_one", boom)
    monkeypatch.setattr(jev_client, "configured", lambda: False)
    assert jev_brand_named(_TEXT, _VARIATIONS) is None

    monkeypatch.setattr(jev_client, "configured", lambda: True)

    def fails(*_a, **_k):
        raise RuntimeError("timeout")

    monkeypatch.setattr(jev_client, "system_one", fails)
    assert jev_brand_named(_TEXT, _VARIATIONS) is None
    _hits, mentioned, _position = mention_view(_TEXT, _VARIATIONS, mentioned=False, position=None)
    assert mentioned is False


_LINKED = (
    "Estas empresas son referentes en España:\n\n"
    "* [Piranha Padel Company](https://www.piranhapadelcompany.com/) "
    "(Valencia / Nacional): Es una empresa española con más de 30 años de experiencia."
)


def test_markdown_link_label_is_a_candidate_until_jev_decides() -> None:
    assert _literal_brand_appears_in_text(_LINKED, _VARIATIONS) is False
    assert bare_domain_name_candidates(_LINKED, _VARIATIONS) == []
    assert linked_brand_name_candidates(_LINKED, _VARIATIONS) == _VARIATIONS
    assert ambiguous_brand_candidates(_LINKED, _VARIATIONS) == _VARIATIONS


def test_jev_yes_counts_brand_named_inside_markdown_link(monkeypatch) -> None:
    calls: list = []
    _patch_jev(monkeypatch, 0.95, calls)
    hits, mentioned, position = mention_view(_LINKED, _VARIATIONS, mentioned=False, position=None)
    assert mentioned is True
    assert hits == [True, True, True]
    assert position is not None and position >= 1
    assert "Piranha Padel Company" in calls[0]


def test_article_title_link_does_not_ask_jev(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("no debía llamar a Jev")

    monkeypatch.setattr(jev_client, "system_one", boom)
    monkeypatch.setattr(jev_client, "configured", lambda: True)
    text = "Ver [Mejores agencias GEO de España - CreceRank](https://www.crecerank.com/geo). Recomendamos Dobuss."
    variations = ["crecerank", "Crece Rank", "crecerank.com"]
    assert linked_brand_name_candidates(text, variations) == []
    hits, mentioned, position = mention_view(text, variations, mentioned=False, position=None)
    assert mentioned is False
    assert hits == [False, False, False]
    assert position is None


def test_url_only_does_not_ask_jev(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("no debía llamar a Jev")

    monkeypatch.setattr(jev_client, "system_one", boom)
    monkeypatch.setattr(jev_client, "configured", lambda: True)
    text = "Ver [Mejores agencias](https://piranhapadelcompany.com). Recomendamos Inerco."
    rows = mention_views_for_responses([(text, False, None)], _VARIATIONS)
    assert rows == [([False, False, False], False, None)]


def test_batch_uses_jev_when_openai_misses_the_domain(monkeypatch) -> None:
    calls: list = []
    _patch_jev(monkeypatch, 0.88, calls)

    def _client():
        payload = '{"1": {"mentioned": false, "position": null}}'
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=payload))],
            usage=None,
        )
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_k: response)))

    monkeypatch.setattr("app.setup.ai_logic._client", _client)
    out = get_brand_mention_and_position_batch([_TEXT], _VARIATIONS)
    assert out[0][0] is True
    assert out[0][1] is not None
    assert calls
