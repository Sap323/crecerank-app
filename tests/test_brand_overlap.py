"""Tests for brand overlap experiment (admin testing)."""
from datetime import datetime, timezone

from app.dashboard.admin_brand_overlap_test import (
    BRAND_OVERLAP_SOURCES,
    LLM_SOURCES,
    _ORPHAN_JOB_ERROR,
    _resolve_stale_job,
    build_global_summary,
    canonical_brand_key,
    compute_jaccard_matrix,
    compute_overlap_pair,
    extract_organic_results,
    normalize_brand_rows,
)


def _group_cloro_results_by_prompt(cloro_results):
    """Mirror of _execute_brand_overlap_job grouping (tuple rows from run_queries_concurrent)."""
    cloro_by_prompt = {}
    for _prompt_id, prompt_text, provider, _run_index, res in cloro_results:
        pt = (prompt_text or "").strip()
        prov = (provider or "").strip().lower()
        if not pt or prov not in LLM_SOURCES:
            continue
        cloro_by_prompt.setdefault(pt, {})[prov] = res
    return cloro_by_prompt


def test_group_cloro_results_unpacks_tuple_rows():
    prompt = "mejores herramientas para medir visibilidad ia"
    cloro_results = [
        ("p1", prompt, "chatgpt", 0, {"success": True, "text": "Brand A", "sources": []}),
        ("p1", prompt, "gemini", 0, {"success": True, "text": "Brand B", "sources": []}),
    ]
    grouped = _group_cloro_results_by_prompt(cloro_results)
    assert grouped[prompt]["chatgpt"]["text"] == "Brand A"
    assert grouped[prompt]["gemini"]["text"] == "Brand B"


def test_extract_organic_results_filters_non_organic():
    serp = {
        "items": [
            {"type": "paid", "url": "https://ads.example.com", "title": "Ad"},
            {
                "type": "organic",
                "rank_group": 1,
                "url": "https://hubspot.com/crm",
                "domain": "hubspot.com",
                "title": "HubSpot CRM",
                "description": "Best CRM software",
            },
            {
                "type": "organic",
                "rank_group": 2,
                "url": "https://salesforce.com",
                "domain": "salesforce.com",
                "title": "Salesforce",
                "snippet": "Enterprise CRM",
            },
        ]
    }
    rows = extract_organic_results(serp, max_items=10)
    assert len(rows) == 2
    assert rows[0]["rank"] == 1
    assert rows[0]["domain"] == "hubspot.com"
    assert rows[0]["title"] == "HubSpot CRM"
    assert rows[1]["snippet"] == "Enterprise CRM"


def test_canonical_brand_key_prefers_domain():
    assert canonical_brand_key("HubSpot", "https://www.hubspot.com/path") == "hubspot.com"
    assert canonical_brand_key("HubSpot", None) == "hubspot"


def test_normalize_brand_rows_dedupes_by_key():
    raw = [
        {"brand": "HubSpot", "position": 1, "domain": "hubspot.com"},
        {"brand": "HUBSPOT", "position": 2, "domain": "www.hubspot.com"},
        {"brand": "Salesforce", "position": 2},
    ]
    rows = normalize_brand_rows(raw)
    assert len(rows) == 2
    assert rows[0]["brand"] == "HubSpot"
    assert rows[0]["key"] == "hubspot.com"


def test_compute_overlap_pair_jaccard():
    rows_a = normalize_brand_rows([
        {"brand": "HubSpot", "domain": "hubspot.com", "position": 1},
        {"brand": "Salesforce", "domain": "salesforce.com", "position": 2},
    ])
    rows_b = normalize_brand_rows([
        {"brand": "HubSpot", "domain": "hubspot.com", "position": 1},
        {"brand": "Zoho", "domain": "zoho.com", "position": 2},
    ])
    pair = compute_overlap_pair(rows_a, rows_b)
    assert pair["count_intersection"] == 1
    assert pair["jaccard"] == round(1 / 3, 4)
    assert len(pair["intersection"]) == 1
    assert pair["intersection"][0]["brand"] == "HubSpot"
    assert len(pair["only_a"]) == 1
    assert pair["only_a"][0]["brand"] == "Salesforce"


def test_compute_jaccard_matrix_diagonal():
    brands = {
        src: normalize_brand_rows([{"brand": "Acme", "position": 1}])
        for src in BRAND_OVERLAP_SOURCES
    }
    matrix = compute_jaccard_matrix(brands)
    assert matrix["chatgpt"]["chatgpt"] == 1.0
    assert matrix["chatgpt"]["gemini"] == 1.0


def test_build_global_summary_aggregates_prompts():
    prompt_results = [
        {
            "brands_by_source": {
                "chatgpt": normalize_brand_rows([{"brand": "HubSpot", "domain": "hubspot.com", "position": 1}]),
                "aioverview": normalize_brand_rows([{"brand": "HubSpot", "domain": "hubspot.com", "position": 1}]),
                "gemini": normalize_brand_rows([{"brand": "HubSpot", "domain": "hubspot.com", "position": 1}]),
                "perplexity": normalize_brand_rows([{"brand": "HubSpot", "domain": "hubspot.com", "position": 1}]),
            },
            "overlap_pairs": {},
        }
    ]
    global_summary = build_global_summary(prompt_results)
    assert global_summary["prompt_count"] == 1
    assert "jaccard_matrix" in global_summary
    assert len(global_summary["brands_by_source"]["chatgpt"]) == 1


def test_resolve_stale_job_marks_orphan_running_as_failed():
    job = {
        "job_id": "00000000-0000-0000-0000-000000000099",
        "job_type": "brand_overlap",
        "status": "running",
        "started_at": "2020-01-01T00:00:00+00:00",
        "heartbeat_at": "2020-01-01T00:00:00+00:00",
        "created_at": "2020-01-01T00:00:00+00:00",
    }
    resolved = _resolve_stale_job(job)
    assert resolved["status"] == "failed"
    assert resolved["error"] == _ORPHAN_JOB_ERROR
    assert resolved.get("finished_at")


def test_resolve_stale_job_keeps_running_with_fresh_heartbeat():
    job = {
        "job_id": "00000000-0000-0000-0000-000000000100",
        "job_type": "brand_overlap",
        "status": "running",
        "heartbeat_at": datetime.now(timezone.utc).isoformat(),
    }
    resolved = _resolve_stale_job(job)
    assert resolved["status"] == "running"
