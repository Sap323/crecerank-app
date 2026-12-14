"""La prueba reutiliza el mes medido. Un plan de pago no."""

from types import SimpleNamespace

from app.corpus.replay import corpus_fields_from_summary, replay_for_brand, tuples_from_snapshot


class _Query:
    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return SimpleNamespace()


class _DB:
    def query(self, model):
        return _Query()


def test_paid_plan_stays_live(monkeypatch):
    monkeypatch.setattr("app.plans.is_trial_plan_user", lambda user: False)
    prompt = SimpleNamespace(id="p1", text="¿Cuáles son los mejores hoteles en Madrid?")
    brand = SimpleNamespace(user_id="u", country_iso="ES")
    live, tuples, meta = replay_for_brand(_DB(), brand, [prompt])
    assert live == [prompt]
    assert tuples == []
    assert meta == []


def test_trial_exact_prompt_is_served(monkeypatch):
    monkeypatch.setattr("app.plans.is_trial_plan_user", lambda user: True)
    monkeypatch.setattr(
        "app.corpus.replay.lookup_latest_prompt",
        lambda country, text: {
            "periodo": "2026-10",
            "periodo_label": "octubre 2026",
            "city": "Madrid",
            "rubro": "hoteles",
            "runs": [
                {
                    "provider": "gemini",
                    "run_index": 1,
                    "success": True,
                    "text": "1. Hotel Norte",
                    "sources": [],
                }
            ],
        }
        if "Madrid" in text
        else None,
    )
    measured = SimpleNamespace(id="p1", text="Top 10 hoteles en Madrid")
    brand_prompt = SimpleNamespace(id="p2", text="Quiero contratar a Mi Marca")
    brand = SimpleNamespace(user_id="u", country_iso="ES")
    live, tuples, meta = replay_for_brand(_DB(), brand, [measured, brand_prompt])
    assert [prompt.id for prompt in live] == ["p2"]
    assert len(tuples) == 1
    assert tuples[0][2] == "gemini"
    assert tuples[0][4]["from_corpus"] is True
    assert meta[0]["periodo_label"] == "octubre 2026"


def test_lookup_miss_stays_live(monkeypatch):
    monkeypatch.setattr("app.plans.is_trial_plan_user", lambda user: True)
    monkeypatch.setattr("app.corpus.replay.lookup_latest_prompt", lambda country, text: None)
    prompt = SimpleNamespace(id="p1", text="algo")
    live, tuples, meta = replay_for_brand(_DB(), SimpleNamespace(user_id="u", country_iso="ES"), [prompt])
    assert live == [prompt]
    assert tuples == []
    assert meta == []


def test_snapshot_and_summary_fields():
    rows = tuples_from_snapshot(
        "p",
        "hola",
        {"periodo": "2026-10", "runs": [{"provider": "chatgpt", "run_index": "2", "success": False, "text": ""}]},
    )
    assert rows[0][3] == 2
    assert rows[0][4]["success"] is False
    fields = corpus_fields_from_summary(
        {"corpus_prompts": [{"prompt_id": "p", "periodo": "2026-10", "city": "Madrid"}]},
        "p",
    )
    assert fields["corpus_periodo_label"] == "octubre 2026"
    assert fields["corpus_city"] == "Madrid"
    assert corpus_fields_from_summary({}, "p") == {}
