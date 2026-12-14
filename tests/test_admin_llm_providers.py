"""Proveedores LLM admin (copilot, aimode, claude) y parser DataForSEO Claude."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.dashboard.analytics import _normalize_provider
from app.dashboard.dataforseo_client import (
    _DEFAULT_CLAUDE_MODEL,
    _resolve_claude_model_name,
    list_claude_llm_models,
    parse_claude_llm_response_result,
    resolve_claude_web_search_country_iso,
)
from app.dashboard.llm_scan_config import ADMIN_SCAN_PROVIDERS, build_cloro_tasks_for_prompts, scan_providers_for_brand
from app.setup.analysis_provider_pref import (
    NEW_BRAND_DEFAULT_PROVIDERS,
    NEW_BRAND_DEFAULT_RUNS,
    available_providers_for_brand,
    get_brand_analysis_providers,
    get_brand_scan_providers,
    validate_analysis_provider,
    validate_analysis_providers,
)


class TestNormalizeProviderAimode(unittest.TestCase):
    def test_aimode_stays_distinct_from_aioverview(self) -> None:
        self.assertEqual(_normalize_provider("aimode"), "aimode")
        self.assertEqual(_normalize_provider("ai_mode"), "aimode")
        self.assertEqual(_normalize_provider("google"), "aioverview")
        self.assertEqual(_normalize_provider("aioverview"), "aioverview")

    def test_new_brand_defaults_are_chatgpt_overview_and_gemini(self) -> None:
        self.assertEqual(NEW_BRAND_DEFAULT_PROVIDERS, ("chatgpt", "aioverview", "gemini"))
        self.assertEqual(NEW_BRAND_DEFAULT_RUNS, 2)
        self.assertEqual(
            validate_analysis_providers(list(NEW_BRAND_DEFAULT_PROVIDERS)),
            ["chatgpt", "aioverview", "gemini"],
        )

    def test_validate_admin_providers(self) -> None:
        self.assertEqual(validate_analysis_provider("copilot"), "copilot")
        self.assertEqual(validate_analysis_provider("bingaimode"), "bingaimode")
        self.assertEqual(_normalize_provider("bing_aimode"), "bingaimode")
        self.assertEqual(validate_analysis_provider("aimode"), "aimode")
        self.assertEqual(validate_analysis_provider("claude"), "claude")
        out = validate_analysis_providers(["copilot", "claude", "aimode", "bingaimode"])
        self.assertEqual(out, ["bingaimode", "copilot", "aimode", "claude"])


class TestBingAiModeCloro(unittest.TestCase):
    def test_async_task_and_monitor_path(self) -> None:
        from app.dashboard.cloro_api import cloro_monitor_endpoint
        from app.dashboard.cloro_async import build_async_payload, provider_to_task_type

        self.assertEqual(provider_to_task_type("bingaimode"), "BING_AIMODE")
        self.assertEqual(cloro_monitor_endpoint("bingaimode"), "bing/aimode")
        self.assertEqual(
            build_async_payload("bingaimode", "mejores hoteles", "mx"),
            {
                "prompt": "mejores hoteles",
                "country": "MX",
                "include": {"markdown": True},
            },
        )


class TestScanProvidersForBrand(unittest.TestCase):
    def _providers_for_plan(self, plan: str) -> list:
        brand = SimpleNamespace(user_id="u1", id="b1")
        user = SimpleNamespace(plan=plan, email=f"{plan}@test.com")
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = user
        return scan_providers_for_brand(db, brand)

    def test_inicial_has_base_only(self) -> None:
        providers = self._providers_for_plan("inicial")
        self.assertIn("chatgpt", providers)
        self.assertNotIn("perplexity", providers)
        self.assertNotIn("aimode", providers)
        for p in ADMIN_SCAN_PROVIDERS:
            self.assertNotIn(p, providers)

    def test_profesional_has_five_ias_not_admin_extras(self) -> None:
        providers = self._providers_for_plan("profesional")
        self.assertIn("perplexity", providers)
        self.assertIn("aimode", providers)
        self.assertNotIn("claude", providers)
        self.assertEqual(len(providers), 5)
        for p in ADMIN_SCAN_PROVIDERS:
            self.assertNotIn(p, providers)

    def test_agencia_matches_profesional_providers(self) -> None:
        self.assertEqual(self._providers_for_plan("agencia"), self._providers_for_plan("profesional"))

    def test_admin_has_all_extras(self) -> None:
        providers = self._providers_for_plan("admin")
        self.assertIn("perplexity", providers)
        self.assertIn("aimode", providers)
        self.assertIn("claude", providers)
        self.assertIn("bingaimode", providers)
        self.assertNotIn("copilot", providers)
        for p in ADMIN_SCAN_PROVIDERS:
            self.assertIn(p, providers)


class TestClaudeResponseParser(unittest.TestCase):
    def test_parse_message_sections_and_annotations(self) -> None:
        row = {
            "items": [
                {
                    "type": "message",
                    "sections": [{"type": "text", "text": "Hello from Claude."}],
                    "annotations": [
                        {"title": "Example", "url": "https://example.com/page"},
                    ],
                }
            ]
        }
        text, sources = parse_claude_llm_response_result(row)
        self.assertIn("Hello from Claude", text)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["url"], "https://example.com/page")

    def test_parse_section_level_annotations(self) -> None:
        row = {
            "items": [
                {
                    "type": "message",
                    "sections": [
                        {
                            "type": "text",
                            "text": "Answer with citation.",
                            "annotations": [
                                {"title": "Example", "url": "https://example.com/page"},
                            ],
                        }
                    ],
                }
            ]
        }
        text, sources = parse_claude_llm_response_result(row)
        self.assertIn("Answer with citation", text)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["url"], "https://example.com/page")
        self.assertEqual(sources[0]["label"], "Example")

    def test_parse_empty(self) -> None:
        self.assertEqual(parse_claude_llm_response_result(None), ("", []))
        self.assertEqual(parse_claude_llm_response_result({}), ("", []))


class TestClaudeModelResolution(unittest.TestCase):
    def test_invalid_env_model_falls_back_to_default(self) -> None:
        with unittest.mock.patch.dict(
            "os.environ",
            {"DATAFORSEO_CLAUDE_MODEL": "claude-sonnet-4-0", "DATAFORSEO_LOGIN": "x", "DATAFORSEO_PASSWORD": "y"},
            clear=False,
        ):
            with unittest.mock.patch(
                "app.dashboard.dataforseo_client.list_claude_llm_models",
                return_value=["claude-sonnet-4-6", "claude-opus-4-6"],
            ):
                self.assertEqual(_resolve_claude_model_name(), _DEFAULT_CLAUDE_MODEL)

    def test_valid_env_model_is_kept(self) -> None:
        with unittest.mock.patch.dict(
            "os.environ",
            {"DATAFORSEO_CLAUDE_MODEL": "claude-opus-4-6", "DATAFORSEO_LOGIN": "x", "DATAFORSEO_PASSWORD": "y"},
            clear=False,
        ):
            with unittest.mock.patch(
                "app.dashboard.dataforseo_client.list_claude_llm_models",
                return_value=["claude-sonnet-4-6", "claude-opus-4-6"],
            ):
                self.assertEqual(_resolve_claude_model_name(), "claude-opus-4-6")


class TestClaudeWebSearchCountry(unittest.TestCase):
    def test_supported_country_passes_through(self) -> None:
        self.assertEqual(resolve_claude_web_search_country_iso("AR"), "AR")
        self.assertEqual(resolve_claude_web_search_country_iso("es"), "ES")

    def test_uruguay_maps_to_argentina(self) -> None:
        self.assertEqual(resolve_claude_web_search_country_iso("UY"), "AR")

    def test_unknown_maps_to_us(self) -> None:
        self.assertEqual(resolve_claude_web_search_country_iso("ZZ"), "US")


class TestBrandScanProviders(unittest.TestCase):
    def _admin_brand_db(self, prefs=None, owner_email="admin@test.com"):
        brand = SimpleNamespace(user_id="u1", id="b1")
        owner = SimpleNamespace(
            plan="admin",
            email=owner_email,
            analysis_provider_by_brand=prefs or {},
        )
        db = MagicMock()

        def query_side(model):
            q = MagicMock()
            if getattr(model, "__name__", "") == "User":
                q.filter.return_value.first.return_value = owner
            return q

        db.query.side_effect = query_side
        return db, brand, owner

    def test_available_providers_uses_plan_not_last_scan(self) -> None:
        db, brand, _ = self._admin_brand_db()
        out = available_providers_for_brand(db, brand)
        self.assertIn("claude", out)
        self.assertIn("chatgpt", out)

    def test_admin_without_prefs_raises(self) -> None:
        db, brand, _ = self._admin_brand_db({})
        with self.assertRaises(ValueError):
            get_brand_scan_providers(db, brand)

    def test_rankerstudio_default_all_plan_llms(self) -> None:
        db, brand, _ = self._admin_brand_db({}, owner_email="owner@example.com")
        providers = get_brand_scan_providers(db, brand)
        self.assertIn("chatgpt", providers)
        self.assertIn("claude", providers)
        self.assertIn("perplexity", providers)
        self.assertEqual(len(providers), len(available_providers_for_brand(db, brand)))

    def test_sebastianalvarez_default_subset(self) -> None:
        db, brand, _ = self._admin_brand_db({}, owner_email="admin@example.com")
        self.assertEqual(
            get_brand_scan_providers(db, brand),
            ["chatgpt", "aioverview", "gemini", "perplexity"],
        )
        self.assertEqual(
            get_brand_analysis_providers(db, brand),
            ["chatgpt", "aioverview", "gemini", "perplexity"],
        )

    def test_stored_prefs_override_defaults(self) -> None:
        db, brand, _ = self._admin_brand_db(
            {"b1": ["chatgpt"]},
            owner_email="owner@example.com",
        )
        self.assertEqual(get_brand_scan_providers(db, brand), ["chatgpt"])

    def test_admin_with_chatgpt_only(self) -> None:
        db, brand, _ = self._admin_brand_db({"b1": ["chatgpt"]})
        self.assertEqual(get_brand_scan_providers(db, brand), ["chatgpt"])

    def test_stored_copilot_is_not_run_while_paused(self) -> None:
        db, brand, _ = self._admin_brand_db({"b1": ["chatgpt", "copilot"]})
        self.assertNotIn("copilot", available_providers_for_brand(db, brand))
        self.assertEqual(get_brand_analysis_providers(db, brand), ["chatgpt"])
        self.assertEqual(get_brand_scan_providers(db, brand), ["chatgpt"])

    def test_build_tasks_respects_selection(self) -> None:
        db, brand, _ = self._admin_brand_db({"b1": ["chatgpt"]})
        prompts = [SimpleNamespace(id="p1", text="prompt one")]
        tasks = build_cloro_tasks_for_prompts(db, brand, prompts)
        providers = {t[2] for t in tasks}
        self.assertEqual(providers, {"chatgpt"})
        self.assertEqual(len(tasks), 2)

    def test_build_tasks_respects_runs_per_llm(self) -> None:
        db, brand, _ = self._admin_brand_db({"b1": ["chatgpt"]})
        brand.runs_per_llm = 3
        prompts = [SimpleNamespace(id="p1", text="prompt one")]
        tasks = build_cloro_tasks_for_prompts(db, brand, prompts)
        self.assertEqual(len(tasks), 3)
        self.assertEqual({t[3] for t in tasks}, {1, 2, 3})
        tasks_one = build_cloro_tasks_for_prompts(db, brand, prompts, runs_per_llm=1)
        self.assertEqual(len(tasks_one), 1)


class TestRunsPerLlmHelpers(unittest.TestCase):
    def test_default_and_clamp(self) -> None:
        from app.dashboard.llm_scan_config import (
            clamp_runs_per_llm,
            get_brand_runs_per_llm,
            runs_per_llm_for_scan,
        )

        self.assertEqual(get_brand_runs_per_llm(SimpleNamespace(runs_per_llm=None)), 2)
        self.assertEqual(get_brand_runs_per_llm(SimpleNamespace(runs_per_llm=None), plan="profesional"), 3)
        self.assertEqual(get_brand_runs_per_llm(SimpleNamespace(runs_per_llm=None), plan="agencia"), 3)
        self.assertEqual(get_brand_runs_per_llm(SimpleNamespace(runs_per_llm=None), plan="inicial"), 2)
        self.assertEqual(get_brand_runs_per_llm(SimpleNamespace(runs_per_llm=4)), 4)
        self.assertEqual(clamp_runs_per_llm(0), 1)
        self.assertEqual(clamp_runs_per_llm(99), 5)
        self.assertEqual(clamp_runs_per_llm("nope"), 2)
        scan = SimpleNamespace(summary={"runs_per_llm": 3})
        self.assertEqual(runs_per_llm_for_scan(scan, SimpleNamespace(runs_per_llm=1)), 3)
        self.assertEqual(
            runs_per_llm_for_scan(
                SimpleNamespace(summary={"progressive": {"runs_per_llm": 1}}),
                SimpleNamespace(runs_per_llm=4),
            ),
            1,
        )

    def test_validate_rejects_out_of_range(self) -> None:
        from fastapi import HTTPException

        from app.dashboard.llm_scan_config import validate_runs_per_llm

        with self.assertRaises(HTTPException):
            validate_runs_per_llm(0)
        with self.assertRaises(HTTPException):
            validate_runs_per_llm(6)
        self.assertEqual(validate_runs_per_llm(1), 1)


if __name__ == "__main__":
    unittest.main()
