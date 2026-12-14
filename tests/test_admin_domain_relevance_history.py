from app.dashboard.admin_domain_relevance_history import (
    accumulate_domain_stats,
    metrics_for_scan,
    parse_view_providers,
    top_domains_by_total_citations,
)
from app.dashboard.source_insights import domain_relevance_vs_leader_pct


def test_parse_view_providers_normalizes_and_dedupes():
    assert parse_view_providers("") is None
    assert parse_view_providers("chatgpt, gemini, chatgpt, aio") == ["chatgpt", "gemini", "aioverview"]


def test_accumulate_counts_citations_and_unique_urls():
    urls = [
        "https://www.reddit.com/r/geo/a",
        "https://reddit.com/r/geo/a?utm=1",
        "https://reddit.com/r/geo/b",
        "https://g2.com/products/foo",
    ]
    by_domain, urls_by_domain, total = accumulate_domain_stats(urls)
    assert total == 4
    assert by_domain["reddit.com"] == 3
    assert by_domain["g2.com"] == 1
    assert len(urls_by_domain["reddit.com"]) == 2
    assert len(urls_by_domain["g2.com"]) == 1


def test_metrics_leader_is_100_and_url_count():
    by_domain = {"reddit.com": 10, "g2.com": 4}
    urls_by_domain = {"reddit.com": {"reddit.com/a", "reddit.com/b"}, "g2.com": {"g2.com/x"}}
    metrics = metrics_for_scan(by_domain, urls_by_domain, 14)
    assert metrics["reddit.com"]["domain_relevance_pct"] == 100.0
    assert metrics["g2.com"]["domain_relevance_pct"] == domain_relevance_vs_leader_pct(4, 10)
    assert metrics["reddit.com"]["url_count"] == 2
    assert metrics["g2.com"]["citations"] == 4


def test_top_historical_domains_sum_citations_across_scans():
    scans = [
        {
            "reddit.com": {"citations": 2},
            "g2.com": {"citations": 8},
        },
        {
            "reddit.com": {"citations": 20},
            "wikipedia.org": {"citations": 3},
        },
        {
            "g2.com": {"citations": 1},
            "forbes.com": {"citations": 9},
        },
    ]
    assert top_domains_by_total_citations(scans, k=3) == ["reddit.com", "forbes.com", "g2.com"]
