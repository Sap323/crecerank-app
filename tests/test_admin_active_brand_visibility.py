from types import SimpleNamespace

from app.dashboard.admin_active_brand_visibility import (
    _host_from_url,
    _mention_counts,
    _round_pct,
    visibility_delta,
)


def test_visibility_delta_rounds_and_handles_gaps():
    assert visibility_delta(44.0, 40.0) == 4.0
    assert visibility_delta(12.2, 18.7) == -6.5
    assert visibility_delta(None, 10.0) is None
    assert visibility_delta(10.0, None) is None


def test_round_and_mention_helpers():
    assert _round_pct("33.33") == 33.3
    assert _round_pct("x") is None
    assert _mention_counts({"prompts_with_mention": 7, "total_prompts": 10}) == (7, 10)
    assert _mention_counts({"error": "fail"}) == (None, None)
    assert _host_from_url("https://www.crecerank.com/foo") == "www.crecerank.com"


def test_list_returns_empty_without_eligible_users(monkeypatch):
    from app.dashboard import admin_active_brand_visibility as mod

    class EmptyQuery:
        def all(self):
            return []

    db = SimpleNamespace(query=lambda *_a, **_k: EmptyQuery())
    monkeypatch.setattr(mod, "has_active_subscription_access", lambda _u: True)
    assert mod.list_active_brand_visibility(db) == {"brands": [], "count": 0}


def test_user_is_paid_or_admin_excludes_trial():
    from app.plans import PLAN_ADMIN, PLAN_EQUIPO, PLAN_INICIAL, PLAN_PRUEBA, user_is_paid_or_admin

    assert user_is_paid_or_admin(SimpleNamespace(email="x@y.com", plan=PLAN_ADMIN))
    assert user_is_paid_or_admin(SimpleNamespace(email="x@y.com", plan=PLAN_INICIAL))
    assert not user_is_paid_or_admin(SimpleNamespace(email="x@y.com", plan=PLAN_PRUEBA))
    assert not user_is_paid_or_admin(SimpleNamespace(email="x@y.com", plan=PLAN_EQUIPO))
    assert not user_is_paid_or_admin(None)


def test_paid_or_admin_only_skips_trial_before_brands(monkeypatch):
    from app.dashboard import admin_active_brand_visibility as mod
    from app.plans import PLAN_PRUEBA

    trial = SimpleNamespace(id="u-trial", email="trial@example.com", plan=PLAN_PRUEBA)

    class UsersQuery:
        def all(self):
            return [trial]

    brand_queries = []

    def fake_query(model, *a, **k):
        name = getattr(model, "__name__", "")
        if name == "User":
            return UsersQuery()

        class BrandQ:
            def filter(self, *a, **k):
                brand_queries.append("filter")
                return self

            def order_by(self, *a, **k):
                return self

            def all(self):
                return []

        return BrandQ()

    db = SimpleNamespace(query=fake_query)
    monkeypatch.setattr(mod, "has_active_subscription_access", lambda _u: True)
    monkeypatch.setattr(mod, "user_is_paid_or_admin", lambda _u: False)
    assert mod.list_active_brand_visibility(db, paid_or_admin_only=True) == {"brands": [], "count": 0}
    assert brand_queries == []
