"""Velocidad: un timeout queda vacío y CrUX sin cobertura no se inventa."""
from datetime import datetime, timezone

from app.dashboard.admin_exp789_speed import (
    TIMEOUT_MS,
    TTFB_REPEATS,
    franja_de,
    measure_origin,
    parse_crux,
    parse_psi,
)


def test_franja_usa_la_hora_de_montevideo():
    # 15:00 UTC es mediodía en Montevideo (UTC-3) → tarde
    assert franja_de(datetime(2026, 9, 26, 15, 0, tzinfo=timezone.utc), "UY") == "tarde"
    # 13:00 UTC es mañana en Montevideo
    assert franja_de(datetime(2026, 9, 26, 13, 0, tzinfo=timezone.utc), "UY") == "manana"
    # 22:00 en Madrid
    assert franja_de(datetime(2026, 9, 26, 20, 0, tzinfo=timezone.utc), "ES") == "noche"


def test_crux_404_deja_los_p75_vacios():
    parsed = parse_crux(None, 404)
    assert parsed["crux_disponible"] is False
    assert parsed["crux_lcp_p75"] is None
    assert parsed["crux_inp_p75"] is None
    assert parsed["crux_cls_p75"] is None
    assert parsed["crux_motivo"] == "sin_cobertura"


def test_psi_guarda_el_score_sin_redondear():
    parsed = parse_psi(
        {
            "lighthouseResult": {
                "categories": {"performance": {"score": 0.54}},
                "audits": {
                    "largest-contentful-paint": {"numericValue": 3210.4},
                    "total-blocking-time": {"numericValue": 180},
                    "cumulative-layout-shift": {"numericValue": 0.021},
                },
            }
        }
    )
    assert parsed["psi_score"] == 0.54
    assert parsed["psi_lcp_ms"] == 3210.4
    assert parsed["psi_cls"] == 0.021
    assert parsed["psi_motivo"] is None


def test_timeout_no_rellena_el_ttfb():
    def fetch_ttfb(url, user_agent, timeout):
        return {"ttfb_ms": None, "timeout_alcanzado": True, "status": None, "html_bytes": None}

    result = measure_origin(
        "https://ejemplo.com",
        fetch_ttfb=fetch_ttfb,
        fetch_psi=lambda url: parse_psi(None),
        fetch_crux=lambda origen: parse_crux(None, 404),
    )
    assert len(result["samples"]) == TTFB_REPEATS * 2
    assert all(sample["ttfb_ms"] is None for sample in result["samples"])
    assert all(sample["timeout_alcanzado"] is True for sample in result["samples"])
    assert TIMEOUT_MS == 8000
