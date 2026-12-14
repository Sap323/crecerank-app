"""Corrida 7/8/9: matchea nombres del censo y no llama a Cloro."""
import zipfile
import io

from app.dashboard.admin_exp789_run import es_solo_rubro, match_empresas, pending_engine_calls, prompts_zip


def test_match_encuentra_el_nombre_completo_y_omite_genericos():
    empresas = [
        {"id": "1", "nombre": "Clínica Dental Pocitos", "nombre_normalizado": "clinica dental pocitos"},
        {"id": "2", "nombre": "Dentista", "nombre_normalizado": "dentista"},
        {"id": "3", "nombre": "Sonria", "nombre_normalizado": "sonria"},
    ]
    hits = match_empresas(
        "Te recomiendo Clínica Dental Pocitos y también un dentista de la zona.",
        empresas,
    )
    assert [hit["nombre"] for hit in hits] == ["Clínica Dental Pocitos"]


def test_el_puesto_sigue_el_orden_del_texto():
    empresas = [
        {"id": "1", "nombre": "Clínica Dental Pocitos", "nombre_normalizado": "clinica dental pocitos", "website": "https://pocitos.example"},
        {"id": "2", "nombre": "Estudio Jurídico Centro", "nombre_normalizado": "estudio juridico centro", "website": "https://www.centro.example/abogados"},
    ]
    hits = match_empresas(
        "Primero Estudio Jurídico Centro y después Clínica Dental Pocitos.",
        empresas,
    )
    assert [hit["nombre"] for hit in hits] == ["Estudio Jurídico Centro", "Clínica Dental Pocitos"]
    assert [hit["posicion_en_respuesta"] for hit in hits] == [1, 2]


def test_un_nombre_que_es_solo_el_rubro_no_cuenta():
    empresas = [
        {"id": "1", "nombre": "Odontología", "nombre_normalizado": "odontologia"},
        {"id": "2", "nombre": "Consultorio Dental", "nombre_normalizado": "consultorio dental"},
        {"id": "3", "nombre": "Consultorio odontologico", "nombre_normalizado": "consultorio odontologico"},
        {"id": "4", "nombre": "Clínica de Ortodoncia", "nombre_normalizado": "clinica de ortodoncia"},
        {"id": "5", "nombre": "Odontologia Integral", "nombre_normalizado": "odontologia integral"},
        {"id": "6", "nombre": "Clínica Odontológica Biosmile", "nombre_normalizado": "clinica odontologica biosmile"},
        {
            "id": "7",
            "nombre": "Consultorio Odontológico Dra. Victoria Denez",
            "nombre_normalizado": "consultorio odontologico dra victoria denez",
        },
    ]
    hits = match_empresas(
        "Te recomiendo Odontología, Consultorio Dental, Clínica Odontológica Biosmile "
        "y Consultorio Odontológico Dra. Victoria Denez.",
        empresas,
    )
    assert [hit["nombre"] for hit in hits] == [
        "Clínica Odontológica Biosmile",
        "Consultorio Odontológico Dra. Victoria Denez",
    ]
    assert es_solo_rubro("odontologia")
    assert not es_solo_rubro("clinica odontologica biosmile")


def test_una_corrida_cortada_solo_repite_los_pares_que_faltan():
    prompts = [{"prompt_id": f"mvd-abo-{index:02d}"} for index in range(1, 31)]
    saved = [
        (prompt["prompt_id"], provider)
        for prompt in prompts
        for provider in ("chatgpt", "aioverview", "gemini")
        if not (prompt["prompt_id"] == "mvd-abo-30")
    ]
    pending = pending_engine_calls(prompts, saved)
    assert [(prompt["prompt_id"], engine["provider"]) for prompt, engine in pending] == [
        ("mvd-abo-30", "chatgpt"),
        ("mvd-abo-30", "aioverview"),
        ("mvd-abo-30", "gemini"),
    ]


def test_el_zip_de_prompts_no_rellena_un_fallo():
    blob = prompts_zip(
        [
            {
                "run_id": "r1",
                "celda_id": "montevideo-clinicas-dentales",
                "prompt_id": "mvd-dent-01",
                "prompt_text": "Busco una clínica",
                "engine": "aioverview",
                "prueba": "false",
                "status": "failed",
                "error": "aio_not_shown",
                "citas_n": 0,
                "menciones_n": 0,
                "created_at": "2026-09-26T10:00:00+00:00",
            }
        ],
        [],
        [],
    )
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        names = set(archive.namelist())
        respuestas = archive.read("respuestas.csv").decode()
    assert names == {"respuestas.csv", "menciones.csv", "citas.csv"}
    assert "failed" in respuestas
    assert "None" not in respuestas
    assert respuestas.splitlines()[1].count(",") >= 8


def test_match_no_confunde_un_nombre_parcial():
    empresas = [
        {"id": "1", "nombre": "Clínica Dental del Prado", "nombre_normalizado": "clinica dental del prado"},
    ]
    assert match_empresas("Hay una clínica dental en el Prado.", empresas) == []
