"""Preferencia LLM por usuario (admin) y filtrado de payloads."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.dashboard.provider_filter import (
    filter_scan_results,
    merge_competitor_rows_from_by_provider,
    recompute_summary_for_provider,
    recompute_summary_for_providers,
    visibility_pct_from_summary_by_provider,
    visibility_pct_from_summary_by_providers,
    _visibility_from_prompt_cells,
)
from app.setup.analysis_provider_pref import (
    analysis_provider_feature_enabled,
    get_user_analysis_provider,
    get_user_analysis_providers,
    validate_analysis_provider,
    validate_analysis_providers,
)


class TestAnalysisProviderPref(unittest.TestCase):
    def _user(self, plan: str, prefs=None, email: str = "u@test.com"):
        return SimpleNamespace(
            plan=plan,
            email=email,
            analysis_provider_by_brand=prefs or {},
        )

    def test_non_admin_ignores_stored_pref(self) -> None:
        user = self._user("inicial", {"b1": "chatgpt"})
        self.assertFalse(analysis_provider_feature_enabled(user))
        self.assertIsNone(get_user_analysis_providers(user, "b1"))

    def test_admin_reads_single_string_pref(self) -> None:
        user = self._user("admin", {"b1": "gemini"})
        self.assertTrue(analysis_provider_feature_enabled(user))
        self.assertEqual(get_user_analysis_providers(user, "b1"), ["gemini"])
        self.assertEqual(get_user_analysis_provider(user, "b1"), "gemini")

    def test_admin_reads_list_pref(self) -> None:
        user = self._user("admin", {"b1": ["gemini", "chatgpt"]})
        self.assertEqual(get_user_analysis_providers(user, "b1"), ["chatgpt", "gemini"])

    def test_admin_empty_means_no_filter(self) -> None:
        user = self._user("admin", {"b1": None})
        self.assertIsNone(get_user_analysis_providers(user, "b1"))
        user2 = self._user("admin", {})
        self.assertIsNone(get_user_analysis_providers(user2, "b1"))

    def test_validate_normalizes_aio_alias(self) -> None:
        self.assertEqual(validate_analysis_provider("google"), "aioverview")
        self.assertIsNone(validate_analysis_provider(None))
        self.assertIsNone(validate_analysis_provider(""))

    def test_validate_providers_list(self) -> None:
        from fastapi import HTTPException

        self.assertEqual(validate_analysis_providers(["google", "chatgpt"]), ["chatgpt", "aioverview"])
        with self.assertRaises(HTTPException):
            validate_analysis_providers([])
        with self.assertRaises(HTTPException):
            validate_analysis_providers(None)

    def test_validate_rejects_unknown(self) -> None:
        from fastapi import HTTPException

        with self.assertRaises(HTTPException):
            validate_analysis_provider("unknown_llm")


class TestProviderFilterMetrics(unittest.TestCase):
    def test_visibility_from_summary_by_provider(self) -> None:
        summary = {"by_provider": {"chatgpt": {"mentioned": 3, "total": 4}}}
        self.assertEqual(visibility_pct_from_summary_by_provider(summary, "chatgpt"), 75.0)

    def test_visibility_from_summary_by_providers_combined(self) -> None:
        summary = {
            "by_provider": {
                "chatgpt": {"mentioned": 2, "total": 4},
                "gemini": {"mentioned": 1, "total": 4},
            }
        }
        self.assertEqual(visibility_pct_from_summary_by_providers(summary, ["chatgpt", "gemini"]), 37.5)

    def test_recompute_summary_for_provider(self) -> None:
        summary = {
            "by_provider": {
                "chatgpt": {"mentioned": 2, "total": 4},
                "gemini": {"mentioned": 1, "total": 4},
            },
            "total_prompts": 2,
            "prompts_with_mention": 2,
        }
        out = recompute_summary_for_provider(summary, "chatgpt")
        self.assertEqual(out["mentions_count"], 2)
        self.assertEqual(out["total_queries"], 4)
        self.assertEqual(list(out["by_provider"].keys()), ["chatgpt"])

    def test_recompute_summary_for_providers(self) -> None:
        summary = {
            "by_provider": {
                "chatgpt": {"mentioned": 2, "total": 4},
                "gemini": {"mentioned": 1, "total": 4},
            },
            "total_prompts": 2,
            "prompts_with_mention": 2,
        }
        out = recompute_summary_for_providers(summary, ["chatgpt", "gemini"])
        self.assertEqual(out["mentions_count"], 3)
        self.assertEqual(out["total_queries"], 8)
        self.assertEqual(set(out["by_provider"].keys()), {"chatgpt", "gemini"})

    def test_filter_scan_results_single(self) -> None:
        rows = [
            SimpleNamespace(provider="chatgpt", brand_mentioned=True),
            SimpleNamespace(provider="gemini", brand_mentioned=False),
            SimpleNamespace(provider="google", brand_mentioned=True),
        ]
        filtered = filter_scan_results(rows, "aioverview")
        self.assertEqual(len(filtered), 1)
        self.assertTrue(filtered[0].brand_mentioned)

    def test_filter_scan_results_multi(self) -> None:
        rows = [
            SimpleNamespace(provider="chatgpt", brand_mentioned=True),
            SimpleNamespace(provider="gemini", brand_mentioned=False),
            SimpleNamespace(provider="google", brand_mentioned=True),
        ]
        filtered = filter_scan_results(rows, ["chatgpt", "gemini"])
        self.assertEqual(len(filtered), 2)

    def test_merge_competitor_rows_from_by_provider(self) -> None:
        summary = {
            "by_provider": {
                "chatgpt": {"mentioned": 2, "total": 4},
                "gemini": {"mentioned": 1, "total": 4},
            },
            "competitors_by_provider": {
                "chatgpt": [{"name": "Acme", "visibility_pct": 50.0, "avg_position": 2.0}],
                "gemini": [{"name": "Acme", "visibility_pct": 25.0, "avg_position": 4.0}],
            },
        }
        merged = merge_competitor_rows_from_by_provider(summary, ["chatgpt", "gemini"])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["name"], "Acme")
        self.assertEqual(merged[0]["visibility_pct"], 37.5)

    def test_visibility_from_prompt_cells(self) -> None:
        cells = {
            "chatgpt": {"mentioned_count": 2, "total": 4, "position": "#2"},
            "gemini": {"mentioned_count": 0, "total": 4, "position": "-"},
        }
        vis, avg = _visibility_from_prompt_cells(cells, ["chatgpt", "gemini"])
        self.assertEqual(vis, 25.0)
        self.assertEqual(avg, 2.0)


class TestExtractCompetitorsByProviderShape(unittest.TestCase):
    def test_returns_four_tuples_on_empty(self) -> None:
        from app.dashboard.analytics import extract_competitors_from_responses

        db = MagicMock()
        db.query.return_value.join.return_value.filter.return_value.order_by.return_value.all.return_value = []
        g, bp, by_p, by_pbp = extract_competitors_from_responses(db, "scan-1", ["MyBrand"])
        self.assertEqual(g, [])
        self.assertEqual(bp, {})
        self.assertEqual(by_p, {})
        self.assertEqual(by_pbp, {})


if __name__ == "__main__":
    unittest.main()
