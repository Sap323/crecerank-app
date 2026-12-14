"""Proveedores limitados a los presentes en cada scan (no todo el plan)."""
from __future__ import annotations

import unittest

from app.dashboard.provider_filter import parse_view_providers_query, prune_prompts_raw_empty_runs


class TestParseViewProvidersQuery(unittest.TestCase):
    def test_returns_subset_of_scan(self) -> None:
        out = parse_view_providers_query("chatgpt,gemini", ["chatgpt", "gemini", "claude"])
        self.assertEqual(out, ["chatgpt", "gemini"])

    def test_ignores_providers_not_in_scan(self) -> None:
        out = parse_view_providers_query("chatgpt,claude", ["chatgpt"])
        self.assertEqual(out, ["chatgpt"])

    def test_empty_returns_none(self) -> None:
        self.assertIsNone(parse_view_providers_query("", ["chatgpt"]))
        self.assertIsNone(parse_view_providers_query(None, ["chatgpt"]))


class TestPrunePromptsRawEmptyRuns(unittest.TestCase):
    def test_drops_providers_without_text(self) -> None:
        prompts = [
            {
                "prompt_id": "p1",
                "prompt_text": "test",
                "by_provider": {
                    "chatgpt": [
                        {"run_index": 1, "response_text": "Hello"},
                        {"run_index": 2, "response_text": ""},
                    ],
                    "gemini": [{"run_index": 1, "response_text": "   "}],
                },
            }
        ]
        out = prune_prompts_raw_empty_runs(prompts)
        self.assertEqual(list(out[0]["by_provider"].keys()), ["chatgpt"])
        self.assertEqual(len(out[0]["by_provider"]["chatgpt"]), 1)
        self.assertEqual(out[0]["by_provider"]["chatgpt"][0]["response_text"], "Hello")


if __name__ == "__main__":
    unittest.main()
