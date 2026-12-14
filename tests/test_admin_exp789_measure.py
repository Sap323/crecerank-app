"""Medir sitios no llama a ningún modelo y no rellena un status fallido."""
from app.dashboard.admin_exp789_measure import (
    classify_body,
    cohort_of,
    measure_company,
    origin_of,
    robots_gptbot,
    sitemap_locs,
    sitios_csv,
)


def _ok(url, user_agent, timeout):
    return {
        "status": 200,
        "body": b"<html>" + (b"contenido dental " * 80) + b"</html>",
        "headers": {"server": "nginx"},
        "timeout_alcanzado": False,
        "error": None,
    }


def test_sin_web_es_cohorte_d_y_no_fetches():
    calls = []

    def fetch(url, user_agent, timeout):
        calls.append(url)
        return _ok(url, user_agent, timeout)

    summary, attempts = measure_company(website="", tiene_web=False, fetch=fetch)
    assert summary["cohorte"] == "D"
    assert summary["cohorte_motivo"] == "sin_web"
    assert attempts == []
    assert calls == []


def test_challenge_no_es_cohorte_a():
    def fetch(url, user_agent, timeout):
        if url.endswith("/robots.txt"):
            return {"status": 200, "body": b"User-agent: *\nAllow: /\n" + b"x" * 600, "headers": {}, "timeout_alcanzado": False, "error": None}
        if url.endswith("/sitemap.xml"):
            return {"status": 200, "body": b"<urlset><loc>https://ejemplo.com/a</loc></urlset>" + b"x" * 400, "headers": {}, "timeout_alcanzado": False, "error": None}
        return {
            "status": 200,
            "body": b"Just a moment" + b" " * 800,
            "headers": {"cf-ray": "abc"},
            "timeout_alcanzado": False,
            "error": None,
        }

    summary, attempts = measure_company(website="https://ejemplo.com", tiene_web=True, fetch=fetch)
    assert summary["cohorte"] == "B"
    assert summary["sitemap_urls"] == 1
    assert all(item["clasificacion"] == "challenge" for item in attempts if item["url"].endswith("/"))
    assert all(item["status"] == 200 for item in attempts if item["url"].endswith("/"))


def test_timeout_queda_failed_sin_status():
    def fetch(url, user_agent, timeout):
        return {"status": None, "body": b"", "headers": {}, "timeout_alcanzado": True, "error": "timeout"}

    summary, attempts = measure_company(website="ejemplo.com/clinica", tiene_web=True, fetch=fetch)
    assert summary["cohorte"] == "B"
    home = [item for item in attempts if item["url"].endswith("/")]
    assert home[0]["status"] is None
    assert home[0]["clasificacion"] == "failed"
    assert home[0]["timeout_alcanzado"] is True
    assert home[0]["intento"] == 3


def test_robots_disallow_gptbot_es_cohorte_c():
    def fetch(url, user_agent, timeout):
        if url.endswith("/robots.txt"):
            body = b"User-agent: GPTBot\nDisallow: /\n" + b"y" * 600
            return {"status": 200, "body": body, "headers": {}, "timeout_alcanzado": False, "error": None}
        return _ok(url, user_agent, timeout)

    summary, _attempts = measure_company(website="https://www.ejemplo.com", tiene_web=True, fetch=fetch)
    assert summary["cohorte"] == "C"
    assert summary["cohorte_motivo"] == "robots_disallow_gptbot"


def test_csv_deja_vacio_lo_que_no_se_midio():
    text = sitios_csv(
        [
            {
                "company_id": "b",
                "celda_id": "montevideo-clinicas-dentales",
                "empresa": "Beta",
                "website": "",
                "tiene_web": "false",
                "cohorte": "D",
                "cohorte_motivo": "sin_web",
                "origen": "",
                "sitemap_urls": None,
                "sitemap_truncado": None,
                "measurement_round": 1,
                "measured_at": "2026-09-25T20:00:00+00:00",
            }
        ]
    )
    assert text.splitlines()[0].startswith("company_id,celda_id,empresa")
    assert ",," in text
    assert "None" not in text


def test_clasificacion_y_sitemap_no_inventan_datos():
    assert classify_body(None, b"", True, "timeout") == "failed"
    assert cohort_of(False, "", [], "no_mencionado")["cohorte"] == "D"
    assert origin_of("://sin-host") == ""
    assert robots_gptbot("User-agent: Googlebot\nDisallow: /privado\n") == "no_mencionado"
    assert sitemap_locs("<urlset><loc>https://a.test/1</loc></urlset>")["locs"] == ["https://a.test/1"]
