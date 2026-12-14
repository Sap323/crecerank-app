"""Censo y prompts de los experimentos 7/8/9. Sin Cloro y sin DataForSEO."""
from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from app.dashboard.admin_exp789_census import (
    PILOT_CELDA_ID,
    build_checklist,
    PLACES_SEARCH_URL,
    PlacesTextSearchClient,
    PROMPTS_PER_CELL,
    assemble_empresas,
    canonical_empresa,
    cell_catalog,
    census_cell_payload,
    census_global_payload,
    dedupe_key,
    grid_rectangles,
    normalize_phone,
    normalize_text,
    overlap_counts,
    parse_prompts_csv,
    places_client_from_env,
    point_in_geojson,
    prompts_cell_payload,
    sha256_payload,
    sweep_rectangle,
)


SQUARE = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]],
}

CELL = {
    "celda_id": "montevideo-clinicas-dentales",
    "ciudad": "Montevideo",
    "pais": "UY",
    "sector": "clinicas_dentales",
    "geojson": SQUARE,
    "terminos": ["clínica dental", "odontólogo", "policlínica dental"],
    "segunda_fuente_id": "colegio_odontologos_uruguay",
    "segunda_fuente_label": "Colegio de Odontólogos del Uruguay",
}


def _place(**overrides):
    base = {
        "id": "ChIJabc",
        "displayName": {"text": "Clínica Dental Pocitos"},
        "formattedAddress": "Av. Brasil 1234, Montevideo",
        "internationalPhoneNumber": "+598 2708 1234",
        "websiteUri": "https://ejemplo.uy",
        "location": {"latitude": 0.5, "longitude": 0.5},
        "businessStatus": "OPERATIONAL",
        "types": ["dentist", "health"],
    }
    base.update(overrides)
    return base


def test_catalog_has_six_cells_and_montevideo_pilot():
    cells = cell_catalog()
    assert len(cells) == 6
    cities = {c["ciudad"] for c in cells}
    sectors = {c["sector"] for c in cells}
    assert cities == {"Montevideo", "Valencia"}
    assert sectors == {"clinicas_dentales", "medicina_estetica", "despachos_abogados"}
    pilots = [c for c in cells if c["es_piloto"]]
    assert len(pilots) == 1
    assert pilots[0]["celda_id"] == PILOT_CELDA_ID
    assert pilots[0]["pais"] == "UY"
    assert "policlínica dental" in pilots[0]["terminos"]
    valencia = next(c for c in cells if c["celda_id"] == "valencia-clinicas-dentales")
    assert "policlínica dental" not in valencia["terminos"]
    assert "dentista" in valencia["terminos"]
    assert valencia["pais"] == "ES"
    for cell in cells:
        assert cell["geojson"]["type"] in {"Polygon", "MultiPolygon"}
        assert point_in_geojson(-56.1645, -34.9011, next(c["geojson"] for c in cells if c["pais"] == "UY"))
    assert point_in_geojson(-0.3763, 39.4699, valencia["geojson"]) is True
    assert point_in_geojson(-3.70, 40.42, valencia["geojson"]) is False
    assert point_in_geojson(-58.38, -34.60, pilots[0]["geojson"]) is False


def test_module_does_not_call_cloro_or_dataforseo():
    import ast
    import app.dashboard.admin_exp789_census as module

    tree = ast.parse(inspect.getsource(module))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    blob = " ".join(imported).lower()
    assert "cloro" not in blob
    assert "dataforseo" not in blob
    assert "places.googleapis.com" in PLACES_SEARCH_URL


def test_normalize_folds_accents_and_country_phone():
    assert normalize_text("Clínica Dental") == normalize_text("clinica dental")
    assert normalize_phone("+598 2708 1234", "UY") == normalize_phone("27081234", "UY")
    assert normalize_phone("+34 963 123 456", "ES") == normalize_phone("963123456", "ES")
    assert dedupe_key("clinica", "27081234", "av brasil 1") == "clinica|27081234|av brasil 1"


def test_grid_covers_square_and_skips_outside():
    rects = grid_rectangles(SQUARE, step_deg=0.5)
    assert len(rects) >= 4
    assert all(r["east"] > r["west"] and r["north"] > r["south"] for r in rects)


def test_saturation_stops_after_two_empty_queries():
    class FakePlaces:
        def __init__(self):
            self.calls = []

        def search_all_pages(self, text_query, rectangle, region_code):
            self.calls.append(text_query)
            if text_query == "policlínica dental":
                return [_place(id="ChIJnew")]
            return []

    client = FakePlaces()
    swept = sweep_rectangle(client, {"west": 0, "south": 0, "east": 1, "north": 1}, CELL["terminos"], "UY")
    assert client.calls == ["clínica dental", "odontólogo"]
    assert swept["saturated"] is True
    assert swept["places"] == []


def test_saturation_keeps_going_when_a_later_term_is_new():
    class FakePlaces:
        def search_all_pages(self, text_query, rectangle, region_code):
            if text_query == "clínica dental":
                return [_place(id="ChIJone")]
            if text_query == "odontólogo":
                return [_place(id="ChIJone")]
            return [_place(id="ChIJtwo", displayName={"text": "Policlínica Dental Centro"})]

    swept = sweep_rectangle(FakePlaces(), {"west": 0, "south": 0, "east": 1, "north": 1}, CELL["terminos"], "UY")
    assert [p["id"] for p in swept["places"]] == ["ChIJone", "ChIJtwo"]
    assert swept["saturated"] is False


def test_dedupe_closed_and_without_website_stay_in_the_census():
    closed = _place(
        id="ChIJclosed",
        displayName={"text": "Clínica Cerrada"},
        internationalPhoneNumber="+598 111",
        formattedAddress="Calle 1",
        websiteUri="",
        businessStatus="CLOSED_PERMANENTLY",
        location={"latitude": 2.0, "longitude": 2.0},
    )
    duplicate = _place(
        id="ChIJdup",
        displayName={"text": "Clínica Dental Pocitos"},
        internationalPhoneNumber="2708 1234",
        formattedAddress="Av. Brasil 1234, Montevideo",
    )
    rows = assemble_empresas(CELL, [_place(), duplicate, closed])
    assert len(rows) == 2
    open_row = next(row for row in rows if row["nombre"].startswith("Clínica Dental"))
    assert set(open_row["place_ids"]) == {"ChIJabc", "ChIJdup"}
    closed_row = next(row for row in rows if row["cerrado"] is True)
    assert closed_row["tiene_web"] is False
    assert closed_row["direccion_dentro_poligono"] is False
    assert closed_row["activo"] is False
    no_web = [row for row in rows if row["tiene_web"] is False]
    assert no_web


def test_second_source_overlap_is_stored():
    places = [_place()]
    segunda = [
        {
            "nombre": "Clínica Dental Pocitos",
            "telefono": "27081234",
            "direccion": "Av. Brasil 1234, Montevideo",
            "web": "",
            "lat": "",
            "lng": "",
            "cerrado": "",
            "fuente_id": "",
        },
        {
            "nombre": "Odontología Cordón",
            "telefono": "24001234",
            "direccion": "18 de Julio 900",
            "web": "",
            "lat": "",
            "lng": "",
            "cerrado": "",
            "fuente_id": "colegio_odontologos_uruguay",
        },
    ]
    rows = assemble_empresas(CELL, places, segunda)
    assert len(rows) == 2
    both = next(row for row in rows if "ChIJabc" in row["place_ids"])
    assert {f["fuente_id"] for f in both["fuentes"]} == {
        "google_places",
        "colegio_odontologos_uruguay",
    }
    only_second = next(row for row in rows if not row["place_id"])
    assert only_second["tiene_web"] is False
    counts = overlap_counts(rows, CELL["segunda_fuente_id"])
    assert counts == {"solo_places": 0, "solo_segunda": 1, "ambas": 1, "otras": 0}


def test_census_hash_is_stable_and_ignores_later_additions():
    rows = assemble_empresas(CELL, [_place(), _place(id="ChIJzzz", displayName={"text": "Otra"}, internationalPhoneNumber="+598 222", formattedAddress="Calle 9")])
    flipped = list(reversed(rows))
    first = sha256_payload(census_cell_payload(CELL, rows))
    second = sha256_payload(census_cell_payload(CELL, flipped))
    assert first == second
    assert len(first) == 64
    alta = dict(rows[0])
    alta["place_id"] = "ChIJalta"
    alta["nombre"] = "Alta posterior"
    analysis = census_cell_payload(CELL, rows)
    with_alta = census_cell_payload(CELL, rows + [alta])
    assert sha256_payload(analysis) != sha256_payload(with_alta)
    dirty = dict(rows[0])
    dirty["places_raw"] = {"request": "no entra"}
    assert canonical_empresa(rows[0]) == canonical_empresa(dirty)
    global_one = sha256_payload(census_global_payload([analysis]))
    assert global_one != first


def test_prompts_require_thirty_and_hash_is_order_independent():
    rows = []
    for index in range(PROMPTS_PER_CELL):
        rows.append(
            {
                "prompt_id": f"p{index:02d}",
                "celda_id": PILOT_CELDA_ID,
                "tipo": "generica" if index % 2 == 0 else "barrio",
                "persona": "madre de familia en Pocitos",
                "prompt_es": f"soy una madre de familia en Pocitos, busco clínica {index}",
            }
        )
    header = "prompt_id,celda_id,tipo,persona,prompt_es"
    body = "\n".join(
        f"{r['prompt_id']},{r['celda_id']},{r['tipo']},{r['persona']},{r['prompt_es']}" for r in rows
    )
    parsed = parse_prompts_csv(header + "\n" + body)
    assert len(parsed) == 30
    scrambled = list(reversed(parsed))
    assert sha256_payload(prompts_cell_payload(PILOT_CELDA_ID, parsed)) == sha256_payload(
        prompts_cell_payload(PILOT_CELDA_ID, scrambled)
    )
    short = "\n".join(body.splitlines()[:-1])
    with pytest.raises(ValueError, match="30"):
        parse_prompts_csv(header + "\n" + short)
    bad = body.replace("generica", "otro", 1)
    with pytest.raises(ValueError, match="tipo"):
        parse_prompts_csv(header + "\n" + bad)


def test_places_client_uses_text_search_for_uruguay(monkeypatch):
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GOOGLE_PLACES_API_KEY"):
        places_client_from_env()

    captured = {}

    class FakeResponse:
        status_code = 200
        text = "{}"

        def json(self):
            return {"places": [{"id": "ChIJ1"}]}

    class FakeClient:
        def __init__(self, timeout=0):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["json"] = json
            return FakeResponse()

    monkeypatch.setattr("app.dashboard.admin_exp789_census.httpx.Client", FakeClient)
    client = PlacesTextSearchClient("test-key", pause_sec=0)
    found = client.search_all_pages(
        "odontólogo",
        {"south": -34.91, "west": -56.2, "north": -34.9, "east": -56.19},
        "UY",
    )
    assert found[0]["id"] == "ChIJ1"
    assert captured["url"] == PLACES_SEARCH_URL
    assert captured["json"]["regionCode"] == "UY"
    assert captured["json"]["textQuery"] == "odontólogo"
    assert "locationRestriction" in captured["json"]
    assert "dataforseo" not in captured["url"]


def test_checklist_separa_hecho_de_lo_que_falta_y_guarda_el_horario():
    now = datetime(2026, 9, 27, 18, 0, tzinfo=timezone.utc)
    checklist = build_checklist(
        pais="UY",
        empresas=720,
        censo_sha256="abc",
        censo_frozen_at=datetime(2026, 9, 25, 18, 0, tzinfo=timezone.utc),
        prompts_n=30,
        prompts_sha256="def",
        prompts_frozen_at=datetime(2026, 9, 25, 19, 0, tzinfo=timezone.utc),
        measure_jobs=[
            {
                "round": 1,
                "status": "completed",
                "created": datetime(2026, 9, 25, 17, 34, tzinfo=timezone.utc),
                "heartbeat": datetime(2026, 9, 25, 18, 19, tzinfo=timezone.utc),
                "finished": datetime(2026, 9, 25, 18, 19, tzinfo=timezone.utc),
                "done": 720,
                "total": 720,
            }
        ],
        speed_jobs=[
            {
                "franja": "tarde",
                "status": "completed",
                "created": datetime(2026, 9, 26, 16, 29, tzinfo=timezone.utc),
                "heartbeat": datetime(2026, 9, 26, 17, 17, tzinfo=timezone.utc),
                "finished": datetime(2026, 9, 26, 17, 17, tzinfo=timezone.utc),
                "fecha": "2026-09-26",
                "done": 378,
                "total": 378,
            }
        ],
        runs=[
            {
                "prueba": False,
                "status": "completed",
                "created": datetime(2026, 9, 26, 20, 0, tzinfo=timezone.utc),
                "heartbeat": datetime(2026, 9, 26, 21, 0, tzinfo=timezone.utc),
                "finished": datetime(2026, 9, 26, 21, 0, tzinfo=timezone.utc),
                "done": 90,
                "total": 90,
            },
            {
                "prueba": True,
                "status": "completed",
                "created": datetime(2026, 9, 26, 19, 0, tzinfo=timezone.utc),
                "heartbeat": None,
                "finished": datetime(2026, 9, 26, 19, 5, tzinfo=timezone.utc),
                "done": 3,
                "total": 3,
            },
        ],
        now=now,
    )
    by_id = {item["id"]: item for item in checklist["items"]}
    assert by_id["censo"]["estado"] == "hecho"
    assert by_id["censo"]["cuando"].startswith("2026-09-25T18:00:00")
    assert by_id["sitios-1"]["estado"] == "hecho"
    assert by_id["sitios-2"]["estado"] == "falta"
    assert "Ya se puede medir" in by_id["sitios-2"]["detalle"]
    assert by_id["velocidad"]["estado"] == "hecho"
    assert by_id["velocidad"]["detalle"] == "2026-09-26"
    assert "vel-manana" not in by_id
    assert "vel-noche" not in by_id
    assert by_id["oleada-1"]["estado"] == "hecho"
    assert by_id["oleada-1"]["detalle"] == "2026-09-26"
    assert by_id["oleada-2"]["estado"] == "falta"
    assert by_id["paginas-citadas"]["estado"] == "falta"
    assert "2026-10-10" in by_id["retest"]["detalle"]


def test_plantilla_de_prompts_trae_los_30_de_la_celda():
    from app.dashboard.admin_exp789_census import prompt_template

    packed = prompt_template("valencia-clinicas-dentales")
    assert packed["prompts"] == 30
    assert "valencia-clinicas-dentales" in packed["csv"]
    assert "montevideo-clinicas-dentales" not in packed["csv"]
