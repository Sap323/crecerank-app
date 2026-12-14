"""Catálogo, cupo y una pasada de cosecha sin llamar a Cloro."""

import os
from datetime import datetime, timedelta, timezone

from app.corpus.catalog import credits_per_rubro, match_rubro, primary_rubro_count, prompt_text, seed_catalog
from app.corpus.catalog_data import EMPRESA, ESCUELA, PRODUCTO, SERVICIO, rubro_rows
from app.corpus.constants import CITIES, CREDITS_BY_PROVIDER, TEMPLATES
from app.corpus.database import CorpusBase, corpus_session, get_corpus_engine, reset_corpus_engine
from app.corpus.extract import extract_empresas
from app.corpus.harvest import (
    ensure_cell,
    ensure_harvest,
    finish_task,
    harvest_tick,
    select_pending,
)
from app.corpus.manual import ManualBusy, estimate_scope, manual_view, month_estimate, start_manual
from app.corpus.lookup import lookup_latest_prompt
from app.corpus.models import (
    CorpusCity,
    CorpusEmpresa,
    CorpusManualRun,
    CorpusPrompt,
    CorpusRanking,
    CorpusRubro,
    CorpusTask,
)
from app.corpus.window import cycle_start, daily_credit_budget, days_left_in_month, in_night_shift, spend_room
from app.database import Base


_PREV_CORPUS_URL = None


def setup_module():
    global _PREV_CORPUS_URL
    _PREV_CORPUS_URL = os.environ.get("CORPUS_DATABASE_URL")
    os.environ["CORPUS_DATABASE_URL"] = "sqlite:///:memory:"
    reset_corpus_engine()
    CorpusBase.metadata.create_all(get_corpus_engine())
    session = corpus_session()
    try:
        seed_catalog(session)
    finally:
        session.close()


def teardown_module():
    if _PREV_CORPUS_URL is None:
        os.environ.pop("CORPUS_DATABASE_URL", None)
    else:
        os.environ["CORPUS_DATABASE_URL"] = _PREV_CORPUS_URL
    reset_corpus_engine()


def test_catalog_size_and_credits():
    assert len(CITIES) == 9
    assert len({country for *_, country, _sort in CITIES}) == 3
    assert all(sum(1 for row in CITIES if row[2] == country) == 3 for country in ("ES", "MX", "UY"))
    assert len(TEMPLATES) == 3
    assert primary_rubro_count() == 120
    assert sum(1 for row in rubro_rows() if row["backlog"]) == 12
    assert credits_per_rubro() == 864
    assert 120 * 864 == 103_680
    labels = [row["label"] for row in rubro_rows()]
    assert len(labels) == len(set(labels))


def test_main_metadata_does_not_include_corpus():
    import app.auth.models  # noqa: F401
    import app.billing.models  # noqa: F401
    import app.dashboard.models  # noqa: F401
    import app.setup.models  # noqa: F401

    assert "corpus_cities" not in Base.metadata.tables
    assert "corpus_rankings" in CorpusBase.metadata.tables


def test_night_shift_starts_at_23_uruguay():
    # 23:00 UY = 02:00 UTC. 08:00 UY = 11:00 UTC.
    assert in_night_shift(datetime(2026, 10, 13, 2, 0, tzinfo=timezone.utc))
    assert in_night_shift(datetime(2026, 10, 13, 5, 0, tzinfo=timezone.utc))
    assert not in_night_shift(datetime(2026, 10, 13, 1, 59, tzinfo=timezone.utc))
    assert not in_night_shift(datetime(2026, 10, 13, 11, 0, tzinfo=timezone.utc))
    assert not in_night_shift(datetime(2026, 10, 12, 15, 0, tzinfo=timezone.utc))


def test_window_and_spend_room():
    assert days_left_in_month(datetime(2026, 10, 12, tzinfo=timezone.utc)) == 20
    assert days_left_in_month(datetime(2026, 10, 31, tzinfo=timezone.utc)) == 1
    assert cycle_start(datetime(2026, 10, 5, tzinfo=timezone.utc)) == datetime(2026, 9, 8, tzinfo=timezone.utc)
    assert cycle_start(datetime(2026, 10, 10, tzinfo=timezone.utc)) == datetime(2026, 10, 8, tzinfo=timezone.utc)
    moment = datetime(2026, 10, 21, 20, tzinfo=timezone.utc)
    assert spend_room(credits_spent=0, customer_credits=None, now=moment) == 115_000
    # 14 días del ciclo, 17 por delante: reserva ese ritmo y el piso de 25.000.
    room = spend_room(credits_spent=10_000, customer_credits=14_000, now=moment)
    assert room == 250_000 - 14_000 - 10_000 - 17_000 - 25_000
    assert daily_credit_budget(moment, 10_000, 14_000) == room // 18
    assert spend_room(credits_spent=20_000, customer_credits=140_000, now=moment) == 0
    assert daily_credit_budget(moment, 20_000, 140_000) == 0


def test_match_rubro_and_prompt_text():
    session = corpus_session()
    try:
        rubros = session.query(CorpusRubro).all()
        found = match_rubro(["implantes dentales"], rubros)
        assert found is not None
        assert found.label == "implantes dentales"
        text = prompt_text(found.label, "mejores", "Madrid")
        assert text == "¿Cuáles son los mejores profesionales que hagan implantes dentales en Madrid?"
        assert match_rubro(["cerrajeria"], rubros) is None
    finally:
        session.close()


def test_extract_empresas_prefiere_ficha_y_dominio():
    found = extract_empresas(
        text="1. **Clínica Norte** es una opción\n2. Un párrafo largo que no es un nombre de empresa porque tiene demasiadas palabras",
        sources=[
            {"label": "Wikipedia", "url": "https://es.wikipedia.org/wiki/Hotel"},
            {"label": "Clínica Sol", "url": "https://www.clinicasol.es/madrid"},
        ],
        extracts={"map": [{"name": "Clínica Sol", "website": "https://clinicasol.es"}]},
    )
    names = [row["nombre"] for row in found]
    assert "Clínica Sol" in names
    assert "Wikipedia" not in names
    sol = next(row for row in found if row["nombre"] == "Clínica Sol")
    assert sol["dominio"] == "clinicasol.es"
    assert sol["posicion"] == 1
    assert "Clínica Norte" in names


def test_madrid_first_and_ranking_lookup():
    session = corpus_session()
    try:
        harvest = ensure_harvest(session, "2026-10")
        pending = select_pending(session, harvest, 6, backlog=False)
        assert len(pending) == 6
        prompt = session.get(CorpusPrompt, pending[0].prompt_id)
        assert prompt.city_slug == "madrid"
        assert prompt.rubro_slug == "implantes-dentales"
        tasks = (
            session.query(CorpusTask)
            .filter(CorpusTask.harvest_id == harvest.id, CorpusTask.prompt_id == prompt.id)
            .all()
        )
        assert len(tasks) == 6
        for task in tasks:
            finish_task(
                session,
                harvest,
                task,
                {
                    "success": True,
                    "text": "1. **Clínica Sol**\n",
                    "sources": [{"label": "Clínica Sol", "url": "https://clinicasol.es"}],
                    "cloro_extracts": {},
                },
                reported_credits=CREDITS_BY_PROVIDER[task.provider],
            )
        session.commit()
        assert harvest.credits_spent == 7 + 7 + 5 + 5 + 4 + 4
        empresas = session.query(CorpusEmpresa).all()
        assert any(row.dominio == "clinicasol.es" for row in empresas)
        latest = session.query(CorpusRanking).filter(CorpusRanking.is_latest.is_(True)).all()
        assert len(latest) == 1
        assert latest[0].periodo == "2026-10"
    finally:
        session.close()

    snap = lookup_latest_prompt(
        "ES",
        "¿Cuáles son los mejores profesionales que hagan implantes dentales en Madrid?",
    )
    assert snap is not None
    assert snap["periodo_label"] == "octubre 2026"
    assert len(snap["runs"]) == 6
    assert lookup_latest_prompt("MX", "¿Cuáles son los mejores implantes dentales en Madrid?") is None


def _answer():
    return {"success": True, "text": "1. **Clínica Sol**\n", "sources": [], "cloro_extracts": {}}


def test_closes_at_four_and_finishes_the_closest_first():
    session = corpus_session()
    try:
        harvest = ensure_harvest(session, "2026-10")
        started = select_pending(session, harvest, 6, backlog=False)
        behind_id = started[0].prompt_id
        finish_task(session, harvest, started[0], _answer(), reported_credits=4)
        session.commit()

        ahead = (
            session.query(CorpusTask)
            .filter(
                CorpusTask.harvest_id == harvest.id,
                CorpusTask.status == "pending",
                CorpusTask.prompt_id != behind_id,
            )
            .order_by(CorpusTask.prompt_id, CorpusTask.provider, CorpusTask.run_index)
            .all()
        )
        ahead_id = ahead[0].prompt_id
        for task in [row for row in ahead if row.prompt_id == ahead_id][:3]:
            finish_task(session, harvest, task, _answer(), reported_credits=4)
        session.commit()
        prompt = session.get(CorpusPrompt, ahead_id)
        ranking_query = session.query(CorpusRanking).filter_by(
            city_slug=prompt.city_slug,
            rubro_slug=prompt.rubro_slug,
            template_slug=prompt.template_slug,
        )
        assert ranking_query.count() == 0
        focused = select_pending(session, harvest, 6, backlog=False)
        assert focused
        assert {task.prompt_id for task in focused} == {ahead_id}
        finish_task(session, harvest, focused[0], _answer(), reported_credits=4)
        session.commit()
        ranking = ranking_query.one()
        assert sum(1 for run in ranking.payload["runs"] if run["success"]) == 4
        assert session.query(CorpusTask).filter_by(prompt_id=ahead_id, status="pending").count() == 0

        behind = select_pending(session, harvest, 6, backlog=False)
        assert behind[0].prompt_id == behind_id
        for task in behind[:3]:
            finish_task(session, harvest, task, _answer(), reported_credits=4)
        session.commit()
        assert session.query(CorpusTask).filter_by(prompt_id=behind_id, status="pending").count() == 0
    finally:
        session.close()


def test_priority_cell_is_first():
    session = corpus_session()
    try:
        harvest = ensure_harvest(session, "2026-10")
        harvest.priority_cells = ["maldonado|implantes-dentales"]
        session.commit()
        first = select_pending(session, harvest, 1, backlog=False)[0]
        prompt = session.get(CorpusPrompt, first.prompt_id)
        assert prompt.city_slug == "maldonado"
        assert prompt.rubro_slug == "implantes-dentales"
    finally:
        session.close()


def test_daily_cap_stops_new_submits():
    os.environ["CORPUS_DAILY_CREDITS"] = "0"
    calls = {"submit": 0}

    def submit(items):
        calls["submit"] += 1
        return {"ok": True, "results": [{"success": True, "task": {"id": str(i)}} for i, _ in enumerate(items)]}

    try:
        outcome = harvest_tick(
            now=datetime(2026, 10, 13, 2, 30, tzinfo=timezone.utc),
            submit=submit,
            poll=lambda _task_id: {"terminal": False},
            scan_active=lambda: False,
            customer_credits=lambda _start: None,
        )
    finally:
        os.environ.pop("CORPUS_DAILY_CREDITS", None)
    assert outcome == "day_done"
    assert calls["submit"] == 0


def test_tick_does_not_call_cloro_outside_window_or_when_paused():
    calls = {"submit": 0}

    def submit(items):
        calls["submit"] += 1
        return {"ok": True, "results": [{"success": True, "task": {"id": str(i)}} for i, _ in enumerate(items)]}

    paused = harvest_tick(
        now=datetime(2026, 10, 13, 2, 30, tzinfo=timezone.utc),
        submit=submit,
        poll=lambda _task_id: {"terminal": False},
        scan_active=lambda: True,
        customer_credits=lambda _start: None,
    )
    assert paused == "paused"
    assert calls["submit"] == 0

    before = harvest_tick(
        now=datetime(2026, 10, 12, 20, 0, tzinfo=timezone.utc),
        submit=submit,
        poll=lambda _task_id: {"terminal": False},
        scan_active=lambda: False,
        customer_credits=lambda _start: None,
    )
    assert before == "outside"
    assert calls["submit"] == 0


def test_seed_replaces_retired_uruguay_cities():
    session = corpus_session()
    try:
        session.connection().exec_driver_sql("PRAGMA foreign_keys=ON")
        session.add(CorpusCity(slug="salto", name="Salto", country_iso="UY", sort_order=9))
        session.add(CorpusCity(slug="ciudad-de-la-costa", name="Ciudad de la Costa", country_iso="UY", sort_order=10))
        session.flush()
        session.add(
            CorpusPrompt(
                id="retired-costa",
                city_slug="ciudad-de-la-costa",
                rubro_slug="implantes-dentales",
                template_slug="mejores",
                country_iso="UY",
                text="implantes en la costa",
                text_norm="implantes en la costa",
            )
        )
        session.commit()
        seed_catalog(session)
        slugs = {row.slug for row in session.query(CorpusCity).all()}
        leftover = (
            session.query(CorpusPrompt).filter(CorpusPrompt.city_slug == "ciudad-de-la-costa").count()
        )
    finally:
        session.close()
    assert leftover == 0
    assert "salto" not in slugs
    assert "ciudad-de-la-costa" not in slugs
    assert {"montevideo", "maldonado", "canelones"} <= slugs


def test_manual_estimate_is_one_cell_and_month_is_the_grid():
    trial = estimate_scope(len(TEMPLATES))
    month = month_estimate()
    assert trial["prompts"] == 3
    assert trial["tasks"] == 18
    assert trial["credits"] == 96
    assert trial["minutes_low"] < trial["minutes_high"]
    assert month["cities"] == 9
    assert month["rubros"] == 120
    assert month["credits"] == 103_680
    assert month["daily_credits"] < month["credits"]
    assert month["daily_hours_low"] <= month["daily_hours_high"]
    assert month["daily_hours_high"] <= 6


def test_open_manual_run_blocks_the_button_and_a_dead_one_clears():
    session = corpus_session()
    try:
        session.add(
            CorpusManualRun(
                id="run-open",
                city_slug="montevideo",
                rubro_slug="implantes-dentales",
                status="running",
                estimate_seconds=480,
                started_at=datetime.now(timezone.utc),
            )
        )
        session.commit()
        view = manual_view()
        assert view["running"] is True
        assert view["started_at"]
        assert view["remaining_seconds"] is not None
        try:
            start_manual("montevideo", "implantes-dentales")
            raised = False
        except ManualBusy:
            raised = True
        assert raised is True
        row = session.get(CorpusManualRun, "run-open")
        row.started_at = datetime.now(timezone.utc) - timedelta(seconds=45)
        session.commit()
        cleared = manual_view()
    finally:
        session.close()
    assert cleared["running"] is False


def test_manual_tick_outside_window_submits_only_that_cell():
    sent = []

    def submit(items):
        sent.extend(items)
        return {
            "ok": True,
            "results": [{"success": True, "task": {"id": f"t{i}"}} for i, _item in enumerate(items)],
        }

    moment = datetime(2026, 10, 12, tzinfo=timezone.utc)
    session = corpus_session()
    try:
        ensure_cell(session, "2026-10", "maldonado", "implantes-dentales")
    finally:
        session.close()
    outcome = harvest_tick(
        now=moment,
        force=True,
        only_cells=["maldonado|implantes-dentales"],
        submit=submit,
        poll=lambda _task_id: {"terminal": False},
        scan_active=lambda: False,
        customer_credits=lambda _start: None,
    )
    assert outcome == "working"
    assert sent
    assert len(sent) <= 6
    session = corpus_session()
    try:
        rows = (
            session.query(CorpusPrompt.text)
            .join(CorpusTask, CorpusTask.prompt_id == CorpusPrompt.id)
            .filter(CorpusTask.status == "submitted")
            .all()
        )
    finally:
        session.close()
    assert rows
    assert all("Maldonado" in text for (text,) in rows)


def test_questions_ask_for_a_company():
    labels = {row["label"] for row in rubro_rows()}
    frames = (SERVICIO, PRODUCTO, EMPRESA, ESCUELA)
    assert set().union(*frames) <= labels
    assert not any(left & right for i, left in enumerate(frames) for right in frames[i + 1 :])
    assert prompt_text("implantes dentales", "mejores", "Montevideo") == (
        "¿Cuáles son los mejores profesionales que hagan implantes dentales en Montevideo?"
    )
    assert prompt_text("implantes dentales", "recomiendame", "Montevideo") == (
        "Recomiéndame empresas que hagan implantes dentales en Montevideo"
    )
    assert prompt_text("audífonos", "mejores", "Montevideo") == "¿Dónde puedo comprar audífonos en Montevideo?"
    assert prompt_text("audífonos", "recomiendame", "Montevideo") == (
        "Recomiéndame empresas que vendan audífonos en Montevideo"
    )
    assert prompt_text("pianos", "recomiendame", "Montevideo") == (
        "Recomiéndame empresas que vendan pianos en Montevideo"
    )
    assert prompt_text("pianos", "top10", "Montevideo") == "Recomiéndame escuelas de pianos en Montevideo"
    assert prompt_text("hoteles", "mejores", "Montevideo") == "¿Cuáles son los mejores hoteles en Montevideo?"


def test_rewritten_question_drops_the_old_answers():
    session = corpus_session()
    try:
        seed_catalog(session)
        prompt = (
            session.query(CorpusPrompt)
            .filter_by(city_slug="madrid", rubro_slug="audifonos", template_slug="mejores")
            .one()
        )
        expected = prompt.text
        prompt.text = "¿Cuáles son los mejores audífonos en Madrid?"
        harvest = ensure_harvest(session, "2026-10")
        task = (
            session.query(CorpusTask)
            .filter_by(harvest_id=harvest.id, prompt_id=prompt.id)
            .first()
        )
        task.status = "done"
        task.success = True
        task.response_text = "1. Centro Auditivo"
        session.add(
            CorpusRanking(
                country_iso="ES",
                rubro_slug="audifonos",
                city_slug="madrid",
                template_slug="mejores",
                periodo="2026-10",
                prompt_text=prompt.text,
                text_norm="cuales son los mejores audifonos en madrid?",
                is_latest=True,
                payload={"runs": []},
            )
        )
        session.commit()
        seed_catalog(session)
        session.expire_all()
        prompt = session.get(CorpusPrompt, prompt.id)
        task = session.get(CorpusTask, task.id)
        rankings = (
            session.query(CorpusRanking)
            .filter_by(city_slug="madrid", rubro_slug="audifonos", template_slug="mejores")
            .count()
        )
    finally:
        session.close()
    assert prompt.text == expected
    assert "audífonos" in prompt.text
    assert "mejores audífonos" not in prompt.text
    assert task.status == "pending"
    assert not task.response_text
    assert rankings == 0
