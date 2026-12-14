"""SERP Standard poll-until-ready (Exp5 intermittency fix)."""
from __future__ import annotations

from unittest.mock import patch

from app.dashboard import dataforseo_client as dfs


def test_serp_standard_polls_until_ready():
    task_post = {
        "status_code": 20000,
        "tasks": [{"id": "task-abc", "status_code": 20100, "status_message": "Task Created."}],
    }
    pending = {
        "status_code": 20000,
        "tasks": [{"id": "task-abc", "status_code": 40602, "status_message": "Task In Queue."}],
    }
    ready = {
        "status_code": 20000,
        "tasks": [
            {
                "id": "task-abc",
                "status_code": 20000,
                "status_message": "Ok.",
                "result": [
                    {
                        "items": [
                            {"type": "organic", "url": "https://a.example/", "rank_group": 1},
                        ]
                    }
                ],
            }
        ],
    }

    with patch.object(dfs, "configured", return_value=True), patch.object(
        dfs, "_post_json", return_value=task_post
    ) as post, patch.object(dfs, "_get_json", side_effect=[pending, ready]) as get, patch.object(
        dfs.time, "sleep", return_value=None
    ):
        serp = dfs.serp_google_organic(
            "query es",
            2724,
            "es",
            100,
            load_async_ai_overview=True,
            method="standard",
            timeout_s=30,
        )

    assert serp is not None
    assert serp["items"][0]["url"] == "https://a.example/"
    assert post.call_args[0][0] == "serp/google/organic/task_post"
    assert get.call_count == 2
    assert "task-abc" in get.call_args_list[-1][0][0]


def test_fetch_page_detail_reports_empty_content():
    ok_empty = {
        "status_code": 20000,
        "tasks": [{"status_code": 20000, "result": [{"items": [{"page_as_markdown": ""}]}]}],
    }
    with patch.object(dfs, "_credentials", return_value=("u", "p")), patch.object(
        dfs, "_post_json", return_value=ok_empty
    ):
        text, err = dfs.fetch_page_text_content_parsing_live_detail("https://example.com/x")
    assert text == ""
    assert err == "empty_content"
