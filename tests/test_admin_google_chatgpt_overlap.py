"""Tests Experimento 5 — overlap Google vs ChatGPT."""
from __future__ import annotations

import zipfile
from io import BytesIO

import pytest

from app.dashboard.admin_google_chatgpt_overlap import (
    apply_brand_dictionary,
    build_chatgpt_citations,
    build_export_zip,
    build_runs_csv,
    compute_pair_metrics,
    discard_overlap_job,
    hash_intentions,
    job_is_exportable,
    load_page_cache,
    normalize_response_text_tables,
    normalize_url,
    parse_intentions_csv,
    parse_serp_capture,
    preview_overlap_experiment,
    save_page_cache,
    validate_overlap_request,
    _build_chatgpt_run,
    resume_overlap_job,
    _jobs,
    _jobs_lock,
)
from app.dashboard.admin_bulk_prompt_test import build_admin_testing_async_payload
from app.dashboard.cloro_api import extract_text_from_cloro_result
from app.dashboard.experiment_url_norm import normalize_url as norm_url


def test_normalize_strips_chatgpt_utm():
    u = "https://www.Example.com/path/?utm_source=chatgpt.com&utm_medium=cpc&id=1"
    n = norm_url(u)
    assert n.startswith("https://example.com/path")
    assert "utm_source" not in n
    assert "id=1" in n


def test_parse_csv_and_hash_stable():
    csv_text = (
        "pair_id,categoria,tipo,prompt_es,piloto\n"
        "2,crm,rec,Prompt dos suficientemente largo,0\n"
        "1,crm,rec,Prompt uno suficientemente largo,1\n"
    )
    intentions = parse_intentions_csv(csv_text)
    assert [i["pair_id"] for i in intentions] == [1, 2]
    assert intentions[0]["piloto"] is True
    h1 = hash_intentions(intentions)
    h2 = hash_intentions(list(reversed(intentions)))
    assert h1 == h2
    assert len(h1) == 64


def test_validate_pilot_only():
    csv_text = (
        "pair_id,categoria,tipo,prompt_es,piloto\n"
        "1,crm,rec,Prompt uno suficientemente largo aqui,1\n"
        "2,crm,rec,Prompt dos suficientemente largo aqui,0\n"
    )
    v = validate_overlap_request(csv_text, experiment_label="exp5", wave=1, pilot_only=True)
    assert v["pair_count"] == 1
    assert v["task_count"] == 2
    assert v["wave"] == 1


def test_preview_ok():
    csv_text = (
        "pair_id,categoria,tipo,prompt_es\n"
        "1,seo,rec,Mejores herramientas de SEO en Espana 2026\n"
    )
    p = preview_overlap_experiment(csv_text, experiment_label="exp5", wave=2, pilot_only=False)
    assert p["wave"] == 2
    assert p["task_count"] == 2
    assert p["intentions_hash"]


def test_parse_serp_organic_and_aio():
    serp = {
        "items": [
            {"type": "paid", "url": "https://ad.example/x", "rank_group": 1},
            {
                "type": "ai_overview",
                "asynchronous_ai_overview": False,
                "references": [
                    {
                        "type": "ai_overview_reference",
                        "url": "https://aio.example/a",
                        "title": "A",
                        "domain": "aio.example",
                    }
                ],
                "items": [
                    {
                        "type": "ai_overview_element",
                        "references": [
                            {
                                "type": "ai_overview_reference",
                                "domain": "aio2.example",
                                "title": "B",
                            }
                        ],
                    }
                ],
            },
            {"type": "organic", "url": "https://www.One.com/a", "title": "One", "rank_group": 1},
            {"type": "organic", "url": "https://two.com/b", "title": "Two", "rank_group": 2},
        ]
    }
    cap = parse_serp_capture(serp)
    assert cap["aio_shown"] is True
    assert len(cap["organic"]) == 2
    assert cap["organic"][0]["position"] == 1
    assert cap["organic"][0]["domain"] == "one.com"
    assert cap["organic"][0]["page_type"]  # heurística al capturar
    assert any(c["is_aio_citation"] for c in cap["serp_results"])
    aio_urls = {c["url_normalized"] for c in cap["aio_citations"]}
    assert "https://aio.example/a" in aio_urls
    assert "https://aio2.example" in aio_urls


def test_aio_async_empty_without_references():
    serp = {
        "items": [
            {"type": "ai_overview", "asynchronous_ai_overview": True, "items": None, "references": None},
            {"type": "organic", "url": "https://one.com/a", "title": "One"},
        ]
    }
    cap = parse_serp_capture(serp)
    assert cap["aio_shown"] is True
    assert cap["aio_async_empty"] is True
    assert cap["aio_citations"] == []


def test_export_includes_responses_and_location_fields():
    job = {
        "summary": {
            "runs": [
                {
                    "run_id": "g1",
                    "experiment_label": "exp5",
                    "pair_id": 1,
                    "categoria": "crm",
                    "prompt_text": "prompt",
                    "engine": "google",
                    "condition": "serp",
                    "model_version": "n/a",
                    "repetition_number": 1,
                    "wave": 1,
                    "executed_at": "2026-07-27T10:00:00+00:00",
                    "location": "ES",
                    "location_code": 2724,
                    "language_code": "es",
                    "status": "ok",
                    "citations_count": 0,
                    "aio_shown": True,
                    "organic_count": 18,
                    "serp_attempts": 3,
                    "credits_charged": None,
                    "serp_results": [
                        {
                            "position": 1,
                            "url": "https://one.com/a?hl=es_EC",
                            "domain": "one.com",
                            "title": "One",
                            "page_type": "pagina_marca",
                            "is_aio_citation": False,
                        },
                        {
                            "position": None,
                            "url": "https://cite.example/x",
                            "domain": "cite.example",
                            "title": "Cite",
                            "page_type": "",
                            "is_aio_citation": True,
                        },
                    ],
                    "brand_mentions_serp": [],
                    "citations": [],
                    "brands_recommended": [],
                    "response_text": "",
                },
                {
                    "run_id": "c1",
                    "experiment_label": "exp5",
                    "pair_id": 1,
                    "categoria": "crm",
                    "prompt_text": "prompt",
                    "engine": "chatgpt",
                    "condition": "search_on",
                    "model_version": "not_exposed",
                    "repetition_number": 1,
                    "wave": 1,
                    "executed_at": "2026-07-27T10:01:00+00:00",
                    "location": "ES",
                    "status": "ok",
                    "citations_count": 0,
                    "aio_shown": "n/a",
                    "credits_charged": 5,
                    "serp_results": [],
                    "brand_mentions_serp": [],
                    "citations": [],
                    "brands_recommended": [],
                    "response_text": "Te recomiendo HubSpot y Salesforce.",
                },
            ]
        }
    }
    raw = build_export_zip(job)
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        names = sorted(zf.namelist())
        assert "responses.csv" in names
        assert "runs.csv" in names
        runs = zf.read("runs.csv").decode("utf-8-sig")
        assert "location_code" in runs
        assert "2724" in runs
        assert ",es," in runs or runs.count("es") >= 1
        responses = zf.read("responses.csv").decode("utf-8-sig")
        assert "Te recomiendo HubSpot" in responses
        serp = zf.read("serp_results.csv").decode("utf-8-sig")
        assert "true" in serp  # is_aio_citation
        assert "pagina_marca" in serp


def test_serp_is_weak_threshold():
    from app.dashboard.admin_google_chatgpt_overlap import SERP_MIN_ORGANIC, _serp_is_weak

    assert _serp_is_weak("failed", 100) is True
    assert _serp_is_weak("ok", 18) is True
    assert _serp_is_weak("ok", SERP_MIN_ORGANIC) is False
    assert _serp_is_weak("ok", 100) is False


def test_citations_and_metrics():
    res = {
        "success": True,
        "sources": [
            {"url": "https://www.One.com/a?utm_source=chatgpt.com", "position": 1},
            {"url": "https://other.com/z", "position": 2},
        ],
    }
    cites = build_chatgpt_citations(res)
    assert cites[0]["cited_domain"] == "one.com"
    assert "utm_source" not in cites[0]["cited_url_normalized"]

    bdict = {
        "One Inc": {"canonical": "One", "domain": "one.com"},
        "Other": {"canonical": "Other", "domain": ""},
    }
    chatgpt_run = {
        "status": "ok",
        "citations": cites,
        "brands_recommended": [
            {
                "brand_normalized": "One",
                "brand_raw": "One Inc",
                "domain": "one.com",
                "domain_source": "dictionary",
                "appearance_order": 1,
            },
            {
                "brand_normalized": "Other",
                "brand_raw": "Other",
                "domain": None,
                "appearance_order": 2,
            },
        ],
    }
    serp_run = {
        "status": "ok",
        "aio_shown": True,
        "serp_results": [
            {
                "position": 1,
                "url": "https://es.one.com/a",
                "url_normalized": "https://es.one.com/a",
                "domain": "es.one.com",
                "is_aio_citation": False,
            }
        ],
        "brand_mentions_serp": [
            {"serp_position": 1, "url": "https://es.one.com/a", "brand_normalized": "One", "mention_count": 2},
            {"serp_position": 1, "url": "https://es.one.com/a", "brand_normalized": "Other", "mention_count": 1},
        ],
    }
    m = compute_pair_metrics(
        chatgpt_run=chatgpt_run, serp_run=serp_run, brand_dictionary=bdict
    )
    assert m["citations_in_top10_pct"] == 0.0
    assert m["citations_domain_in_top10_pct"] == 50.0
    assert m["camino_directo_pct"] == 100.0
    assert m["brands_with_domain"] == 1
    assert m["brands_sin_dominio"] == ["Other"]
    assert m["camino_indirecto_pct"] == 100.0
    assert m["aio_shown"] is True


def test_brand_dictionary():
    d = {
        "HubSpot CRM": {"canonical": "HubSpot", "domain": "hubspot.com"},
        "Salesforce Sales Cloud": {"canonical": "Salesforce", "domain": "salesforce.com"},
        "Pipedrive": {"canonical": "Pipedrive", "domain": ""},
    }
    hit = apply_brand_dictionary("HubSpot CRM", d)
    assert hit["canonical"] == "HubSpot"
    assert hit["domain"] == "hubspot.com"
    assert hit["has_domain"] is True
    miss = apply_brand_dictionary("Unknown Co", d)
    assert miss["canonical"] == "Unknown Co"
    assert miss["has_domain"] is False
    no_dom = apply_brand_dictionary("Pipedrive", d)
    assert no_dom["canonical"] == "Pipedrive"
    assert no_dom["has_domain"] is False
    legacy = apply_brand_dictionary("Foo CRM", {"Foo CRM": "Foo"})
    assert legacy["canonical"] == "Foo"
    assert legacy["has_domain"] is False


def test_normalize_brand_dictionary_three_fields():
    from app.dashboard.admin_google_chatgpt_overlap import normalize_brand_dictionary

    out = normalize_brand_dictionary(
        {
            "HubSpot CRM": {"canonical": "HubSpot", "domain": "https://www.hubspot.com/pricing"},
            "X": "Y",
        }
    )
    assert out["HubSpot CRM"]["canonical"] == "HubSpot"
    assert out["HubSpot CRM"]["domain"] == "hubspot.com"
    assert out["X"]["canonical"] == "Y"
    assert out["X"]["domain"] == ""


def test_export_zip_six_csvs():
    job = {
        "summary": {
            "runs": [
                {
                    "run_id": "g1",
                    "experiment_label": "exp5",
                    "pair_id": 1,
                    "categoria": "crm",
                    "prompt_text": "prompt",
                    "engine": "google",
                    "condition": "serp",
                    "model_version": "n/a",
                    "repetition_number": 1,
                    "wave": 1,
                    "executed_at": "2026-07-27T10:00:00+00:00",
                    "location": "ES",
                    "location_code": 2724,
                    "language_code": "es",
                    "status": "ok",
                    "citations_count": 0,
                    "aio_shown": False,
                    "organic_count": 1,
                    "serp_attempts": 1,
                    "credits_charged": None,
                    "serp_results": [
                        {
                            "position": 1,
                            "url": "https://one.com/a",
                            "domain": "one.com",
                            "title": "One",
                            "page_type": "pagina_marca",
                            "is_aio_citation": False,
                        }
                    ],
                    "brand_mentions_serp": [
                        {
                            "serp_position": 1,
                            "url": "https://one.com/a",
                            "brand_normalized": "One",
                            "mention_count": 1,
                        }
                    ],
                    "citations": [],
                    "brands_recommended": [],
                    "response_text": "",
                },
                {
                    "run_id": "c1",
                    "experiment_label": "exp5",
                    "pair_id": 1,
                    "categoria": "crm",
                    "prompt_text": "prompt",
                    "engine": "chatgpt",
                    "condition": "search_on",
                    "model_version": "not_exposed",
                    "repetition_number": 1,
                    "wave": 1,
                    "executed_at": "2026-07-27T10:01:00+00:00",
                    "location": "ES",
                    "status": "ok",
                    "citations_count": 1,
                    "aio_shown": "n/a",
                    "credits_charged": 5,
                    "serp_results": [],
                    "brand_mentions_serp": [],
                    "citations": [
                        {
                            "citation_position": 1,
                            "cited_url_raw": "https://one.com/a?utm_source=chatgpt.com",
                            "cited_url_normalized": "https://one.com/a",
                            "cited_domain": "one.com",
                        }
                    ],
                    "brands_recommended": [
                        {
                            "brand_raw": "One Inc",
                            "brand_normalized": "One",
                            "appearance_order": 1,
                        }
                    ],
                    "response_text": "Respuesta completa de prueba",
                },
            ]
        }
    }
    raw = build_export_zip(job)
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        names = sorted(zf.namelist())
        assert names == [
            "brand_mentions_serp.csv",
            "brands_recommended.csv",
            "citations.csv",
            "responses.csv",
            "runs.csv",
            "serp_results.csv",
        ]
        runs = zf.read("runs.csv").decode("utf-8-sig")
        assert "search_on" in runs
        assert "serp" in runs
        assert "2724" in runs
        assert "Respuesta completa" in zf.read("responses.csv").decode("utf-8-sig")


def test_normalize_response_text_tables_glued_cells():
    glued = (
        "análisis de fuentes citadas. Dageno AIPeec AIEquipos de marketingRastrea menciones"
    )
    fixed = normalize_response_text_tables(glued)
    assert "AI | Peec" in fixed
    assert "AI | Equipos" in fixed
    assert "marketing | Rastrea" in fixed
    assert "AIPeec" not in fixed.replace("AI | Peec", "")


def test_normalize_response_text_tables_markdown_pipes():
    md = "| Marca | Categoría |\n| --- | --- |\n| Dageno AI | SEO |\n| Peec AI | CRM |"
    fixed = normalize_response_text_tables(md)
    assert "| Dageno AI | SEO |" in fixed
    assert "| Peec AI | CRM |" in fixed


def test_chatgpt_admin_payload_requests_markdown():
    payload = build_admin_testing_async_payload("chatgpt", "hola", "ES")
    assert payload["include"]["markdown"] is True


def test_extract_text_prefers_markdown_tables():
    res = {
        "text": "Dageno AIPeec AIEquipos",
        "markdown": "| Marca |\n| --- |\n| Dageno AI |\n| Peec AI |",
    }
    text = extract_text_from_cloro_result(res)
    assert "|" in text
    assert "Dageno AI" in text
    assert "AIPeec" not in text


def test_aio_citations_get_page_type():
    serp = {
        "items": [
            {
                "type": "ai_overview",
                "references": [
                    {"url": "https://www.Hubspot.com/blog/x", "title": "Guía CRM"},
                ],
            }
        ]
    }
    cap = parse_serp_capture(serp)
    assert cap["aio_citations"]
    assert cap["aio_citations"][0]["page_type"]


def test_chatgpt_run_error_detail_not_mute():
    row = _build_chatgpt_run(
        run_id="r1",
        experiment_label="exp5",
        intention={
            "pair_id": 1,
            "categoria": "crm",
            "tipo": "rec",
            "prompt_es": "prompt suficientemente largo para test",
        },
        wave=1,
        res={
            "success": False,
            "error": "submit_failed",
            "http_status": 429,
            "error_body": "concurrency limit exceeded",
        },
    )
    assert row["status"] == "failed"
    assert "429" in row["error_detail"]
    assert "concurrency" in row["error_detail"].lower()
    csv_txt = build_runs_csv([row])
    assert "error_detail" in csv_txt.splitlines()[0]
    assert "429" in csv_txt


def test_page_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_GCO_PAGE_CACHE_DIR", str(tmp_path))
    norm = "https://example.com/a"
    save_page_cache(
        norm,
        page_text="hola marca",
        page_type="listicle",
        page_fetch_error=None,
        brand_dictionary_version="v1",
    )
    hit = load_page_cache(norm)
    assert hit
    assert hit["page_text"] == "hola marca"
    assert hit["page_type"] == "listicle"


def test_resume_drops_failed_chatgpt_keeps_serp():
    from unittest.mock import patch

    jid = "job-resume-test-001"
    job = {
        "job_id": jid,
        "status": "incomplete",
        "task_count": 4,
        "wave": 1,
        "selected_intentions": [
            {"pair_id": 1, "categoria": "c", "tipo": "t", "prompt_es": "p1 " * 5},
            {"pair_id": 2, "categoria": "c", "tipo": "t", "prompt_es": "p2 " * 5},
        ],
        "summary": {
            "runs": [
                {
                    "pair_id": 1,
                    "engine": "google",
                    "wave": 1,
                    "status": "ok",
                    "organic_count": 50,
                    "serp_results": [{"position": 1, "url": "https://a.com"}],
                },
                {
                    "pair_id": 1,
                    "engine": "chatgpt",
                    "wave": 1,
                    "status": "failed",
                    "error_detail": "HTTP 429",
                },
                {
                    "pair_id": 2,
                    "engine": "google",
                    "wave": 1,
                    "status": "failed",
                    "organic_count": 0,
                    "serp_results": [],
                },
                {
                    "pair_id": 2,
                    "engine": "chatgpt",
                    "wave": 1,
                    "status": "ok",
                    "response_text": "ok",
                },
            ]
        },
        "runs": [],
    }
    with _jobs_lock:
        _jobs[jid] = {**job, "_ts": 1e12}
    spawned = {"n": 0}

    def fake_spawn(_jid):
        spawned["n"] += 1

    with patch(
        "app.dashboard.admin_google_chatgpt_overlap._spawn_worker", side_effect=fake_spawn
    ), patch("app.dashboard.admin_google_chatgpt_overlap._persist_job", return_value=None), patch(
        "app.dashboard.admin_google_chatgpt_overlap._job_is_live", return_value=False
    ), patch(
        "app.dashboard.admin_google_chatgpt_overlap.get_overlap_job", return_value=job
    ):
        out = resume_overlap_job(jid)

    assert spawned["n"] == 1
    kept = out.get("runs") or (out.get("summary") or {}).get("runs") or []
    engines = {(r["pair_id"], r["engine"], r["status"]) for r in kept}
    assert (1, "google", "ok") in engines
    assert (2, "chatgpt", "ok") in engines
    assert (1, "chatgpt", "failed") not in engines
    assert (2, "google", "failed") not in engines


def test_discard_job_blocks_export():
    from unittest.mock import patch

    jid = "job-discard-test-001"
    job = {
        "job_id": jid,
        "status": "incomplete",
        "task_count": 2,
        "wave": 1,
        "experiment_label": "exp5-old",
        "summary": {"runs": []},
        "runs": [],
        "progress": {"pending": 0, "completed": 0, "failed": 60, "total": 2, "done": 2},
    }
    with _jobs_lock:
        _jobs[jid] = {**job, "_ts": 1e12}

    with patch("app.dashboard.admin_google_chatgpt_overlap._persist_job", return_value=None), patch(
        "app.dashboard.admin_google_chatgpt_overlap._job_is_live", return_value=False
    ), patch(
        "app.dashboard.admin_google_chatgpt_overlap.get_overlap_job",
        side_effect=lambda j: _jobs.get(j) or job,
    ):
        out = discard_overlap_job(jid, "SERPs de otra noche; ChatGPT nunca corrió")
    assert out["status"] == "discarded"
    assert "otra noche" in out["discard_reason"]
    assert job_is_exportable(out) is False


def test_runs_csv_includes_deadline_window():
    runs = [
        {
            "run_id": "r1",
            "experiment_label": "exp5",
            "pair_id": 1,
            "categoria": "c",
            "prompt_text": "p",
            "engine": "google",
            "condition": "serp",
            "model_version": "n/a",
            "repetition_number": 1,
            "wave": 1,
            "executed_at": "2026-07-28T10:00:00+00:00",
            "location": "ES",
            "status": "ok",
            "citations_count": 0,
            "aio_shown": False,
            "organic_count": 50,
        }
    ]
    job = {
        "first_capture_at": "2026-07-28T10:00:00+00:00",
        "last_capture_at": "2026-07-28T12:00:00+00:00",
        "deadline_exceeded": True,
    }
    csv_txt = build_runs_csv(runs, job=job)
    header = csv_txt.splitlines()[0]
    assert "wave_first_capture_at" in header
    assert "deadline_exceeded" in header
    assert "2026-07-28T10:00:00" in csv_txt
    assert "true" in csv_txt.splitlines()[1].lower()
