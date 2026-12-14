"""Helpers de fast_scan / persistencia incremental."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.dashboard.fast_scan_persist import apply_live_prompt_placeholders, pending_providers_from_counts


class TestPendingProviders(unittest.TestCase):
    def test_missing_gemini_while_running(self) -> None:
        pending = pending_providers_from_counts(
            ["chatgpt", "aioverview", "gemini"],
            {"chatgpt": 2, "aioverview": 1},
            runs_per_llm=2,
            cloro_done=False,
        )
        self.assertEqual(pending, ["aioverview", "gemini"])

    def test_prompt_count_scales_needed_runs(self) -> None:
        pending = pending_providers_from_counts(
            ["chatgpt", "gemini"],
            {"chatgpt": 5, "gemini": 6},
            runs_per_llm=2,
            prompt_count=3,
            cloro_done=False,
        )
        self.assertEqual(pending, ["chatgpt"])

    def test_none_pending_when_cloro_done(self) -> None:
        pending = pending_providers_from_counts(
            ["chatgpt", "gemini"],
            {"chatgpt": 1},
            runs_per_llm=2,
            cloro_done=True,
        )
        self.assertEqual(pending, [])


class TestLivePromptPlaceholders(unittest.TestCase):
    def test_adds_pending_gemini_cell(self) -> None:
        rows, providers = apply_live_prompt_placeholders(
            [
                {
                    "prompt_id": "p1",
                    "prompt_text": "mejor seo",
                    "cells": {"chatgpt": {"mentioned_count": 1, "total": 2, "position": "#1"}},
                    "visibility_pct": 50,
                }
            ],
            prompt_specs=[{"id": "p1", "text": "mejor seo"}],
            expected_providers=["chatgpt", "gemini"],
            pending_providers=["gemini"],
            cloro_done=False,
        )
        self.assertEqual(providers, ["chatgpt", "gemini"])
        self.assertTrue(rows[0]["cells"]["gemini"]["pending"])
        self.assertFalse(rows[0]["cells"]["chatgpt"]["pending"])

    def test_creates_row_when_no_results_yet(self) -> None:
        rows, _ = apply_live_prompt_placeholders(
            [],
            prompt_specs=[{"id": "p1", "text": "hola"}],
            expected_providers=["chatgpt"],
            pending_providers=["chatgpt"],
            cloro_done=False,
        )
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["cells"]["chatgpt"]["pending"])
        self.assertTrue(rows[0]["visibility_pending"])


class TestFastScanLlmResultsComplete(unittest.TestCase):
    def test_ready_when_persisted_matches_expected(self) -> None:
        from types import SimpleNamespace

        from app.dashboard.fast_scan_persist import fast_scan_llm_results_complete

        scan = SimpleNamespace(
            summary={"progressive": {"expected_tasks": 12, "persisted_tasks": 12}},
        )
        self.assertTrue(fast_scan_llm_results_complete(scan, 12))
        self.assertFalse(
            fast_scan_llm_results_complete(
                SimpleNamespace(summary={"progressive": {"expected_tasks": 12, "persisted_tasks": 4}}),
                4,
            )
        )
        self.assertTrue(
            fast_scan_llm_results_complete(
                SimpleNamespace(summary={"progressive": {"expected_tasks": 12, "persisted_tasks": 0}}),
                12,
            )
        )


class TestResolveFastScanFlag(unittest.TestCase):
    def test_manual_request_is_fast_for_every_plan(self) -> None:
        from app.dashboard.enqueue_scan import resolve_fast_scan_flag
        from app.plans import PLAN_INICIAL, PLAN_PRUEBA, is_trial_plan_user

        trial = SimpleNamespace(plan=PLAN_PRUEBA, email="trial@example.com")
        paid = SimpleNamespace(plan=PLAN_INICIAL, email="paid@example.com")
        admin = SimpleNamespace(plan="admin", email="admin@example.com")

        self.assertTrue(is_trial_plan_user(trial))
        self.assertFalse(is_trial_plan_user(paid))
        self.assertFalse(is_trial_plan_user(admin))
        self.assertTrue(resolve_fast_scan_flag(owner=trial, requested=False, actor=trial))
        self.assertFalse(resolve_fast_scan_flag(owner=paid, requested=False, actor=paid))
        self.assertTrue(resolve_fast_scan_flag(owner=paid, requested=True, actor=paid))
        self.assertTrue(resolve_fast_scan_flag(owner=paid, requested=True, actor=admin))


class TestUpsertVisibilityHistory(unittest.TestCase):
    def test_adds_live_scan_point(self) -> None:
        from types import SimpleNamespace

        from app.dashboard.routes import _upsert_visibility_history_point

        scan = SimpleNamespace(id="live", started_at=None)
        hist = [
            {"scan_id": "old", "started_at": "2026-06-20T00:00:00", "visibility_pct": 0.0},
        ]
        out = _upsert_visibility_history_point(hist, scan, 100.0)
        self.assertEqual(len(out), 2)
        live = next(p for p in out if p["scan_id"] == "live")
        self.assertEqual(live["visibility_pct"], 100.0)

    def test_updates_existing_scan_point(self) -> None:
        from types import SimpleNamespace

        from app.dashboard.routes import _upsert_visibility_history_point

        scan = SimpleNamespace(id="s1", started_at=None)
        hist = [{"scan_id": "s1", "started_at": "2026-08-19T00:00:00", "visibility_pct": 0.0, "note": "n"}]
        out = _upsert_visibility_history_point(hist, scan, 42.5)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["visibility_pct"], 42.5)
        self.assertEqual(out[0]["note"], "n")


if __name__ == "__main__":
    unittest.main()
