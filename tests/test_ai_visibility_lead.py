"""Resumen general del análisis (admin testing)."""
from app.dashboard.analytics import openai_chat_output_limit_kwargs
from app.dashboard.ai_visibility_lead import (
    _analyzed_brand_display_name,
    _client_readable_snapshot,
    _ensure_dashboard_geo_cta,
    _finalize_client_text,
    _format_rank_phrase,
    _normalize_paragraph_output,
    _normalize_reader_address,
    _pick_visibility_leader,
    _prompt_payload,
    _rank_competitors_by_visibility,
    build_dashboard_mini_summary,
)


def test_openai_output_limit_uses_completion_tokens_for_gpt5():
    kw = openai_chat_output_limit_kwargs(400, model="gpt-5.1")
    assert "max_completion_tokens" in kw
    assert kw["max_completion_tokens"] == 400
    luna = openai_chat_output_limit_kwargs(400, model="gpt-6-luna")
    assert luna["max_completion_tokens"] == 400
    legacy = openai_chat_output_limit_kwargs(400, model="gpt-4o")
    assert "max_tokens" in legacy


def test_gpt6_luna_sampling_disables_reasoning_so_temperature_is_accepted():
    from app.dashboard.analytics import openai_chat_sampling_kwargs, openai_chat_writing_kwargs

    luna = openai_chat_sampling_kwargs(0.2, model="gpt-6-luna")
    assert luna["temperature"] == 0.2
    assert luna["reasoning_effort"] == "none"
    older = openai_chat_sampling_kwargs(0.2, model="gpt-5.1")
    assert older == {"temperature": 0.2}
    sol = openai_chat_writing_kwargs("gpt-6-sol", temperature=0.4)
    assert sol == {"reasoning_effort": "low"}
    assert "temperature" not in sol


def test_leader_is_highest_visibility_not_necessarily_own_brand():
    rows = [
        {"name": "Competidor A", "visibility_pct": 42.0, "avg_position": 2.0, "is_own_brand": False},
        {"name": "Mi Marca", "visibility_pct": 18.0, "avg_position": 1.5, "is_own_brand": True},
    ]
    ranked = _rank_competitors_by_visibility(rows)
    leader = _pick_visibility_leader(ranked)
    assert leader["name"] == "Competidor A"
    assert leader["rank"] == 1
    assert ranked[1]["name"] == "Mi Marca"
    assert ranked[1]["rank"] == 2


def test_rank_tiebreak_own_brand_before_others_like_dashboard():
    """Empate en %: tu marca va antes (puesto 2), no por avg_position."""
    rows = [
        {"name": "Evox", "visibility_pct": 81.0, "is_own_brand": False},
        {"name": "Ranker Studio", "visibility_pct": 44.0, "is_own_brand": True},
        {"name": "Dahseo", "visibility_pct": 44.0, "avg_position": 1.0, "is_own_brand": False},
    ]
    ranked = _rank_competitors_by_visibility(rows)
    own = next(r for r in ranked if r.get("is_own_brand"))
    assert own["name"] == "Ranker Studio"
    assert own["rank"] == 2


def test_client_snapshot_uses_plain_language_fields():
    ctx = {
        "leader": {"name": "MAPFRE", "visibility_pct": 50.0, "avg_position": 2.5, "domain_rating": 48.0},
        "analyzed_brand": {"name": "MiSeguro", "visibility_pct": 25.0, "avg_position": 4.5, "rank": 9},
        "competitors": [
            {"name": "MAPFRE", "visibility_pct": 50.0, "rank": 1, "is_own_brand": False},
            {"name": "MiSeguro", "visibility_pct": 25.0, "rank": 9, "is_own_brand": True},
        ],
        "leadership": {
            "analyzed_brand_name": "MiSeguro",
            "analyzed_is_leader": False,
            "analyzed_visibility_pct": 25.0,
            "analyzed_rank": 9,
            "ranked_count": 11,
        },
        "citations": {"total_sources": 10, "sources_mentioning_brand": 2},
        "brand_name": "MAPFRE",
    }
    snap = _client_readable_snapshot(ctx)
    assert snap["leader"]["presence_in_ai_answers_pct"] == 50
    assert "autoridad" in snap["leader"]["site_authority"]
    assert snap["analyzed_brand_is_leader"] is False
    assert snap["analyzed_brand"]["rank_phrase_plain"] == "puesto 9 de 11 marcas"
    payload = _prompt_payload(ctx)
    assert "client_snapshot" in payload
    assert "dashboard_facts_for_opening" in payload
    assert len(payload["competitors_ranked"]) <= 6


def test_sanitize_client_prose_strips_hash_on_rank():
    from app.dashboard.ai_visibility_lead import _sanitize_client_prose

    assert "puesto 9 de 11" in _sanitize_client_prose("queda en el puesto #9 de 11 marcas.")
    assert "#" not in _sanitize_client_prose("puesto #9 de 11.")


def test_format_rank_phrase_without_hash():
    assert _format_rank_phrase(9, 11) == "puesto 9 de 11 marcas"


def test_normalize_reader_address_tu_not_vos():
    assert _normalize_reader_address("Mirá tu resumen.").startswith("Mira ")
    assert "vos" not in _normalize_reader_address("Vos podés ver el puesto #3.").lower()


def test_ensure_dashboard_geo_cta_appends_when_missing():
    raw = "Tu marca sale poco.\n\nHay competidores arriba."
    out = _ensure_dashboard_geo_cta(raw)
    assert "Accionables GEO" in out
    assert out.endswith("Accionables GEO en CreceRank.")


def test_ensure_dashboard_geo_cta_portuguese():
    raw = "Sua marca aparece pouco.\n\nOs concorrentes estão na frente."
    out = _ensure_dashboard_geo_cta(raw, lang="pt")
    assert "Ações GEO" in out
    assert "Accionables GEO" not in out
    assert "GEO Action Plan" not in out


def test_ensure_dashboard_geo_cta_english():
    raw = "Your brand shows up little.\n\nCompetitors are ahead."
    out = _ensure_dashboard_geo_cta(raw, lang="en")
    assert "GEO Action Plan" in out
    assert "Accionables GEO" not in out


def test_finalize_client_text_applies_cta_and_tu():
    raw = "Mirá: tu marca va bien.\n\nHay datos útiles."
    out = _finalize_client_text(raw)
    assert "mira" in out.lower() or "Mira" in out
    assert "Accionables GEO" in out
    assert "mirá" not in out


def test_finalize_client_text_english_skips_vos_fix():
    raw = "Your brand looks solid.\n\nUseful data here."
    out = _finalize_client_text(raw, lang="en")
    assert "GEO Action Plan" in out
    assert "Accionables GEO" not in out


def test_normalize_paragraph_output_keeps_blank_line():
    raw = "Uno.\n\nDos.\n\nTres."
    out = _normalize_paragraph_output(raw)
    assert out.count("\n\n") == 2
    assert "Uno." in out and "Tres." in out


def test_official_name_precedence():
    class FakeBrand:
        official_name = "SegurosDemo Oficial"
        url = "https://segurosdemo.com"

    class FakeScan:
        summary = {"brand_display_name_ai": "segurosdemo"}

    assert _analyzed_brand_display_name(FakeBrand(), FakeScan()) == "SegurosDemo Oficial"


def test_dashboard_mini_summary_includes_analyzed():
    ctx = {
        "analyzed_brand_name": "MiSeguro",
        "leadership": {
            "leader_name": "MAPFRE",
            "analyzed_brand_name": "MiSeguro",
            "analyzed_is_leader": False,
            "analyzed_rank": 9,
            "ranked_count": 10,
        },
        "leader": {"name": "MAPFRE", "visibility_pct": 50},
        "analyzed_brand": {"visibility_pct": 25},
        "sources_panel": {"total_sources_panel": 40},
        "total_prompts": 2,
        "prompts_with_mention": 1,
    }
    lines = build_dashboard_mini_summary(ctx)
    assert any("MiSeguro" in ln for ln in lines)
    assert any("MAPFRE" in ln for ln in lines)
    assert not any("#" in ln for ln in lines)


def test_dashboard_mini_summary_includes_geo_explanation():
    ctx = {
        "analyzed_brand_name": "MiSeguro",
        "leadership": {"analyzed_brand_name": "MiSeguro", "analyzed_is_leader": True},
        "geo": {"geo_overall_score": 62},
    }
    lines = build_dashboard_mini_summary(ctx)
    assert any("62" in ln and "sobre 100" in ln for ln in lines)
    assert any("listo" in ln.lower() or "preparación" in ln.lower() for ln in lines)
