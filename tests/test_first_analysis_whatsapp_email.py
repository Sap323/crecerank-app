"""Aviso al operador cuando un usuario termina el primer análisis y deja celular."""
from types import SimpleNamespace

from app.dashboard.models import ScanResult
from app.setup.models import AnalysisPrompt


def test_first_analysis_email_includes_prompts_and_visibility(monkeypatch):
    captured = {}

    def fake_send(to, subject, html, text=None, **kwargs):
        captured["to"] = to
        captured["subject"] = subject
        captured["html"] = html
        captured["text"] = text
        return True

    monkeypatch.setattr("app.auth.email_resend.send_email", fake_send)
    from app.auth.email_resend import notify_admin_first_analysis_whatsapp

    ok = notify_admin_first_analysis_whatsapp(
        user_email="ana@acme.com",
        user_name="Ana",
        phone_e164="+59899111222",
        brand_name="Acme",
        brand_url="https://acme.com",
        scan_id="scan-1",
        visibility_pct=33.3,
        prompt_rows=[
            {"text": "mejor CRM para pymes", "visibility_pct": 66.7},
            {"text": "alternativa a Hubspot <script>", "visibility_pct": 0},
        ],
    )
    assert ok is True
    html = captured["html"]
    text = captured["text"]
    assert "Visibilidad general" in html
    assert "33.3%" in html
    assert "Visibilidad por prompt" in html
    assert "mejor CRM para pymes" in html
    assert "66.7%" in html
    assert "0.0%" in html
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "Visibilidad general: 33.3%" in text
    assert "mejor CRM para pymes: 66.7%" in text
    assert "alternativa a Hubspot <script>: 0.0%" in text


def test_first_analysis_email_without_prompts_still_sends(monkeypatch):
    captured = {}

    def fake_send(to, subject, html, text=None, **kwargs):
        captured["html"] = html
        return True

    monkeypatch.setattr("app.auth.email_resend.send_email", fake_send)
    from app.auth.email_resend import notify_admin_first_analysis_whatsapp

    assert notify_admin_first_analysis_whatsapp(
        user_email="ana@acme.com",
        user_name="Ana",
        phone_e164="+59899111222",
        brand_name="Acme",
        brand_url="https://acme.com",
        scan_id="scan-1",
        visibility_pct=None,
    )
    assert "Visibilidad general" in captured["html"]
    assert "Visibilidad por prompt" not in captured["html"]


class _Query:
    def __init__(self, rows, *, sort_prompts=False):
        self.rows = list(rows)
        self.sort_prompts = sort_prompts

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        if self.sort_prompts:
            self.rows.sort(key=lambda prompt: (prompt.order, prompt.id))
        return self

    def all(self):
        return self.rows


class _Db:
    def __init__(self, results, prompts):
        self.results = results
        self.prompts = prompts

    def query(self, model):
        if model is ScanResult:
            return _Query(self.results)
        if model is AnalysisPrompt:
            return _Query(self.prompts, sort_prompts=True)
        raise AssertionError(model)


def test_prompt_rows_follow_prompt_order_and_panel_visibility():
    from app.dashboard.run_scan import _prompt_rows_for_first_analysis_email

    results = [
        SimpleNamespace(prompt_id="b", provider="chatgpt", brand_mentioned=True, position=2),
        SimpleNamespace(prompt_id="b", provider="gemini", brand_mentioned=False, position=None),
        SimpleNamespace(prompt_id="a", provider="chatgpt", brand_mentioned=False, position=None),
    ]
    prompts = [
        SimpleNamespace(id="b", text="prompt B", order=2),
        SimpleNamespace(id="a", text="prompt A", order=1),
    ]
    scan = SimpleNamespace(id="scan-1", analysis_prompt_text_at_scan=None)
    rows = _prompt_rows_for_first_analysis_email(_Db(results, prompts), scan)
    assert [row["text"] for row in rows] == ["prompt A", "prompt B"]
    assert rows[0]["visibility_pct"] == 0.0
    assert rows[1]["visibility_pct"] == 50.0


def test_prompt_rows_fall_back_to_snapshot_when_scan_has_no_results():
    from app.dashboard.run_scan import _prompt_rows_for_first_analysis_email

    scan = SimpleNamespace(
        id="scan-1",
        analysis_prompt_text_at_scan="uno || dos",
    )
    rows = _prompt_rows_for_first_analysis_email(_Db([], []), scan)
    assert rows == [
        {"text": "uno", "visibility_pct": None},
        {"text": "dos", "visibility_pct": None},
    ]
