"""Sets primario y secundario: filtro de prompts y normalización."""
from types import SimpleNamespace

from app.dashboard.prompt_sets import (
    PROMPT_SET_PRIMARY,
    PROMPT_SET_SECONDARY,
    filter_prompts_for_execution,
    included_prompt_sets,
    normalize_prompt_set,
    prompt_set_for_request,
)


def _prompt(text, *, order=0, included=True, prompt_set="primary", deleted=False):
    return SimpleNamespace(
        text=text,
        order=order,
        included_in_scan=included,
        prompt_set=prompt_set,
        deleted_at=object() if deleted else None,
    )


class _User:
    def __init__(self, plan):
        self.plan = plan
        self.email = "user@example.com"


def test_normalize_ignores_secondary_when_not_allowed():
    assert normalize_prompt_set("secondary", allow_secondary=False) == PROMPT_SET_PRIMARY
    assert normalize_prompt_set("secondary") == PROMPT_SET_SECONDARY
    assert normalize_prompt_set("nope") == PROMPT_SET_PRIMARY


def test_filter_splits_sets_and_respects_slot_cap():
    prompts = [
        _prompt("primario uno", order=0),
        _prompt("secundario", order=1, prompt_set="secondary"),
        _prompt("excluido", order=2, included=False),
        _prompt("primario dos", order=3),
    ]
    primary = filter_prompts_for_execution(
        prompts, prompt_set=PROMPT_SET_PRIMARY, unlimited=False, max_slots=1
    )
    secondary = filter_prompts_for_execution(
        prompts, prompt_set=PROMPT_SET_SECONDARY, unlimited=True, max_slots=1
    )
    assert [p.text for p in primary] == ["primario uno"]
    assert [p.text for p in secondary] == ["secundario"]


def test_included_sets_hide_secondary_unless_admin_owner():
    prompts = [
        _prompt("primario"),
        _prompt("secundario", prompt_set="secondary"),
    ]
    assert included_prompt_sets(prompts, owner_is_admin=False) == [PROMPT_SET_PRIMARY]
    assert included_prompt_sets(prompts, owner_is_admin=True) == [
        PROMPT_SET_PRIMARY,
        PROMPT_SET_SECONDARY,
    ]


def test_prompt_ids_not_in_set_keeps_only_the_other_set():
    from app.dashboard.prompt_sets import prompt_ids_not_in_set

    outside = prompt_ids_not_in_set(
        [("a", "primary"), ("b", "secondary"), ("c", None), ("", "secondary")],
        "primary",
    )
    assert outside == {"b"}
    assert prompt_ids_not_in_set([("b", "secondary")], "secondary") == set()


def test_request_prompt_set_requires_admin_plan(monkeypatch):
    monkeypatch.setattr("app.dashboard.prompt_sets.effective_plan", lambda user: user.plan)
    assert prompt_set_for_request(_User("inicial"), "secondary") == PROMPT_SET_PRIMARY
    assert prompt_set_for_request(_User("admin"), "secondary") == PROMPT_SET_SECONDARY
