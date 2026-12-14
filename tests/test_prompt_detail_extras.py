"""Extras de detalle de prompt (fan-out filtrado, términos repetidos)."""
from app.dashboard.prompt_detail_extras import (
    filter_fanout_queries,
    filter_repeated_terms_branding,
    merge_fanout_from_providers,
)


def test_filter_fanout_excludes_identical_prompt():
    prompt = "Mejores ópticas en Uruguay"
    queries = [
        "Mejores ópticas en Uruguay",
        "ópticas montevideo",
        "lentes de contacto uruguay",
    ]
    assert filter_fanout_queries(queries, prompt) == [
        "ópticas montevideo",
        "lentes de contacto uruguay",
    ]


def test_filter_fanout_dedupes_and_caps():
    prompt = "foo"
    queries = ["bar", "BAR", "baz", "qux", "a", "b", "c", "d", "e", "f", "g", "h"]
    out = filter_fanout_queries(queries, prompt, max_n=5)
    assert out == ["bar", "baz", "qux", "a", "b"]


def test_filter_fanout_empty_when_only_prompt():
    prompt = "Same query"
    assert filter_fanout_queries(["Same query", "  same   query  "], prompt) == []


def test_merge_fanout_unifies_providers():
    prompt = "prompt base"
    by_prov = {
        "chatgpt": ["query a", "prompt base"],
        "perplexity": ["query b", "query a"],
    }
    assert merge_fanout_from_providers(by_prov, prompt, max_n=10) == ["query a", "query b"]


def test_filter_repeated_terms_branding():
    terms = ["lentes de sol", "Ray-Ban", "montevideo", "óptica central"]
    labels = ["Ray-Ban", "Óptica Central"]
    assert filter_repeated_terms_branding(terms, labels) == ["lentes de sol"]


def test_filter_repeated_terms_min_two_words():
    terms = ["lentes de sol", "montevideo", "contacto", "lentes de contacto"]
    assert filter_repeated_terms_branding(terms, []) == ["lentes de sol", "lentes de contacto"]


def test_filter_repeated_terms_fallback_single_word():
    terms = ["montevideo", "contacto", "óptica"]
    assert filter_repeated_terms_branding(terms, []) == ["montevideo", "contacto", "óptica"]
