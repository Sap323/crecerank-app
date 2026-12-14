"""Tests for playbook content brief service."""

import os
from unittest.mock import MagicMock, patch

from app.dashboard.playbook_content_brief import (
    _heuristic_brief,
    _sanitize_brief_for_client,
    get_playbook_content_brief,
)


def test_sanitize_brief_strips_technical_fields():
    raw = {
        "content_type": "Comentario",
        "format": "Hilo",
        "summary": "Publicá un comentario útil.",
        "draft_excerpt": "Texto listo.",
        "mapped_prompt": "a1295e3f-fb6c-49a8-b578-ef5abd9075c1",
        "fanout_queries_used": ["query one", "query two"],
        "why_this_works": "Porque alinea con fan-out.",
        "hook": "Gancho",
    }
    clean = _sanitize_brief_for_client(raw)
    assert "mapped_prompt" not in clean
    assert "fanout_queries_used" not in clean
    assert "why_this_works" not in clean
    assert clean["summary"] == "Publicá un comentario útil."


    brief = _heuristic_brief(
        channel="reddit",
        playbook_slot="reddit_comment",
        idea={"title": "Hilo X", "suggested_comment": "Gran punto sobre SEO local."},
        english=False,
    )
    assert brief["content_type"] == "Participación en Reddit"
    assert "SEO local" in brief["draft_excerpt"]


def test_heuristic_brief_english():
    brief = _heuristic_brief(
        channel="youtube",
        playbook_slot="youtube",
        idea={"title": "Video test", "format": "Tutorial"},
        english=True,
    )
    assert brief["content_type"] == "YouTube video"


@patch("app.dashboard.playbook_content_brief._save_brief_cache")
@patch("app.dashboard.playbook_content_brief._openai_brief", return_value=None)
@patch("app.dashboard.playbook_content_brief._brand_prompts", return_value=[{"prompt_id": "p1", "text": "Mejores agencias SEO"}])
@patch("app.dashboard.playbook_content_brief._fanout_for_brand", return_value=["agencias seo argentina"])
def test_get_brief_heuristic_fallback(mock_fanout, mock_prompts, mock_openai, mock_save):
    brand = MagicMock()
    brand.id = "brand-1"
    brand.url = "https://example.com"
    brand.official_name = "Example"
    brand.country_iso = "AR"
    brand.content_recommendations_cache = {}
    brand.query_fanout_cache = {}

    db = MagicMock()
    out = get_playbook_content_brief(
        db,
        brand=brand,
        task_id="m1_q1_youtube_1_content_1",
        channel="youtube",
        playbook_slot="youtube",
        idea_context={"title": "Video demo", "format": "Tutorial"},
        fortnight_title="Base técnica",
    )
    assert out["ok"] is True
    assert out["copy_source"] == "heuristic"
    assert out["brief"]["content_type"]


@patch("app.dashboard.playbook_content_brief._save_brief_cache")
@patch("app.dashboard.playbook_content_brief._openai_brief", return_value=None)
@patch("app.dashboard.playbook_content_brief._brand_prompts", return_value=[])
@patch("app.dashboard.playbook_content_brief._fanout_for_brand", return_value=[])
def test_get_brief_cache_hit(mock_fanout, mock_prompts, mock_openai, mock_save):
    brand = MagicMock()
    brand.id = "brand-1"
    brand.country_iso = "AR"
    brand.content_recommendations_cache = {
        "playbook_briefs": {
            "task_cached": {
                "brief": {"content_type": "Cached", "format": "x"},
                "copy_source": "openai",
                "generated_at": "2026-01-01T00:00:00+00:00",
            }
        }
    }
    brand.query_fanout_cache = {}

    db = MagicMock()
    out = get_playbook_content_brief(
        db,
        brand=brand,
        task_id="task_cached",
        channel="linkedin",
    )
    assert out["cached"] is True
    assert out["brief"]["content_type"] == "Cached"
    mock_openai.assert_not_called()


def test_brief_model_defaults_to_gpt6_luna():
    from app.dashboard.playbook_content_brief import _DEFAULT_BRIEF_MODEL, _brief_model

    assert _DEFAULT_BRIEF_MODEL == "gpt-6-luna"
    assert _brief_model() == "gpt-6-luna" or os.getenv("OPENAI_PLAYBOOK_BRIEF_MODEL") or os.getenv("OPENAI_CONTENT_PLAN_MODEL")


def test_attach_reddit_threads_from_content_plan():
    from types import SimpleNamespace

    from app.dashboard.playbook_content_brief import attach_reddit_threads_to_playbook_ui

    brand = SimpleNamespace(
        id="b1",
        url="https://example.com",
        country_iso="AR",
        official_name="Example",
        ahrefs_cache={},
        content_recommendations_cache={
            "plan": {
                "ideas": [
                    {
                        "order": 1,
                        "channel": "reddit",
                        "thread_url": "https://reddit.com/r/test/comments/abc123/title",
                        "title": "Hilo del plan",
                    }
                ]
            },
            "playbook_reddit_threads": {"used_keys": [], "by_task": {}},
        },
    )
    months = [
        {
            "fortnights": [
                {
                    "content_integrated": {
                        "reddit": [
                            {
                                "playbook_task_id": "m1_q1_reddit_post_1_content_1",
                                "order": 1,
                                "title": "Participar en Reddit",
                            }
                        ]
                    }
                }
            ]
        }
    ]

    def fake_meta(url):
        return {
            "title": "Hilo del plan",
            "author": "user1",
            "archived": False,
            "locked": False,
        }

    import app.dashboard.playbook_content_brief as pcb

    orig = pcb._reddit_thread_meta
    pcb._reddit_thread_meta = fake_meta
    try:
        attach_reddit_threads_to_playbook_ui(months, brand, db=None, prompts=[])
    finally:
        pcb._reddit_thread_meta = orig

    item = months[0]["fortnights"][0]["content_integrated"]["reddit"][0]
    assert "reddit.com" in str(item.get("thread_url") or "")


def test_resolve_playbook_reddit_thread_registers(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.dashboard.playbook_content_brief import resolve_playbook_reddit_thread

    brand = SimpleNamespace(
        id="b1",
        url="https://example.com",
        country_iso="AR",
        official_name="Example",
        ahrefs_cache={},
        content_recommendations_cache={"playbook_reddit_threads": {"used_keys": [], "by_task": {}}},
    )
    db = MagicMock()

    monkeypatch.setattr(
        "app.dashboard.playbook_content_brief._resolve_reddit_thread",
        lambda *a, **k: {"url": "https://reddit.com/r/x/comments/y/z", "title": "Hilo"},
    )
    monkeypatch.setattr(
        "app.dashboard.playbook_content_brief._register_playbook_reddit_thread",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "app.dashboard.playbook_content_brief._brand_prompts",
        lambda *a, **k: [],
    )

    out = resolve_playbook_reddit_thread(db, brand, task_id="task1", idea={})
    assert out["ok"] is True
    assert "reddit.com" in out["thread_url"]

    from app.dashboard.content_plan_reddit_serp import reddit_thread_is_commentable

    assert reddit_thread_is_commentable(None) is False
    assert reddit_thread_is_commentable({}) is False
    assert reddit_thread_is_commentable({"title": "Active thread", "author": "user1"}) is True
    assert reddit_thread_is_commentable({"title": "x", "archived": True}) is False
    assert reddit_thread_is_commentable({"title": "x", "locked": True}) is False
    assert reddit_thread_is_commentable({"title": "x", "removed": True}) is False
    assert reddit_thread_is_commentable({"title": "x", "removed_by_category": "moderator"}) is False
    assert reddit_thread_is_commentable({"title": "[removed]", "author": "user1"}) is False
    assert reddit_thread_is_commentable({"title": "x", "author": "[deleted]"}) is False
    assert reddit_thread_is_commentable({"title": "x", "selftext": "[removed]"}) is False

    from app.dashboard.content_plan_reddit_serp import plan_without_closed_reddit_threads

    def meta(url):
        if "closed" in url:
            return {"title": "Cerrado", "author": "alice", "archived": True}
        return {"title": "Abierto", "author": "alice"}

    monkeypatch.setattr("app.dashboard.content_plan_reddit_serp._reddit_thread_meta", meta)
    filtered = plan_without_closed_reddit_threads(
        {
            "ideas": [
                {"channel": "reddit", "thread_url": "https://www.reddit.com/r/seo/comments/closed1/t", "title": "Cerrado"},
                {"channel": "reddit", "thread_url": "https://www.reddit.com/r/seo/comments/open222/t", "title": "Abierto"},
                {"channel": "youtube", "title": "Video"},
            ]
        }
    )
    urls = [i.get("thread_url") for i in filtered["ideas"]]
    assert "https://www.reddit.com/r/seo/comments/open222/t" in urls
    assert all("closed" not in str(u or "") for u in urls)
    assert any(i.get("channel") == "youtube" for i in filtered["ideas"])


def test_reddit_threads_from_citation_sources_ranks_by_relevance():
    from app.dashboard.playbook_content_brief import _reddit_threads_from_citation_sources

    def fake_meta(url):
        return {"title": "Thread", "author": "user1", "archived": False, "locked": False}

    import app.dashboard.playbook_content_brief as pcb

    orig = pcb._reddit_thread_meta
    pcb._reddit_thread_meta = fake_meta
    try:
        sources = [
            {
                "url": "https://reddit.com/r/low/comments/aaa111/t",
                "relevance_score": 0.2,
                "relevance_meta": {"citations_domain_scan": 1},
            },
            {
                "url": "https://reddit.com/r/high/comments/bbb222/t",
                "relevance_score": 0.9,
                "relevance_meta": {"citations_domain_scan": 5, "domain_relevance_pct": 80},
            },
        ]
        threads = _reddit_threads_from_citation_sources(sources)
        assert len(threads) == 2
        assert "bbb222" in threads[0]["url"]
    finally:
        pcb._reddit_thread_meta = orig


def test_resolve_reddit_thread_prefers_citation_sources_over_serp(monkeypatch):
    from types import SimpleNamespace

    from app.dashboard.playbook_content_brief import _resolve_reddit_thread

    brand = SimpleNamespace(
        id="b1",
        url="https://example.com",
        country_iso="AR",
        official_name="Example",
        ahrefs_cache={},
        content_recommendations_cache={"playbook_reddit_threads": {"used_keys": [], "by_task": {}}},
    )

    def fake_meta(url):
        return {"title": "Cited thread", "author": "user1", "archived": False, "locked": False}

    import app.dashboard.playbook_content_brief as pcb

    orig = pcb._reddit_thread_meta
    pcb._reddit_thread_meta = fake_meta

    serp_called = {"n": 0}

    def fake_serp(*a, **k):
        serp_called["n"] += 1
        return ([{"url": "https://reddit.com/r/serp/comments/zzz999/t", "title": "SERP"}], None)

    monkeypatch.setattr(
        "app.dashboard.playbook_content_brief.fetch_reddit_threads_for_content_plan",
        fake_serp,
    )
    try:
        citation_sources = [
            {
                "url": "https://reddit.com/r/cited/comments/abc123/title",
                "relevance_score": 0.8,
                "relevance_meta": {"citations_domain_scan": 3},
            }
        ]
        out = _resolve_reddit_thread(
            brand,
            [{"text": "agencias seo argentina"}],
            {},
            citation_sources=citation_sources,
        )
        assert out is not None
        assert "abc123" in out["url"]
        assert serp_called["n"] == 0
    finally:
        pcb._reddit_thread_meta = orig


def test_build_reddit_brief_fast_skips_openai_and_serp(monkeypatch):
    from types import SimpleNamespace

    from app.dashboard.playbook_content_brief import _build_reddit_brief_fast, get_playbook_content_brief

    brand = SimpleNamespace(
        id="b1",
        url="https://example.com",
        country_iso="AR",
        official_name="Example",
        ahrefs_cache={},
        content_recommendations_cache={
            "plan": {"ideas": []},
            "playbook_reddit_threads": {"used_keys": [], "by_task": {}},
        },
        query_fanout_cache={},
    )
    prompts = [{"text": "agencias seo argentina"}]
    idea = {
        "title": "Participar en Reddit",
        "subtitle": "Comentario útil alineado a un prompt de la marca.",
        "thread_url": "https://reddit.com/r/seo/comments/abc123/title",
        "thread_title": "Hilo citado",
    }
    citation_sources = [
        {
            "url": "https://reddit.com/r/seo/comments/abc123/title",
            "title": "Hilo citado",
            "relevance_score": 0.8,
        }
    ]

    openai_called = {"n": 0}
    serp_called = {"n": 0}

    monkeypatch.setattr(
        "app.dashboard.playbook_content_brief._openai_brief",
        lambda *a, **k: openai_called.__setitem__("n", openai_called["n"] + 1) or None,
    )
    monkeypatch.setattr(
        "app.dashboard.playbook_content_brief.fetch_reddit_threads_for_content_plan",
        lambda *a, **k: serp_called.__setitem__("n", serp_called["n"] + 1) or ([], None),
    )
    monkeypatch.setattr(
        "app.dashboard.playbook_content_brief._reddit_thread_meta",
        lambda url: {"title": "Hilo citado", "author": "user1", "archived": False, "locked": False},
    )

    brief, thread, source = _build_reddit_brief_fast(
        brand=brand,
        prompts=prompts,
        idea_context=idea,
        task_id="m1_q1_reddit_post_1_content_1",
        playbook_slot="reddit_post",
        citation_sources=citation_sources,
        english=False,
    )
    assert source == "heuristic"
    assert "Comentario útil" in brief["summary"]
    assert "abc123" in (thread or {}).get("url", brief.get("thread_url", ""))
    assert openai_called["n"] == 0
    assert serp_called["n"] == 0

    db = MagicMock()
    monkeypatch.setattr("app.dashboard.playbook_content_brief._save_brief_cache", lambda *a, **k: None)
    monkeypatch.setattr("app.dashboard.playbook_content_brief._register_playbook_reddit_thread", lambda *a, **k: None)
    monkeypatch.setattr("app.dashboard.playbook_content_brief._brand_prompts", lambda *a, **k: prompts)
    monkeypatch.setattr("app.dashboard.playbook_content_brief.citation_sources_for_brand", lambda *a, **k: citation_sources)
    out = get_playbook_content_brief(
        db,
        brand=brand,
        task_id="task_reddit_fast",
        channel="reddit",
        playbook_slot="reddit_post",
        idea_context=idea,
    )
    assert out["ok"] is True
    assert out["copy_source"] == "heuristic"
    assert openai_called["n"] == 0
    assert serp_called["n"] == 0


def test_attach_reddit_threads_skips_archived(monkeypatch):
    from types import SimpleNamespace

    from app.dashboard.playbook_content_brief import attach_reddit_threads_to_playbook_ui

    def meta(url):
        if "cite456" in url:
            return {"title": "Archived", "author": "user1", "archived": True}
        return {"title": "Open thread", "author": "user1", "archived": False, "locked": False}

    monkeypatch.setattr("app.dashboard.playbook_content_brief._reddit_thread_meta", meta)

    brand = SimpleNamespace(
        id="b1",
        url="https://example.com",
        country_iso="AR",
        official_name="Example",
        ahrefs_cache={},
        content_recommendations_cache={
            "plan": {"ideas": []},
            "playbook_reddit_threads": {"used_keys": [], "by_task": {}},
        },
    )
    months = [
        {
            "fortnights": [
                {
                    "content_integrated": {
                        "reddit": [
                            {
                                "playbook_task_id": "m1_q1_reddit_post_1_content_1",
                                "order": 1,
                                "title": "Participar en Reddit",
                            }
                        ]
                    }
                }
            ]
        }
    ]
    citation_sources = [
        {
            "url": "https://reddit.com/r/seo/comments/cite456/title",
            "title": "Hilo archivado",
            "relevance_score": 0.9,
            "relevance_meta": {"citations_domain_scan": 4},
        },
        {
            "url": "https://reddit.com/r/seo/comments/open789/title",
            "title": "Hilo abierto",
            "relevance_score": 0.4,
            "relevance_meta": {"citations_domain_scan": 1},
        },
    ]
    attach_reddit_threads_to_playbook_ui(months, brand, db=None, prompts=[], citation_sources=citation_sources)
    item = months[0]["fortnights"][0]["content_integrated"]["reddit"][0]
    assert "open789" in str(item.get("thread_url") or "")
    assert "cite456" not in str(item.get("thread_url") or "")


def test_attach_reddit_threads_from_citation_sources():
    from types import SimpleNamespace

    from app.dashboard.playbook_content_brief import attach_reddit_threads_to_playbook_ui

    brand = SimpleNamespace(
        id="b1",
        url="https://example.com",
        country_iso="AR",
        official_name="Example",
        ahrefs_cache={},
        content_recommendations_cache={
            "plan": {"ideas": []},
            "playbook_reddit_threads": {"used_keys": [], "by_task": {}},
        },
    )
    months = [
        {
            "fortnights": [
                {
                    "content_integrated": {
                        "reddit": [
                            {
                                "playbook_task_id": "m1_q1_reddit_post_1_content_1",
                                "order": 1,
                                "title": "Participar en Reddit",
                            }
                        ]
                    }
                }
            ]
        }
    ]

    def fake_meta(url):
        return {"title": "Cited thread", "author": "user1", "archived": False, "locked": False}

    import app.dashboard.playbook_content_brief as pcb

    orig = pcb._reddit_thread_meta
    pcb._reddit_thread_meta = fake_meta
    try:
        citation_sources = [
            {
                "url": "https://reddit.com/r/seo/comments/cite456/title",
                "relevance_score": 0.7,
                "relevance_meta": {"citations_domain_scan": 2},
            }
        ]
        attach_reddit_threads_to_playbook_ui(months, brand, db=None, prompts=[], citation_sources=citation_sources)
    finally:
        pcb._reddit_thread_meta = orig

    item = months[0]["fortnights"][0]["content_integrated"]["reddit"][0]
    assert "cite456" in str(item.get("thread_url") or "")
