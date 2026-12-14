"""Perplexity del scan va por DataForSEO live; Cloro queda como fallback explícito."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from app.dashboard.cloro_api import _query_llm
from app.dashboard.dataforseo_client import (
    _DEFAULT_PERPLEXITY_MODEL,
    _resolve_perplexity_model_name,
    parse_perplexity_llm_response_result,
    query_perplexity_llm_for_scan,
)
from app.dashboard.llm_scan_config import is_dataforseo_llm_provider, perplexity_via_dataforseo
from app.dashboard.scan_api_costs import _dataforseo_tasks_cost_sum


_ROW = {
    "model_name": "sonar",
    "input_tokens": 40,
    "output_tokens": 120,
    "web_search": True,
    "money_spent": 0.006,
    "fan_out_queries": ["clinicas dentales montevideo", {"query": "mejores dentistas pocitos"}],
    "items": [
        {
            "type": "message",
            "sections": [
                {
                    "type": "text",
                    "text": "<think>buscar fuentes locales</think>\n\nEn Montevideo destacan varias clínicas.",
                    "annotations": [
                        {"title": "Ejemplo", "url": "https://example.com/clinica"},
                        {"title": "Duplicada", "url": "https://example.com/clinica/"},
                    ],
                }
            ],
        }
    ],
}


class TestPerplexityParser(unittest.TestCase):
    def test_strips_think_keeps_answer_sources_and_fanout(self) -> None:
        text, sources, queries = parse_perplexity_llm_response_result(_ROW)
        self.assertNotIn("<think>", text)
        self.assertIn("Montevideo", text)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["url"], "https://example.com/clinica")
        self.assertEqual(sources[0]["label"], "Ejemplo")
        self.assertEqual(queries, ["clinicas dentales montevideo", "mejores dentistas pocitos"])

    def test_unclosed_think_keeps_inner_text(self) -> None:
        text, _, _ = parse_perplexity_llm_response_result(
            {"items": [{"type": "message", "sections": [{"type": "text", "text": "<think>solo esto"}]}]}
        )
        self.assertIn("solo esto", text)
        self.assertNotIn("<think>", text)

    def test_empty(self) -> None:
        self.assertEqual(parse_perplexity_llm_response_result(None), ("", [], []))


class TestPerplexityRouting(unittest.TestCase):
    def test_default_engine_is_dataforseo(self) -> None:
        with patch.dict("os.environ", {}, clear=False):
            import os

            os.environ.pop("PERPLEXITY_ENGINE", None)
            self.assertTrue(perplexity_via_dataforseo())
            self.assertTrue(is_dataforseo_llm_provider("perplexity"))
            self.assertTrue(is_dataforseo_llm_provider("claude"))
            self.assertFalse(is_dataforseo_llm_provider("chatgpt"))

    def test_cloro_flag_keeps_perplexity_on_cloro(self) -> None:
        with patch.dict("os.environ", {"PERPLEXITY_ENGINE": "cloro"}):
            self.assertFalse(perplexity_via_dataforseo())
            self.assertFalse(is_dataforseo_llm_provider("perplexity"))
            self.assertTrue(is_dataforseo_llm_provider("claude"))

    def test_query_llm_calls_dataforseo_only_for_perplexity(self) -> None:
        with patch.dict("os.environ", {"PERPLEXITY_ENGINE": "dataforseo"}):
            with patch(
                "app.dashboard.dataforseo_client.query_perplexity_llm_for_scan",
                return_value={"provider": "perplexity", "success": True, "text": "ok"},
            ) as dfs:
                with patch("app.dashboard.cloro_api._query_one") as cloro:
                    out = _query_llm("mejores clínicas en Montevideo", "UY", "perplexity")
        dfs.assert_called_once_with("mejores clínicas en Montevideo", "UY")
        cloro.assert_not_called()
        self.assertTrue(out["success"])

    def test_query_llm_cloro_flag_stays_on_monitor(self) -> None:
        with patch.dict("os.environ", {"PERPLEXITY_ENGINE": "cloro"}):
            with patch("app.dashboard.cloro_api._query_one", return_value={"success": True, "text": "cloro"}) as cloro:
                _query_llm("hola", "UY", "perplexity")
        cloro.assert_called_once()


class TestPerplexityModelResolution(unittest.TestCase):
    def test_unknown_model_falls_back_to_sonar(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "DATAFORSEO_PERPLEXITY_MODEL": "sonar-obsolete",
                "DATAFORSEO_LOGIN": "x",
                "DATAFORSEO_PASSWORD": "y",
            },
        ):
            with patch(
                "app.dashboard.dataforseo_client.list_perplexity_llm_models",
                return_value=["sonar", "sonar-pro", "sonar-reasoning-pro"],
            ):
                self.assertEqual(_resolve_perplexity_model_name(), _DEFAULT_PERPLEXITY_MODEL)


class TestPerplexityScanShape(unittest.TestCase):
    def test_success_shape_matches_scan_persist(self) -> None:
        payload = {
            "status_code": 20000,
            "cost": 0.008,
            "tasks": [
                {
                    "status_code": 20000,
                    "status_message": "Ok.",
                    "cost": 0.008,
                    "result": [_ROW],
                }
            ],
        }
        with patch("app.dashboard.dataforseo_client.configured", return_value=True):
            with patch("app.dashboard.dataforseo_client._resolve_perplexity_model_name", return_value="sonar"):
                with patch("app.dashboard.dataforseo_client._post_json", return_value=payload):
                    out = query_perplexity_llm_for_scan("mejores clínicas dentales en Montevideo", "UY")
        self.assertTrue(out["success"])
        self.assertEqual(out["provider"], "perplexity")
        self.assertIn("Montevideo", out["text"])
        self.assertEqual(out["sources"][0]["url"], "https://example.com/clinica")
        self.assertEqual(out["cloro_extracts"]["engine"], "dataforseo")
        self.assertEqual(out["cloro_extracts"]["search_queries"][0], "clinicas dentales montevideo")
        self.assertEqual(out["dfs_cost_usd"], 0.008)
        self.assertEqual(out["model"], "sonar")


class TestDataForSeoCostSum(unittest.TestCase):
    def test_does_not_double_count_root_and_task_cost(self) -> None:
        data = {"cost": 0.008312, "tasks": [{"cost": 0.008312}, {"cost": 0.001}]}
        self.assertAlmostEqual(_dataforseo_tasks_cost_sum(data), 0.009312)

    def test_falls_back_to_root_when_tasks_have_no_cost(self) -> None:
        self.assertEqual(_dataforseo_tasks_cost_sum({"cost": 0.002, "tasks": [{}]}), 0.002)


if __name__ == "__main__":
    unittest.main()
