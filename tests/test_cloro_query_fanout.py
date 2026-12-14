"""Query fan-out Cloro (searchQueries / search_model_queries / mapSearchQueries)."""
from app.dashboard.cloro_query_fanout import (
    extract_map_search_queries_from_cloro_result,
    extract_search_queries_from_cloro_result,
    merge_search_queries_into_extracts,
)


def test_extract_search_queries_nested():
    res = {
        "text": "answer",
        "searchQueries": [
            "indemnización por despido uruguay",
            "calculadora egresos laborales",
        ],
    }
    assert extract_search_queries_from_cloro_result(res) == [
        "indemnización por despido uruguay",
        "calculadora egresos laborales",
    ]


def test_extract_from_perplexity_style():
    res = {"markdown": "x", "searchQueries": ["best lawyers montevideo"]}
    assert extract_search_queries_from_cloro_result(res) == ["best lawyers montevideo"]


def test_extract_perplexity_search_model_queries_strings():
    """Desde ~15 jul 2026 Perplexity emite search_model_queries como string[]."""
    res = {
        "text": "answer",
        "search_model_queries": [
            "best geo tools for brands",
            "crecerank alternatives",
        ],
    }
    assert extract_search_queries_from_cloro_result(res) == [
        "best geo tools for brands",
        "crecerank alternatives",
    ]


def test_extract_perplexity_search_model_queries_legacy_objects():
    res = {
        "search_model_queries": [
            {"query": "legacy shape", "engine": "web", "limit": 10},
            "already a string",
        ],
    }
    assert extract_search_queries_from_cloro_result(res) == ["legacy shape", "already a string"]


def test_map_search_queries_not_mixed_into_web_fanout():
    res = {
        "searchQueries": ["web fanout"],
        "mapSearchQueries": ["pizza near me", "coffee shops"],
    }
    assert extract_search_queries_from_cloro_result(res) == ["web fanout"]
    assert extract_map_search_queries_from_cloro_result(res) == ["pizza near me", "coffee shops"]


def test_merge_into_extracts_includes_map_queries():
    res = {"searchQueries": ["query one"], "mapSearchQueries": ["map q"]}
    out = merge_search_queries_into_extracts("chatgpt", res, {"map": []})
    assert out["search_queries"] == ["query one"]
    assert out["map_search_queries"] == ["map q"]
    assert out["query_fanout_supported"] is True


def test_merge_into_extracts():
    res = {"searchQueries": ["query one"]}
    out = merge_search_queries_into_extracts("chatgpt", res, {"map": []})
    assert out["search_queries"] == ["query one"]
    assert out["query_fanout_supported"] is True
    assert "map_search_queries" not in out
