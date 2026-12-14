"""Tarjetas by_provider alineadas con la tabla de prompts visibles."""
from __future__ import annotations

import unittest

from app.dashboard.panel_cache import (
    align_summary_to_visible_prompt_rows,
    drop_prompt_rows_by_id,
    visibility_pct_from_prompt_rows,
)


class TestAlignSummaryToVisiblePromptRows(unittest.TestCase):
    def test_excludes_deleted_prompt_mentions(self) -> None:
        summary = {
            "by_provider": {
                "chatgpt": {"mentioned": 2, "total": 44},
                "perplexity": {"mentioned": 1, "total": 44},
                "claude": {"mentioned": 2, "total": 24},
            },
            "mentions_count": 5,
            "total_queries": 112,
            "total_prompts": 22,
            "prompts_with_mention": 3,
        }
        rows = [
            {
                "prompt_id": "active-1",
                "deleted": False,
                "cells": {
                    "chatgpt": {"mentioned_count": 0, "total": 2},
                    "perplexity": {"mentioned_count": 0, "total": 2},
                    "claude": {"mentioned_count": 2, "total": 2},
                },
            },
            {
                "prompt_id": "active-2",
                "deleted": False,
                "cells": {
                    "chatgpt": {"mentioned_count": 0, "total": 2},
                    "perplexity": {"mentioned_count": 0, "total": 2},
                    "claude": {"mentioned_count": 0, "total": 2},
                },
            },
            {
                "prompt_id": "deleted-with-mentions",
                "deleted": True,
                "cells": {
                    "chatgpt": {"mentioned_count": 2, "total": 2},
                    "perplexity": {"mentioned_count": 1, "total": 2},
                    "claude": {"mentioned_count": 0, "total": 0},
                },
            },
        ]
        out = align_summary_to_visible_prompt_rows(
            summary, rows, ["chatgpt", "perplexity", "claude"]
        )
        self.assertEqual(out["by_provider"]["chatgpt"], {"mentioned": 0, "total": 4})
        self.assertEqual(out["by_provider"]["perplexity"], {"mentioned": 0, "total": 4})
        self.assertEqual(out["by_provider"]["claude"], {"mentioned": 2, "total": 4})
        self.assertEqual(out["mentions_count"], 2)
        self.assertEqual(out["total_queries"], 12)
        self.assertEqual(out["total_prompts"], 2)
        self.assertEqual(out["prompts_with_mention"], 1)
        self.assertEqual(summary["by_provider"]["chatgpt"]["mentioned"], 2)

    def test_empty_rows_zero_out_cards(self) -> None:
        out = align_summary_to_visible_prompt_rows(
            {"by_provider": {"chatgpt": {"mentioned": 2, "total": 44}}},
            [],
            ["chatgpt"],
        )
        self.assertEqual(out["by_provider"]["chatgpt"], {"mentioned": 0, "total": 0})
        self.assertEqual(out["mentions_count"], 0)
        self.assertEqual(out["total_prompts"], 0)

    def test_drop_moved_prompt_and_recompute_visibility(self) -> None:
        rows = [
            {
                "prompt_id": "stay",
                "deleted": False,
                "cells": {"chatgpt": {"mentioned_count": 1, "total": 2}},
            },
            {
                "prompt_id": "moved",
                "deleted": False,
                "cells": {"chatgpt": {"mentioned_count": 2, "total": 2}},
            },
        ]
        visible = drop_prompt_rows_by_id(rows, {"moved"})
        self.assertEqual([row["prompt_id"] for row in visible], ["stay"])
        self.assertEqual(visibility_pct_from_prompt_rows(visible), 50.0)
        self.assertIsNone(visibility_pct_from_prompt_rows([]))


if __name__ == "__main__":
    unittest.main()
