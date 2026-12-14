"""PDF marca blanca del análisis (planes Agencia y Admin)."""
from types import SimpleNamespace

from app.dashboard.analysis_pdf import (
    build_white_label_analysis_pdf,
    pdf_download_filename,
    pdf_lang_for_country,
    pdf_ui_lang,
    top_source_domains,
)
from app.plans import can_export_white_label_analysis_pdf


def _user(plan: str):
    return SimpleNamespace(plan=plan, email="owner@agencia.com")


def test_pdf_export_only_for_agency_and_admin():
    assert can_export_white_label_analysis_pdf(_user("agencia")) is True
    assert can_export_white_label_analysis_pdf(_user("admin")) is True
    assert can_export_white_label_analysis_pdf(_user("profesional")) is False
    assert can_export_white_label_analysis_pdf(_user("inicial")) is False
    assert can_export_white_label_analysis_pdf(_user("prueba")) is False
    assert can_export_white_label_analysis_pdf(None) is False


def test_filename_uses_the_brand_not_the_product():
    assert pdf_download_filename("Hela Beauty") == "hela-beauty-analisis.pdf"
    assert "crecerank" not in pdf_download_filename("Hela Beauty")
    assert pdf_ui_lang("pt-BR") == "pt"
    assert pdf_lang_for_country("BR", "es") == "pt"
    assert pdf_lang_for_country("US", "es") == "en"
    assert pdf_lang_for_country("AR", "en") == "es"


def test_white_label_pdf_carries_the_brand():
    panel = {
        "brand_display_name": "Hela Beauty",
        "brand_url": "https://helabeauty.com",
        "scan_started_at": "2026-10-02T12:00:00+00:00",
        "visibility_pct": 42,
        "trend_vs_previous": "+4%",
        "summary": {
            "avg_position": 2.4,
            "prompts_with_mention": 1,
            "total_prompts": 2,
            "by_provider": {"chatgpt": {"mentioned": 2, "total": 4}},
        },
        "providers": ["chatgpt"],
        "competitors": [
            {"name": "Hela Beauty", "visibility_pct": 42, "avg_position": 2.4, "domain_rating": 18, "is_own_brand": True},
            {"name": "Outra Marca", "visibility_pct": 11, "avg_position": 5, "domain_rating": 40, "is_own_brand": False},
        ],
        "results_by_prompt": [
            {
                "prompt_text": "Quais sao as melhores empresas de skincare no Brasil?",
                "visibility_pct": 50,
                "avg_position": 1,
                "cells": {"chatgpt": {"mentioned_count": 2, "total": 2}},
            }
        ],
        "visibility_history": [
            {"started_at": "2026-09-01T00:00:00+00:00", "visibility_pct": 38},
            {"started_at": "2026-10-02T12:00:00+00:00", "visibility_pct": 42},
        ],
    }
    sources = [
        {
            "label": "Vogue",
            "url": "https://vogue.com/skincare",
            "relevance_meta": {"citations_url": 3},
        }
    ]
    pdf = build_white_label_analysis_pdf(panel, sources, lang="pt", country_iso="BR")
    assert pdf.startswith(b"%PDF")
    assert b"CreceRank" not in pdf
    assert b"crecerank" not in pdf.lower()
    assert b"ReportLab" not in pdf
    # El nombre de la marca queda en el título del documento, sin comprimir.
    assert b"Hela Beauty" in pdf
    assert pdf_download_filename("Hela Beauty").endswith(".pdf")


def test_agency_letterhead_replaces_the_product():
    from io import BytesIO

    from PIL import Image

    from app.auth.white_label import normalize_white_label_logo

    image = Image.new("RGB", (40, 16), (20, 90, 160))
    raw = BytesIO()
    image.save(raw, format="PNG")
    logo = normalize_white_label_logo(raw.getvalue())
    assert logo.startswith(b"\x89PNG")

    panel = {"brand_display_name": "Hela Beauty", "brand_url": "https://helabeauty.com"}
    pdf = build_white_label_analysis_pdf(
        panel,
        [],
        lang="es",
        agency_name="Agencia Norte",
        agency_logo=logo,
    )
    assert pdf.startswith(b"%PDF")
    assert b"Agencia Norte" in pdf
    assert b"Hela Beauty" in pdf
    assert b"CreceRank" not in pdf
    assert b"ReportLab" not in pdf


def test_pdf_language_follows_the_analyzed_country():
    panel = {"brand_display_name": "Hela Beauty", "brand_url": "https://helabeauty.com"}
    united_states = build_white_label_analysis_pdf(panel, [], lang="es", country_iso="US")
    brazil = build_white_label_analysis_pdf(panel, [], lang="es", country_iso="BR")
    argentina = build_white_label_analysis_pdf(panel, [], lang="en", country_iso="AR")
    assert b"AI visibility report" in united_states
    assert b"visibilidade" in brazil
    assert b"Informe de visibilidad en IA" in argentina


def test_cited_sources_are_the_ten_most_cited_domains():
    sources = []
    for i in range(15):
        sources.append({
            "url": f"https://site{i}.example/page",
            "label": f"Site {i}",
            "relevance_meta": {"citations_domain_scan": 100 - i, "citations_url": 1},
        })
    sources.append({
        "url": "https://site0.example/other",
        "relevance_meta": {"citations_domain_scan": 100, "citations_url": 40},
    })
    top = top_source_domains(sources, limit=10)
    assert len(top) == 10
    assert top[0]["domain"] == "site0.example"
    assert top[0]["citations"] == 100
    assert top[-1]["domain"] == "site9.example"
