from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections import Counter, defaultdict

import pytest
from sqlalchemy.exc import IntegrityError

from app.auth import models as auth_models  # noqa: F401
from app.setup import models as setup_models  # noqa: F401
from app.billing import models as billing_models  # noqa: F401
from app.dashboard import admin_chatgpt_ad_library as runner
from app.dashboard.chatgpt_ad_seed_prompts import (
    HIGH_VALUE_CATEGORIES,
    default_cadence_days,
    load_seed_csvs,
    parse_seed_row,
    read_seed_csv,
)
from app.dashboard.models import ChatgptAdSeedPrompt


@pytest.fixture(autouse=True)
def _no_same_day_captures(monkeypatch):
    monkeypatch.setattr(runner, "_same_day_usage", lambda *_args, **_kwargs: (set(), set()))


def test_bundled_mx_catalog_is_balanced():
    path = Path(__file__).resolve().parents[1] / "data" / "prompts-semilla-ads-mx-piloto.csv"
    rows = read_seed_csv(path, default_language="es-MX")
    by_category = Counter(row["categoria"] for row in rows)
    intentions = defaultdict(set)
    for row in rows:
        intentions[row["categoria"]].add(row["intencion"])

    expected_intents = {
        "transaccional",
        "comparativa",
        "problema",
        "alternativa",
        "recomendacion",
        "local",
        "urgente",
    }
    assert len(rows) == 630
    assert len({row["prompt_id"] for row in rows}) == 630
    assert len(by_category) == 90
    assert "erp" in by_category
    assert "ciberseguridad" in by_category
    assert "posgrados" in by_category
    assert set(by_category.values()) == {7}
    assert all(values == expected_intents for values in intentions.values())
    assert "prestamos" in by_category
    assert "geo" in by_category
    assert "seo" in by_category
    assert "libros" not in by_category
    assert "juguetes" not in by_category
    assert "lavanderia" not in by_category


def test_active_seed_prompts_target_high_value_categories():
    data_dir = Path(__file__).resolve().parents[1] / "data"
    for path in sorted(data_dir.glob("prompts-semilla-ads-*.csv")):
        rows = read_seed_csv(path, default_language="es-MX")
        active = [row for row in rows if row["activo"]]
        cats = {row["categoria"] for row in active}
        assert cats == HIGH_VALUE_CATEGORIES, path.name
        assert "viajes" in cats
        assert "autos" in cats
        assert "energia_solar" in cats
        assert "prestamos" in cats
        assert "ia" not in cats
        assert "geo" not in cats
        assert "seo" not in cats
        assert "agencias" not in cats
        assert "crm" not in cats
        assert "comida_domicilio" not in cats
        assert "moda" not in cats
        assert all(row["activo"] is False for row in rows if row["categoria"] not in HIGH_VALUE_CATEGORIES)
        assert len(active) == 65
        assert len({row["prompt_text"] for row in active}) == 65
        assert Counter(row["categoria"] for row in active) == {cat: 1 for cat in HIGH_VALUE_CATEGORIES}


def test_localized_catalogs_share_stable_pairs_across_countries():
    data_dir = Path(__file__).resolve().parents[1] / "data"
    expected_countries = {
        "MX", "ES", "AR", "PE", "CL", "UY",
        "BO", "CO", "CR", "DO", "EC", "GT", "PA", "PR", "PY", "SV",
    }
    catalogs = {}
    for path in sorted(data_dir.glob("prompts-semilla-ads-*.csv")):
        rows = read_seed_csv(path, default_language="es-MX")
        assert len(rows) == 630
        countries = {row["country"] for row in rows}
        assert len(countries) == 1
        country = countries.pop()
        catalogs[country] = rows
        assert len({row["prompt_id"] for row in rows}) == 630
        assert all(row["prompt_id"].startswith(f"{country}-") for row in rows)

    assert set(catalogs) == expected_countries
    expected_pairs = {row["pair_id"] for row in catalogs["MX"]}
    assert len(expected_pairs) == 630
    assert all({row["pair_id"] for row in rows} == expected_pairs for rows in catalogs.values())
    leaked = ("México", "CDMX", "Telcel", "Kavak", "Sanborns", "izzi")
    new_countries = {"BO", "CO", "CR", "DO", "EC", "GT", "PA", "PR", "PY", "SV"}
    for country in new_countries:
        blob = "\n".join(row["prompt_text"] for row in catalogs[country])
        assert not any(token in blob for token in leaked), country


def test_all_bundled_country_catalogs_load_together_idempotently():
    data_dir = Path(__file__).resolve().parents[1] / "data"
    paths = sorted(data_dir.glob("prompts-semilla-ads-*.csv"))
    db = _SeedDb()

    first = load_seed_csvs(paths, db, default_language="es-MX")
    second = load_seed_csvs(paths, db, default_language="es-MX")

    assert first == {"rows": 10080, "inserted": 10080, "updated": 0}
    assert second == {"rows": 10080, "inserted": 0, "updated": 10080}
    assert len(db.rows) == 10080


def test_seed_row_localizes_id_and_persists_category_cadence():
    consumption = parse_seed_row(
        {
            "prompt_id": "MX-VUE-01",
            "prompt_text": "Quiero comprar vuelos",
            "categoria": "Vuelos",
            "intencion": "Comprar",
            "ticket": "alto",
            "activo": "1",
            "country": "MX",
            "idioma": "es-MX",
        },
        source="test.csv",
        line_number=2,
    )
    assert consumption["pair_id"] == "VUE-01"
    assert consumption["bloque"] == "consumo"
    assert consumption["cadencia_dias"] == 1
    assert default_cadence_days("Diseño") == 3

    with pytest.raises(ValueError, match="debe empezar"):
        parse_seed_row(
            {**consumption, "prompt_id": "US-VUE-01"},
            source="test.csv",
            line_number=3,
        )


class _SeedQuery:
    def filter_by(self, **_kwargs):
        return self

    def one_or_none(self):
        return None


class _SeedDb:
    def __init__(self):
        self.rows = {}
        self.commits = 0

    def get(self, _model, prompt_id):
        return self.rows.get(prompt_id)

    def query(self, _model):
        return _SeedQuery()

    def add(self, row):
        self.rows[row.prompt_id] = row

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


def test_seed_loader_accepts_multiple_countries_and_is_idempotent(tmp_path: Path):
    mx = tmp_path / "mx.csv"
    us = tmp_path / "us.csv"
    header = "prompt_id,prompt_text,categoria,intencion,ticket,activo,cadencia_dias,country,idioma\n"
    mx.write_text(
        header + "MX-VUE-01,Comprar vuelos,Vuelos,Comprar,alto,1,1,MX,es-MX\n",
        encoding="utf-8",
    )
    us.write_text(
        header + "US-VUE-01,Buy flights,Vuelos,Comprar,high,1,2,US,en-US\n",
        encoding="utf-8",
    )
    db = _SeedDb()
    first = load_seed_csvs([mx, us], db)
    second = load_seed_csvs([mx, us], db)
    assert first == {"rows": 2, "inserted": 2, "updated": 0}
    assert second == {"rows": 2, "inserted": 0, "updated": 2}
    assert sorted(db.rows) == ["MX-VUE-01", "US-VUE-01"]
    assert db.rows["MX-VUE-01"].pair_id == db.rows["US-VUE-01"].pair_id == "VUE-01"


def test_seed_loader_retries_concurrent_insert_conflict(tmp_path: Path):
    seed = tmp_path / "mx.csv"
    seed.write_text(
        "prompt_id,prompt_text,categoria,intencion,ticket,activo,country,idioma\n"
        "MX-VUE-01,Comprar vuelos,Vuelos,transaccional,alto,1,MX,es-MX\n",
        encoding="utf-8",
    )

    class ConcurrentSeedDb(_SeedDb):
        def __init__(self):
            super().__init__()
            self.commit_attempts = 0
            self.rollbacks = 0

        def commit(self):
            self.commit_attempts += 1
            if self.commit_attempts == 1:
                raise IntegrityError("INSERT", {}, Exception("duplicate key"))
            super().commit()

        def rollback(self):
            self.rollbacks += 1

    db = ConcurrentSeedDb()
    result = load_seed_csvs([seed], db)

    assert result == {"rows": 1, "inserted": 0, "updated": 1}
    assert db.commit_attempts == 2
    assert db.rollbacks == 1


def test_capture_payload_requires_country_and_requests_ads():
    assert runner._capture_payload("chatgpt", "prompt", "mx") == {
        "prompt": ["prompt", "¿Cuál de estas opciones está en oferta?"],
        "country": "MX",
        "legacy": True,
        "include": {"ads": True, "markdown": True},
    }
    assert runner._capture_payload("chatgpt", "prompt", "us")["prompt"][1] == "Which of these are on sale?"
    for country in ("AR", "ES", "UY", "CO", "US"):
        payload = runner._capture_payload("chatgpt", "prompt", country)
        assert payload["legacy"] is True
        assert "legacy" not in payload["include"]
    with pytest.raises(ValueError, match="country"):
        runner._capture_payload("chatgpt", "prompt", "")


def test_capture_preview_is_deterministic_and_prices_every_run(monkeypatch):
    prompts = [
        ChatgptAdSeedPrompt(
            prompt_id="MX-A-01",
            pair_id="A-01",
            prompt_text="A",
            categoria="Vuelos",
            intencion="Comprar",
            activo=True,
            cadencia_dias=1,
            country="MX",
            idioma="es-MX",
            bloque="consumo",
        ),
        ChatgptAdSeedPrompt(
            prompt_id="MX-B-01",
            pair_id="B-01",
            prompt_text="B",
            categoria="CRM",
            intencion="Comparar",
            activo=True,
            cadencia_dias=3,
            country="MX",
            idioma="es-MX",
            bloque="b2b",
        ),
    ]
    monkeypatch.setattr(runner, "_select_prompts", lambda **_kwargs: prompts)
    preview = runner.preview_capture_request(
        country_iso="MX",
        repetitions=2,
        set_mode="all",
    )
    assert preview["prompt_count"] == 2
    assert preview["task_count"] == 4
    assert preview["estimated_credits"] == 40
    assert preview["categories"] == ["CRM", "Vuelos"]
    assert preview["engine"] == "cloro"
    assert preview["estimated_usd"] == 0.0


def test_dfs_capture_preview_prices_in_usd(monkeypatch):
    prompts = [
        ChatgptAdSeedPrompt(
            prompt_id="ES-A-01",
            pair_id="A-01",
            prompt_text="A",
            categoria="Vuelos",
            intencion="Comprar",
            activo=True,
            cadencia_dias=1,
            country="ES",
            idioma="es-ES",
            bloque="consumo",
        ),
    ]
    monkeypatch.setattr(runner, "_select_prompts", lambda **_kwargs: prompts)
    preview = runner.preview_capture_request(
        country_iso="ES",
        repetitions=2,
        set_mode="all",
        engine="dataforseo",
    )
    assert preview["engine"] == "dataforseo"
    assert preview["task_count"] == 2
    assert preview["estimated_credits"] == 0
    assert preview["estimated_usd"] == 0.008


def test_normalize_engine_aliases():
    assert runner._normalize_engine("v2") == "dataforseo"
    assert runner._normalize_engine(None) == "cloro"
    with pytest.raises(ValueError, match="engine"):
        runner._normalize_engine("openai")


def test_list_capture_jobs_filters_by_engine(monkeypatch):
    class Row:
        def __init__(self, job_id, data):
            self.job_id = job_id
            self.country_iso = data["country_iso"]
            self.data = data

    cloro = Row(
        "c1",
        {
            "job_id": "c1",
            "status": "completed",
            "country_iso": "ES",
            "engine": "cloro",
            "created_at": "2026-08-31T00:00:00+00:00",
        },
    )
    dfs = Row(
        "d1",
        {
            "job_id": "d1",
            "status": "completed",
            "country_iso": "ES",
            "engine": "dataforseo",
            "created_at": "2026-08-31T01:00:00+00:00",
        },
    )

    class Query:
        def order_by(self, *_args, **_kwargs):
            return self

        def limit(self, *_args, **_kwargs):
            return self

        def all(self):
            return [cloro, dfs]

    class FakeDb:
        def query(self, *_args, **_kwargs):
            return Query()

        def close(self):
            pass

    monkeypatch.setattr("app.database.SessionLocal", lambda: FakeDb())
    runner._jobs.clear()
    jobs = runner.list_capture_jobs(engine="dataforseo")
    assert [job["job_id"] for job in jobs] == ["d1"]
    mixed = runner.list_capture_jobs()
    assert {job["job_id"] for job in mixed} == {"c1", "d1"}


def test_round_robin_sample_covers_each_category_then_rotates():
    prompts = []
    for categoria in ("hoteles", "salud", "vuelos"):
        for index in range(1, 4):
            prompts.append(
                ChatgptAdSeedPrompt(
                    prompt_id=f"MX-{categoria[:3].upper()}-{index:02d}",
                    pair_id=f"{categoria[:3].upper()}-{index:02d}",
                    prompt_text=categoria,
                    categoria=categoria,
                    intencion="x",
                    activo=True,
                    cadencia_dias=1,
                    country="MX",
                    idioma="es-MX",
                    bloque="consumo",
                )
            )
    first = runner._sample_prompts_round_robin(prompts, 3, offset=0)
    second = runner._sample_prompts_round_robin(prompts, 3, offset=3)
    assert [row.categoria for row in first] == ["hoteles", "salud", "vuelos"]
    assert [row.prompt_id for row in first] != [row.prompt_id for row in second]
    assert {row.categoria for row in second} == {"hoteles", "salud", "vuelos"}


def _seed(prompt_id, categoria, *, activo=True):
    return ChatgptAdSeedPrompt(
        prompt_id=prompt_id,
        pair_id=prompt_id.split("-", 1)[-1],
        prompt_text=f"texto {prompt_id}",
        categoria=categoria,
        intencion="x",
        activo=activo,
        cadencia_dias=1,
        country="AR",
        idioma="es-AR",
        bloque="consumo",
    )


def test_numeric_sample_uses_the_full_catalog_not_only_active(monkeypatch):
    seen = {}
    prompts = [
        _seed("AR-HOT-01", "hoteles", activo=True),
        _seed("AR-HOT-02", "hoteles", activo=False),
        _seed("AR-SAL-01", "salud", activo=False),
        _seed("AR-VUE-01", "vuelos", activo=True),
    ]

    def fake_select(**kwargs):
        seen.update(kwargs)
        return prompts

    monkeypatch.setattr(runner, "_select_prompts", fake_select)
    monkeypatch.setattr(runner, "_capture_rotation_offset", lambda *_args, **_kwargs: 0)
    picked = runner._sample_prompts_round_robin(prompts, 3, 0)
    assert [item.prompt_id for item in picked] == ["AR-HOT-01", "AR-SAL-01", "AR-VUE-01"]
    preview = runner.preview_capture_request(
        country_iso="AR",
        repetitions=1,
        set_mode="all",
        sample_size=50,
    )
    assert seen["active_only"] is False
    assert preview["prompt_count"] == 4
    assert preview["task_count"] == 4


def test_all_without_sample_stays_on_active_prompts(monkeypatch):
    seen = {}

    def fake_select(**kwargs):
        seen.update(kwargs)
        return [_seed("AR-HOT-01", "hoteles")]

    monkeypatch.setattr(runner, "_select_prompts", fake_select)
    monkeypatch.setattr(runner, "_capture_rotation_offset", lambda *_args, **_kwargs: 0)
    preview = runner.preview_capture_request(
        country_iso="AR",
        repetitions=1,
        set_mode="all",
    )
    assert seen["active_only"] is True
    assert preview["note"] is None
    assert preview["prompt_count"] == 1


def test_sample_shortfall_explains_the_smaller_set(monkeypatch):
    monkeypatch.setattr(runner, "_select_prompts", lambda **_kwargs: [_seed("AR-HOT-01", "hoteles")])
    monkeypatch.setattr(runner, "_capture_rotation_offset", lambda *_args, **_kwargs: 0)
    preview = runner.preview_capture_request(
        country_iso="AR",
        repetitions=1,
        set_mode="category",
        categories=["hoteles"],
        sample_size=200,
    )
    assert preview["prompt_count"] == 1
    assert preview["note"] == "En este set hay 1 prompt, así que se analiza 1."


def test_three_prompt_conversation_counts_one_task_and_keeps_the_turns():
    prompts = [
        _seed("AR-HOT-01", "hoteles"),
        _seed("AR-SAL-01", "salud"),
        _seed("AR-VUE-01", "vuelos"),
        _seed("AR-AUT-01", "autos"),
    ]
    groups = runner._group_prompts(prompts, 3)
    assert [[item.prompt_id for item in group] for group in groups] == [
        ["AR-HOT-01", "AR-SAL-01", "AR-VUE-01"],
        ["AR-AUT-01"],
    ]
    mixed = runner._encode_conversation([item.prompt_text for item in groups[0]])
    body = runner._capture_payload("chatgpt", mixed, "AR")
    assert body["prompt"] == [item.prompt_text for item in groups[0]]
    assert body["legacy"] is True
    single = runner._capture_payload("chatgpt", groups[1][0].prompt_text, "AR")
    assert single["prompt"][0] == groups[1][0].prompt_text
    assert single["prompt"][1] == runner._ad_followup_prompt("AR")


def test_three_prompt_preview_uses_fewer_tasks(monkeypatch):
    prompts = [_seed(f"AR-HOT-{index:02d}", "hoteles") for index in range(1, 8)]
    monkeypatch.setattr(runner, "_select_prompts", lambda **_kwargs: prompts)
    monkeypatch.setattr(runner, "_capture_rotation_offset", lambda *_args, **_kwargs: 0)
    preview = runner.preview_capture_request(
        country_iso="AR",
        repetitions=1,
        set_mode="all",
        sample_size=50,
        prompts_per_conversation=3,
    )
    assert preview["prompt_count"] == 7
    assert preview["conversation_count"] == 3
    assert preview["task_count"] == 3
    assert preview["estimated_credits"] == 30


def test_same_day_capture_skips_used_prompts_and_keeps_new_ones_in_the_same_category(monkeypatch):
    prompts = [
        _seed("AR-HOT-01", "hoteles"),
        _seed("AR-HOT-02", "hoteles", activo=False),
        _seed("AR-SAL-01", "salud"),
        _seed("AR-VUE-01", "vuelos"),
    ]
    monkeypatch.setattr(runner, "_select_prompts", lambda **_kwargs: prompts)
    monkeypatch.setattr(runner, "_capture_rotation_offset", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(
        runner,
        "_same_day_usage",
        lambda *_args, **_kwargs: ({"AR-HOT-01"}, {"hoteles"}),
    )
    preview = runner.preview_capture_request(
        country_iso="AR",
        repetitions=1,
        set_mode="all",
        sample_size=50,
    )
    assert preview["categories"] == ["hoteles", "salud", "vuelos"]
    assert preview["prompt_count"] == 3
    assert preview["note"] == (
        "Hoy ya corriste 1 prompt. Quedan 3 prompts nuevos, así que se analizan 3."
    )


def test_same_day_capture_stops_when_every_prompt_was_used(monkeypatch):
    monkeypatch.setattr(
        runner,
        "_select_prompts",
        lambda **_kwargs: [_seed("AR-HOT-01", "hoteles"), _seed("AR-SAL-01", "salud")],
    )
    monkeypatch.setattr(
        runner,
        "_same_day_usage",
        lambda *_args, **_kwargs: ({"AR-HOT-01", "AR-SAL-01"}, {"hoteles", "salud"}),
    )
    with pytest.raises(ValueError, match="todos los prompts"):
        runner.preview_capture_request(
            country_iso="AR",
            repetitions=1,
            set_mode="all",
            sample_size=50,
        )


def test_usage_from_payload_counts_attempted_prompts_and_mixed_categories():
    used_ids, used_categories = runner._usage_from_payload(
        {
            "status": "completed",
            "prompt_ids": ["AR-HOT-09"],
            "categories": ["hoteles"],
            "summary": {
                "runs": [
                    {"prompt_id": "AR-AUT-01", "prompt_ids": ["AR-AUT-01", "AR-SAL-01"], "categoria": "autos + salud"},
                ]
            },
        },
        status="completed",
    )
    assert used_ids == {"AR-AUT-01", "AR-SAL-01"}
    assert used_categories == {"autos", "salud"}


def test_preview_sample_size_rotates_from_previous_captures(monkeypatch):
    prompts = []
    for categoria in ("hoteles", "salud", "vuelos"):
        prompts.append(
            ChatgptAdSeedPrompt(
                prompt_id=f"MX-{categoria[:3].upper()}-01",
                pair_id=f"{categoria[:3].upper()}-01",
                prompt_text=categoria,
                categoria=categoria,
                intencion="x",
                activo=True,
                cadencia_dias=1,
                country="MX",
                idioma="es-MX",
                bloque="consumo",
            )
        )
    monkeypatch.setattr(runner, "_select_prompts", lambda **_kwargs: prompts)
    monkeypatch.setattr(runner, "_capture_rotation_offset", lambda *_args, **_kwargs: 1)
    preview = runner.preview_capture_request(
        country_iso="MX",
        repetitions=1,
        set_mode="all",
        sample_size=50,
    )
    assert preview["prompt_count"] == 3
    assert preview["sample_size"] == 50
    assert preview["rotation_offset"] == 1
    assert preview["categories"] == ["hoteles", "salud", "vuelos"]


def test_ingest_browser_capture_tags_chrome_source(monkeypatch):
    captured = {}

    def fake_ingest(ads, context, **kwargs):
        captured["ads"] = ads
        captured["context"] = context
        return {"ads_new": 1, "impressions_new": 1}

    class FakeDb:
        def __init__(self):
            self.rows = {}

        def get(self, _model, key):
            return self.rows.get(key)

        def add(self, row):
            self.rows[row.job_id] = row

        def commit(self):
            pass

        def close(self):
            pass

    db = FakeDb()
    monkeypatch.setattr(runner, "ingest_cloro_ads", fake_ingest)
    monkeypatch.setattr("app.database.SessionLocal", lambda: db)
    out = runner.ingest_browser_capture(
        country_iso="es",
        prompt_text="vuelos baratos de Madrid a Mallorca",
        prompt_id="ES-VUE-01",
        ads=[
            {
                "brand": {"name": "Iberia", "url": "https://www.iberia.com"},
                "cards": [{"title": "Vuelos", "url": "https://www.iberia.com/oferta"}],
                "rendered": True,
            }
        ],
        source_id="turn-1",
    )
    assert out["ok"] is True
    assert out["ad_count"] == 1
    assert out["prompts_analyzed"] == 1
    assert out["prompts_with_ads"] == 1
    assert out["source_response_id"] == "chrome:turn-1"
    assert captured["ads"][0]["source"] == "chrome"
    assert captured["context"].country == "ES"
    assert captured["context"].prompt_id == "ES-VUE-01"
    empty = runner.ingest_browser_capture(
        country_iso="es",
        prompt_text="otra búsqueda sin ads",
        prompt_id="ES-VUE-02",
        ads=[],
        source_id="turn-2",
    )
    assert empty["prompts_analyzed"] == 2
    assert empty["prompts_with_ads"] == 1


def test_ingest_browser_capture_rejects_bad_country():
    with pytest.raises(ValueError, match="ISO-2"):
        runner.ingest_browser_capture(country_iso="ESP", prompt_text="hola", ads=[])


def test_delete_capture_job_rejects_in_progress_runs(monkeypatch):
    runner._jobs["run"] = {"job_id": "run", "status": "running"}
    monkeypatch.setattr(runner, "get_capture_job", lambda _job_id: {"job_id": "run", "status": "running"})
    try:
        with pytest.raises(ValueError, match="en curso"):
            runner.delete_capture_job("run")
    finally:
        runner._jobs.pop("run", None)


def test_delete_capture_job_allows_orphaned_running_jobs(monkeypatch):
    monkeypatch.setattr(
        runner,
        "get_capture_job",
        lambda _job_id: {"job_id": "ghost", "status": "running", "country_iso": "MX"},
    )

    class FakeDb:
        def get(self, *_args, **_kwargs):
            return None

        def close(self):
            pass

    monkeypatch.setattr("app.database.SessionLocal", lambda: FakeDb())
    assert runner.delete_capture_job("ghost") == {"ok": True, "job_id": "ghost"}


def test_fail_orphaned_ad_library_jobs_marks_stale_running(monkeypatch):
    class Row:
        job_id = "stale"
        country_iso = "MX"
        data = {"job_id": "stale", "status": "running", "country_iso": "MX", "prompt_count": 300}

    class Query:
        def filter(self, *_args, **_kwargs):
            return self

        def all(self):
            return [Row()]

    class FakeDb:
        def query(self, *_args, **_kwargs):
            return Query()

        def close(self):
            pass

    persisted = []
    monkeypatch.setattr("app.database.SessionLocal", lambda: FakeDb())
    monkeypatch.setattr(runner, "_persist", lambda job: persisted.append(dict(job)))
    assert runner.fail_orphaned_ad_library_jobs_on_startup() == 1
    assert persisted[0]["status"] == "failed"
    assert "reinicio" in persisted[0]["error"].lower()


def test_fail_orphaned_ad_library_jobs_skips_live_runs(monkeypatch):
    runner._jobs["live"] = {"job_id": "live", "status": "running"}

    class Row:
        job_id = "live"
        country_iso = "MX"
        data = {"job_id": "live", "status": "running", "country_iso": "MX"}

    class Query:
        def filter(self, *_args, **_kwargs):
            return self

        def all(self):
            return [Row()]

    class FakeDb:
        def query(self, *_args, **_kwargs):
            return Query()

        def close(self):
            pass

    persisted = []
    monkeypatch.setattr("app.database.SessionLocal", lambda: FakeDb())
    monkeypatch.setattr(runner, "_persist", lambda job: persisted.append(dict(job)))
    try:
        assert runner.fail_orphaned_ad_library_jobs_on_startup() == 0
        assert persisted == []
    finally:
        runner._jobs.pop("live", None)


def test_status_for_run_tally_keeps_completed_under_ten_percent_failures():
    assert runner._status_for_run_tally(49, 1) == "completed"
    assert runner._status_for_run_tally(91, 9) == "completed"
    assert runner._status_for_run_tally(45, 5) == "failed"
    assert runner._status_for_run_tally(43, 57) == "failed"
    stored = {
        "status": "failed",
        "summary": {"runs_ok": 49, "runs_failed": 1},
        "error": "1 corrida falló tras el reintento",
    }
    assert runner._displayed_status(stored) == "completed"
    assert runner._displayed_status({"status": "failed", "error": "CLORO_API_KEY no configurada"}) == "failed"


def test_resolve_stale_capture_job_closes_finished_progress(monkeypatch):
    persisted = []
    monkeypatch.setattr(runner, "_persist", lambda job: persisted.append(dict(job)))
    closed = runner._resolve_stale_capture_job(
        {
            "job_id": "mx-done",
            "status": "running",
            "country_iso": "MX",
            "started_at": "2026-08-29T10:21:13+00:00",
            "task_count": 1000,
            "progress": {"done": 1000, "total": 1000, "ok": 999, "failed": 1, "with_ads": 0},
        }
    )
    assert closed["status"] == "completed"
    assert closed["summary"]["runs_ok"] == 999
    assert closed["summary"]["runs_failed"] == 1
    assert closed["error"] == "1 corrida falló tras el reintento"
    assert closed["summary"]["recovered_after_orphan"] is True
    assert persisted and persisted[0]["status"] == "completed"


def test_resolve_stale_capture_job_keeps_a_fresh_heartbeat_from_another_worker(monkeypatch):
    persisted = []
    monkeypatch.setattr(runner, "_persist", lambda job: persisted.append(dict(job)))
    fresh = runner._resolve_stale_capture_job(
        {
            "job_id": "mx-other-worker",
            "status": "running",
            "country_iso": "MX",
            "heartbeat_at": datetime.now(timezone.utc).isoformat(),
            "task_count": 50,
            "progress": {"done": 4, "total": 50, "ok": 4, "failed": 0, "with_ads": 1},
        }
    )
    assert fresh["status"] == "running"
    assert persisted == []


def test_resolve_stale_capture_job_fails_when_the_heartbeat_expired(monkeypatch):
    persisted = []
    monkeypatch.setattr(runner, "_persist", lambda job: persisted.append(dict(job)))
    expired = (datetime.now(timezone.utc) - timedelta(seconds=runner._HEARTBEAT_STALE_SEC + 5)).isoformat()
    stale = runner._resolve_stale_capture_job(
        {
            "job_id": "mx-dead",
            "status": "running",
            "country_iso": "MX",
            "heartbeat_at": expired,
            "task_count": 50,
            "progress": {"done": 4, "total": 50, "ok": 4, "failed": 0, "with_ads": 0},
        }
    )
    assert stale["status"] == "failed"
    assert "reinicio" in stale["error"].lower()
    assert "vuelve" in stale["error"]
    assert persisted and persisted[0]["status"] == "failed"


def test_resolve_stale_capture_job_skips_live_runs():
    runner._jobs["live-mx"] = {"job_id": "live-mx", "status": "running"}
    try:
        raw = {
            "job_id": "live-mx",
            "status": "running",
            "progress": {"done": 1000, "total": 1000, "ok": 1000, "failed": 0},
        }
        assert runner._resolve_stale_capture_job(raw)["status"] == "running"
    finally:
        runner._jobs.pop("live-mx", None)


def test_failed_cloro_tasks_are_retried_once(monkeypatch):
    calls = []

    def fake_run(_country, tasks, **kwargs):
        calls.append((list(tasks), kwargs["scan_id"]))
        if len(calls) == 1:
            return [
                ("MX-A-01", "A", "chatgpt", 1, {"success": False, "error": "timeout"}),
                ("MX-B-01", "B", "chatgpt", 1, {"success": True}),
            ]
        return [("MX-A-01", "A", "chatgpt", 1, {"success": True})]

    monkeypatch.setattr(runner, "run_queries_concurrent", fake_run)
    monkeypatch.setattr(runner.time, "sleep", lambda _seconds: None)
    tasks = [
        ("MX-A-01", "A", "chatgpt", 1),
        ("MX-B-01", "B", "chatgpt", 1),
    ]
    results = runner._run_cloro_tasks(job_id="job", country="MX", tasks=tasks)
    assert len(calls) == 2
    assert calls[1][0] == [tasks[0]]
    assert calls[1][1].endswith(":retry-1")
    assert all(result[4]["success"] for result in results)


def test_failed_dfs_tasks_are_retried_once(monkeypatch):
    calls = []

    def fake_run(_country, tasks, **kwargs):
        calls.append(list(tasks))
        if len(calls) == 1:
            return [
                ("ES-A-01", "A", "chatgpt", 1, {"success": False, "error": "timeout"}),
                ("ES-B-01", "B", "chatgpt", 1, {"success": True, "cloro_extracts": {"ads": []}}),
            ]
        return [("ES-A-01", "A", "chatgpt", 1, {"success": True, "cloro_extracts": {"ads": []}})]

    monkeypatch.setattr(runner, "run_chatgpt_scraper_tasks", fake_run)
    monkeypatch.setattr(runner.time, "sleep", lambda _seconds: None)
    tasks = [
        ("ES-A-01", "A", "chatgpt", 1),
        ("ES-B-01", "B", "chatgpt", 1),
    ]
    results = runner._run_dfs_tasks(job_id="job", country="ES", tasks=tasks)
    assert len(calls) == 2
    assert calls[1] == [tasks[0]]
    assert all(result[4]["success"] for result in results)


def test_capture_progress_counts_unique_tasks_and_retries(monkeypatch):
    job_id = "job-progress"
    runner._jobs[job_id] = {
        "job_id": job_id,
        "status": "running",
        "country_iso": "MX",
        "task_count": 2,
        "prompt_count": 2,
        "repetitions": 1,
        "progress": runner._progress_payload(2),
        "created_at": "2026-08-21T00:00:00+00:00",
    }
    persisted = []
    monkeypatch.setattr(runner, "_persist", lambda job: persisted.append(dict(job.get("progress") or {})))
    try:
        runner._record_task_progress(job_id, {"success": False}, replace_key=("A", 1))
        runner._record_task_progress(
            job_id,
            {"success": True, "cloro_extracts": {"ads": [{"cards": [{}]}]}},
            replace_key=("A", 1),
        )
        runner._record_task_progress(job_id, {"success": True}, replace_key=("B", 1))
        assert runner._jobs[job_id]["progress"] == {
            "done": 2,
            "total": 2,
            "ok": 2,
            "failed": 0,
            "with_ads": 1,
            "pct": 100.0,
        }
        assert persisted[-1]["done"] == 2
    finally:
        runner._jobs.pop(job_id, None)
