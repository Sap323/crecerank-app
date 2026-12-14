"""Resumen y CSV del corpus para testing."""

import os

from app.corpus.database import CorpusBase, corpus_session, get_corpus_engine, reset_corpus_engine
from app.corpus.models import (
    CorpusAparicion,
    CorpusCity,
    CorpusEmpresa,
    CorpusHarvest,
    CorpusPrompt,
    CorpusRanking,
    CorpusRubro,
    CorpusTask,
    CorpusTemplate,
)
from app.corpus.report import csv_chunks, iter_apariciones, summary_for


_PREV_CORPUS_URL = None


def setup_module():
    global _PREV_CORPUS_URL
    _PREV_CORPUS_URL = os.environ.get("CORPUS_DATABASE_URL")
    os.environ["CORPUS_DATABASE_URL"] = "sqlite:///:memory:"
    reset_corpus_engine()
    CorpusBase.metadata.create_all(get_corpus_engine())
    session = corpus_session()
    try:
        session.add(CorpusCity(slug="madrid", name="Madrid", country_iso="ES", sort_order=0))
        session.add(
            CorpusRubro(
                slug="implantes-dentales",
                label="implantes dentales",
                group_name="salud",
                sort_order=0,
                aliases=[],
            )
        )
        session.add(CorpusTemplate(slug="mejores", text_template="¿Cuáles son los mejores {rubro} en {ciudad}?", sort_order=0))
        session.add(
            CorpusPrompt(
                id="prompt-1",
                city_slug="madrid",
                rubro_slug="implantes-dentales",
                template_slug="mejores",
                country_iso="ES",
                text="¿Cuáles son los mejores implantes dentales en Madrid?",
                text_norm="cuales son los mejores implantes dentales en madrid?",
            )
        )
        session.add(
            CorpusHarvest(
                id="harvest-1",
                periodo="2026-10",
                status="running",
                credits_spent=7,
                priority_cells=[],
            )
        )
        session.add(
            CorpusTask(
                id="task-1",
                harvest_id="harvest-1",
                prompt_id="prompt-1",
                provider="chatgpt",
                run_index=1,
                status="done",
                success=True,
                credits_charged=7,
                response_text="1. Clínica Norte",
            )
        )
        session.add(
            CorpusEmpresa(
                id="empresa-1",
                country_iso="ES",
                city_slug="madrid",
                nombre="Clínica Norte",
                nombre_norm="clinica norte",
                dominio="clinicanorte.es",
            )
        )
        session.add(
            CorpusAparicion(
                id="ap-1",
                harvest_id="harvest-1",
                task_id="task-1",
                empresa_id="empresa-1",
                rubro_slug="implantes-dentales",
                city_slug="madrid",
                provider="chatgpt",
                run_index=1,
                posicion=1,
                periodo="2026-10",
            )
        )
        session.add(
            CorpusRanking(
                id="rank-1",
                country_iso="ES",
                rubro_slug="implantes-dentales",
                city_slug="madrid",
                template_slug="mejores",
                periodo="2026-10",
                prompt_text="¿Cuáles son los mejores implantes dentales en Madrid?",
                text_norm="cuales son los mejores implantes dentales en madrid?",
                is_latest=True,
                payload={},
            )
        )
        session.commit()
    finally:
        session.close()


def teardown_module():
    if _PREV_CORPUS_URL is None:
        os.environ.pop("CORPUS_DATABASE_URL", None)
    else:
        os.environ["CORPUS_DATABASE_URL"] = _PREV_CORPUS_URL
    reset_corpus_engine()


def test_summary_counts_one_closed_prompt():
    session = corpus_session()
    try:
        data = summary_for(session, periodo="2026-10", country="ES")
    finally:
        session.close()
    assert data["available"] is True
    assert data["harvest"]["credits_spent"] == 7
    assert data["harvest"]["tasks_done"] == 1
    assert data["harvest"]["prompts_closed"] == 1
    assert data["by_city"][0]["name"] == "Madrid"
    assert data["by_city"][0]["empresas"] == 1
    assert data["by_city"][0]["prompts_closed"] == 1
    assert data["closed_prompts"] == []
    assert data["top_empresas"][0]["nombre"] == "Clínica Norte"
    assert data["top_empresas"][0]["mejor_posicion"] == 1
    assert data["by_provider"][0]["provider"] == "chatgpt"


def test_city_lists_its_closed_prompts():
    session = corpus_session()
    try:
        session.add(CorpusCity(slug="barcelona", name="Barcelona", country_iso="ES", sort_order=1))
        session.add(
            CorpusRanking(
                id="rank-2",
                country_iso="ES",
                rubro_slug="implantes-dentales",
                city_slug="barcelona",
                template_slug="mejores",
                periodo="2026-10",
                prompt_text="¿Cuáles son los mejores implantes dentales en Barcelona?",
                text_norm="cuales son los mejores implantes dentales en barcelona?",
                is_latest=True,
                payload={},
            )
        )
        session.commit()
        madrid = summary_for(session, periodo="2026-10", city="madrid")
        overview = summary_for(session, periodo="2026-10")
        session.query(CorpusRanking).filter(CorpusRanking.id == "rank-2").delete()
        session.query(CorpusCity).filter(CorpusCity.slug == "barcelona").delete()
        session.commit()
    finally:
        session.close()
    assert madrid["harvest"]["prompts_closed"] == 1
    assert madrid["closed_prompts"] == [
        {
            "text": "¿Cuáles son los mejores implantes dentales en Madrid?",
            "rubro": "implantes dentales",
            "template": "mejores",
        }
    ]
    assert [row["slug"] for row in overview["by_city"]] == ["madrid", "barcelona"]
    assert overview["by_city"][1]["prompts_closed"] == 1
    assert overview["by_city"][1]["empresas"] == 0
    assert overview["closed_prompts"] == []


def test_apariciones_csv_includes_company():
    session = corpus_session()
    try:
        chunks = b"".join(csv_chunks(
            ["empresa", "ciudad", "posicion"],
            iter_apariciones(session, "2026-10"),
        ))
    finally:
        session.close()
    text = chunks.decode("utf-8-sig")
    assert "Clínica Norte" in text
    assert "Madrid" in text
