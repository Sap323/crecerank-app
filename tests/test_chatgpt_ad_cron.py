from datetime import datetime, timezone

import pytest

from app.dashboard import chatgpt_ad_library_cron as cron
from app.dashboard.models import ChatgptAdLibraryRun, ChatgptAdSeedPrompt


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *_args):
        return self

    def order_by(self, *_args):
        return self

    def all(self):
        return list(self.rows)


class FakeDb:
    def __init__(self, prompts, runs=None):
        self.prompts = prompts
        self.runs = runs or []

    def query(self, model):
        if model is ChatgptAdSeedPrompt:
            return FakeQuery(self.prompts)
        if model is ChatgptAdLibraryRun:
            return FakeQuery(self.runs)
        raise AssertionError(model)


def prompt(prompt_id, country="MX", cadence=1):
    return ChatgptAdSeedPrompt(
        prompt_id=prompt_id,
        pair_id=prompt_id.split("-", 1)[1],
        prompt_text="Comprar algo",
        categoria="test",
        intencion="transaccional",
        activo=True,
        cadencia_dias=cadence,
        country=country,
        idioma="es",
        bloque="consumo",
    )


def test_prompt_rotation_shard_is_stable_and_bounded():
    first = cron.prompt_rotation_shard("VUE-01", 4)
    assert first == cron.prompt_rotation_shard("VUE-01", 4)
    assert 0 <= first < 4
    assert cron.prompt_rotation_shard("VUE-01", 1) == 0


@pytest.fixture(autouse=True)
def _no_paused_cron_countries(monkeypatch):
    monkeypatch.setenv("CHATGPT_AD_CRON_PAUSED_COUNTRIES", "none")


def test_cron_cancels_before_exceeding_monthly_budget(monkeypatch):
    monkeypatch.setenv("CHATGPT_AD_MONTHLY_CREDIT_BUDGET", "10")
    started = []
    monkeypatch.setattr(cron, "start_capture_job", lambda **kwargs: started.append(kwargs))

    result = cron.run_due_ad_captures(
        FakeDb([prompt("MX-VUE-01")]),
        repetitions=2,
        now=datetime(2026, 8, 15, 10, tzinfo=timezone.utc),
    )

    assert result["reason"] == "monthly_budget_would_be_exceeded"
    assert result["credits_projected"] == 20
    assert started == []


def test_cron_starts_separate_country_jobs_without_country_default(monkeypatch):
    monkeypatch.setenv("CHATGPT_AD_MONTHLY_CREDIT_BUDGET", "20000")
    started = []

    def fake_start(**kwargs):
        started.append(kwargs)
        return {
            "job_id": f"job-{kwargs['country_iso']}",
            "country_iso": kwargs["country_iso"],
            "prompt_count": len(kwargs["prompt_ids"]),
            "task_count": len(kwargs["prompt_ids"]),
            "estimated_credits": len(kwargs["prompt_ids"]) * 7,
        }

    monkeypatch.setattr(cron, "start_capture_job", fake_start)
    result = cron.run_due_ad_captures(
        FakeDb([prompt("MX-VUE-01", "MX"), prompt("US-VUE-01", "US")]),
        repetitions=1,
        now=datetime(2026, 8, 15, 10, tzinfo=timezone.utc),
    )

    assert result["skipped"] is False
    assert [row["country_iso"] for row in result["jobs"]] == ["MX", "US"]
    assert [row["country_iso"] for row in started] == ["MX", "US"]
    assert all(row["source"] == "cron" for row in started)


def test_cron_can_be_explicitly_scoped_to_selected_countries(monkeypatch):
    monkeypatch.setenv("CHATGPT_AD_MONTHLY_CREDIT_BUDGET", "20000")
    started = []

    def fake_start(**kwargs):
        started.append(kwargs)
        return {
            "job_id": f"job-{kwargs['country_iso']}",
            "country_iso": kwargs["country_iso"],
            "prompt_count": len(kwargs["prompt_ids"]),
            "task_count": len(kwargs["prompt_ids"]),
            "estimated_credits": len(kwargs["prompt_ids"]) * 7,
        }

    monkeypatch.setattr(cron, "start_capture_job", fake_start)
    result = cron.run_due_ad_captures(
        FakeDb([prompt("MX-VUE-01", "MX"), prompt("ES-VUE-01", "ES")]),
        repetitions=1,
        countries=["mx"],
        now=datetime(2026, 8, 16, 10, tzinfo=timezone.utc),
    )

    assert result["countries"] == ["MX"]
    assert [row["country_iso"] for row in started] == ["MX"]


def test_cron_skips_paused_countries(monkeypatch):
    monkeypatch.setenv("CHATGPT_AD_CRON_PAUSED_COUNTRIES", "MX")
    started = []
    monkeypatch.setattr(cron, "start_capture_job", lambda **kwargs: started.append(kwargs))

    result = cron.run_due_ad_captures(
        FakeDb([prompt("MX-VUE-01", "MX")]),
        repetitions=1,
        countries=["MX"],
        now=datetime(2026, 8, 16, 10, tzinfo=timezone.utc),
    )

    assert result["reason"] == "countries_paused_for_cron"
    assert result["paused_countries"] == ["MX"]
    assert started == []
