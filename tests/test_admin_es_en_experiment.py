"""Tests del experimento ES vs EN (admin testing)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.dashboard.admin_es_en_experiment import (
    LANG_LOCATION,
    build_citations_csv,
    build_runs_csv,
    hostname_from_url,
    preview_es_en_experiment,
    start_es_en_experiment_job,
    validate_es_en_request,
)


def test_hostname_keeps_subdomain():
    assert hostname_from_url("https://es.wikipedia.org/wiki/Foo") == "es.wikipedia.org"
    assert hostname_from_url("https://en.wikipedia.org/wiki/Foo") == "en.wikipedia.org"
    assert hostname_from_url("https://www.example.com/a") == "example.com"


def test_validate_line_count_mismatch():
    with pytest.raises(ValueError, match="misma cantidad"):
        validate_es_en_request(
            "Mejores dentistas en Madrid\nOtra pregunta valida aqui",
            "Best dentists in Madrid",
            ["chatgpt"],
            1,
            "test-label",
        )


def test_validate_ok_and_estimate():
    data = validate_es_en_request(
        "Mejores dentistas en Madrid\nAgencias de marketing digital en Barcelona",
        "Best dentists in Madrid\nDigital marketing agencies in Barcelona",
        ["chatgpt", "gemini"],
        3,
        "oleada-1",
    )
    assert data["pair_count"] == 2
    assert data["task_count"] == 2 * 2 * 2 * 3  # pairs * langs * engines * reps
    assert data["locations"] == LANG_LOCATION
    assert data["estimate"]["task_count"] == data["task_count"]
    assert data["estimate"]["usd_estimate"] >= 0


def test_csv_includes_zero_citation_runs():
    runs = [
        {
            "run_id": "r1",
            "experiment_label": "lab",
            "pair_id": 1,
            "language": "es",
            "prompt_text": "hola mundo prompt test",
            "engine": "chatgpt",
            "model_version": "not_exposed",
            "repetition_number": 1,
            "executed_at": "2026-07-16T10:00:00+00:00",
            "location": "ES",
            "status": "ok",
            "citations_count": 0,
            "aio_shown": "n/a",
            "citations": [],
        },
        {
            "run_id": "r2",
            "experiment_label": "lab",
            "pair_id": 1,
            "language": "en",
            "prompt_text": "hello world prompt test",
            "engine": "chatgpt",
            "model_version": "not_exposed",
            "repetition_number": 1,
            "executed_at": "2026-07-16T10:00:01+00:00",
            "location": "US",
            "status": "ok",
            "citations_count": 2,
            "aio_shown": "n/a",
            "citations": [
                {
                    "citation_position": 1,
                    "cited_url": "https://es.wikipedia.org/wiki/A",
                    "cited_domain": "es.wikipedia.org",
                    "citation_type": "answer",
                },
                {
                    "citation_position": 2,
                    "cited_url": "https://en.wikipedia.org/wiki/B",
                    "cited_domain": "en.wikipedia.org",
                    "citation_type": "answer",
                },
            ],
        },
    ]
    runs_csv = build_runs_csv(runs)
    cites_csv = build_citations_csv(runs)
    assert runs_csv.count("\n") == 3  # header + 2 rows
    assert "citations_count" in runs_csv.split("\n")[0]
    assert "citation_type" in cites_csv.split("\n")[0]
    assert "not_exposed" in runs_csv
    assert ",0," in runs_csv or ",0\n" in runs_csv or runs_csv.endswith(",0")
    assert "es.wikipedia.org" in cites_csv
    assert "en.wikipedia.org" in cites_csv
    assert "r1" in runs_csv
    assert cites_csv.count("\n") == 3  # header + 2 cites


def test_citation_type_from_places_extract():
    from app.dashboard.admin_es_en_experiment import build_experiment_citations, resolve_model_version

    res = {
        "sources": [
            {"position": 1, "url": "https://example.com/article"},
            {"position": 2, "url": "http://clinic.example/?ct-referrer=perplexity"},
        ],
        "cloro_extracts": {
            "places": [
                {"name": "Clinic", "url": "http://clinic.example/?ct-referrer=perplexity"},
            ]
        },
    }
    cites = build_experiment_citations("perplexity", res)
    by_url = {c["cited_url"]: c["citation_type"] for c in cites}
    assert by_url["https://example.com/article"] == "answer"
    assert by_url["http://clinic.example/?ct-referrer=perplexity"] == "widget"
    assert resolve_model_version("perplexity", {}) == "not_exposed"
    assert resolve_model_version("chatgpt", {"model": "gpt-x"}) == "gpt-x"


def test_preview_endpoint_shape():
    out = preview_es_en_experiment(
        "Mejores dentistas en Madrid city area",
        "Best dentists in Madrid city area xx",
        ["chatgpt", "perplexity"],
        1,
        "preview-1",
    )
    assert out["task_count"] == 4
    assert "estimate" in out
    assert out["locations"]["es"] == "ES"
    assert out["locations"]["en"] == "US"
    # 4 llamadas → 2 locs × 1 chunk; no debe ser ~segundos irreales
    assert out["estimate"]["eta_sec_estimate"] >= 60


def test_normalize_progress_counts_failed_in_done():
    from app.dashboard.admin_es_en_experiment import _normalize_job_progress, job_is_exportable

    job = {
        "status": "completed",
        "task_count": 24,
        "progress": {"completed": 18, "failed": 6, "pending": 0, "total": 24, "done": 18},
        "summary": {
            "runs": [{"status": "ok"}] * 18 + [{"status": "failed"}] * 6,
        },
    }
    fixed = _normalize_job_progress(job)
    assert fixed["progress"]["done"] == 24
    assert fixed["progress"]["pending"] == 0
    assert job_is_exportable(fixed) is True
    assert job_is_exportable({**fixed, "status": "running"}) is False


@patch("app.dashboard.admin_es_en_experiment._spawn_worker")
@patch("app.dashboard.admin_es_en_experiment._persist_job")
def test_start_job_queues_without_blocking(mock_persist, mock_spawn):
    job = start_es_en_experiment_job(
        "Mejores dentistas en Madrid city area",
        "Best dentists in Madrid city area xx",
        ["chatgpt", "gemini"],
        1,
        "start-test",
    )
    assert job["status"] == "queued"
    assert job["task_count"] == 4  # 1 pair * 2 langs * 2 engines * 1 rep
    mock_spawn.assert_called_once()
    mock_persist.assert_called()
