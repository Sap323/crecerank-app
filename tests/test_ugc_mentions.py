"""UGC mention URL filters and copy fallbacks."""
from __future__ import annotations

from datetime import datetime, timezone

from app.dashboard.geo_playbook import _scan_finished_without_error, merge_citation_sources
from app.dashboard.ugc_mention_copy import (
    brand_mentions,
    comment_cites_raw_title,
    comments_look_robotic,
    comments_overlap,
    extract_content_anchors,
    heuristic_ugc_copy,
    human_topic_phrase,
    looks_mashed,
    paraphrase_topic_for_comment,
    post_invites_brand_mention,
    ugc_output_english,
    validate_comment_batch,
)
from app.dashboard.ugc_mention_urls import (
    citation_relevance,
    classify_ugc_url,
    display_ugc_title,
    is_blocked_ugc_text,
    is_generic_channel_title,
    is_removed_ugc_text,
    linkedin_published_at_from_url,
    linkedin_title_from_url,
    normalize_ugc_url,
    tidy_ugc_caption,
    parse_ugc_datetime,
    pick_balanced_ugc,
    youtube_video_id,
)


def test_failed_scan_is_not_used_for_citations():
    class _Scan:
        def __init__(self, **kw):
            self.finished_at = kw.get("finished_at", "x")
            self.execution_status = kw.get("execution_status")
            self.summary = kw.get("summary")

    assert _scan_finished_without_error(_Scan(execution_status="completed", summary={})) is True
    assert _scan_finished_without_error(_Scan(execution_status="failed", summary={"error": "x"})) is False
    assert _scan_finished_without_error(_Scan(finished_at=None)) is False


def test_merge_citation_sources_keeps_highest_relevance():
    merged = merge_citation_sources(
        [
            {"url": "https://www.reddit.com/r/seo/comments/abc", "relevance_score": 40, "citation_count": 2},
            {"url": "https://www.reddit.com/r/seo/comments/abc", "relevance_score": 90, "citation_count": 3, "label": "Hilo"},
            {"url": "https://www.youtube.com/watch?v=xyz", "relevance_score": 10, "citation_count": 1},
        ]
    )
    by_url = {r["url"]: r for r in merged}
    assert by_url["https://www.reddit.com/r/seo/comments/abc"]["relevance_score"] == 90
    assert by_url["https://www.reddit.com/r/seo/comments/abc"]["citation_count"] == 5
    assert by_url["https://www.reddit.com/r/seo/comments/abc"]["label"] == "Hilo"
    assert len(merged) == 2


def test_classify_commentable_youtube_reddit_linkedin_instagram():
    assert classify_ugc_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "youtube"
    assert classify_ugc_url("https://youtu.be/dQw4w9WgXcQ") == "youtube"
    assert classify_ugc_url("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "youtube"
    assert classify_ugc_url("https://www.youtube.com/@channel") is None
    assert classify_ugc_url("https://www.reddit.com/r/seo/comments/abc123/title/") == "reddit"
    assert classify_ugc_url("https://www.reddit.com/r/seo/") is None
    assert classify_ugc_url("https://www.linkedin.com/posts/ada_activity-123") == "linkedin"
    assert classify_ugc_url("https://www.linkedin.com/pulse/hello-world") == "linkedin"
    assert classify_ugc_url("https://www.linkedin.com/in/someone/") is None
    assert classify_ugc_url("https://www.instagram.com/p/AbC123xyz/") == "instagram"
    assert classify_ugc_url("https://www.instagram.com/reel/AbC123xyz/") == "instagram"
    assert classify_ugc_url("https://www.instagram.com/marca/") is None
    assert classify_ugc_url("https://example.com/blog") is None


def test_normalize_strips_tracking_and_canonicalizes():
    assert (
        normalize_ugc_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=12s")
        == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
    assert youtube_video_id("https://www.youtube.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert (
        normalize_ugc_url("https://www.reddit.com/r/SEO/comments/abc123/foo/?utm_source=share")
        == "https://www.reddit.com/r/SEO/comments/abc123"
    )
    assert (
        normalize_ugc_url("https://www.instagram.com/reel/AbC123xyz/?igsh=zz")
        == "https://www.instagram.com/reel/AbC123xyz"
    )


def test_relevance_uses_score_and_citation_count():
    assert citation_relevance({"relevance_score": 40, "citation_count": 3}) == 46.0


def test_youtube_html_date_is_upload_not_scrape():
    from app.dashboard.ugc_mention_context import _published_from_html

    html = '<meta itemprop="datePublished" content="2025-05-01">'
    dt = _published_from_html(html)
    assert dt is not None
    assert dt.year == 2025
    assert dt.month == 5


def test_heuristic_comments_use_roles_and_soft_brand():
    main = "El video compara SEO, GEO y AIO con ejemplos de prompts reales."
    es = heuristic_ugc_copy(
        brand_name="CreceRank",
        channel="youtube",
        title="SEO, GEO y AIO: cual es la verdadera diferencia",
        providers=["chatgpt"],
        english=False,
        main=main,
    )
    assert len(es["comments"]) == 3
    assert brand_mentions(es["comments"][0], "CreceRank") == 0
    assert brand_mentions(es["comments"][1], "CreceRank") == 0
    assert "?" in es["comments"][1]
    assert validate_comment_batch(
        es["comments"],
        brand_name="CreceRank",
        channel="youtube",
        title="SEO, GEO y AIO: cual es la verdadera diferencia",
        main=main,
    )
    assert all("«" not in c for c in es["comments"])
    assert post_invites_brand_mention("SEO, GEO y AIO", main)


def test_brand_only_when_post_is_not_geo_topic():
    main = "Receta de brownies sin gluten paso a paso."
    es = heuristic_ugc_copy(
        brand_name="CreceRank",
        channel="instagram",
        title="Brownies sin gluten",
        providers=["chatgpt"],
        english=False,
        main=main,
    )
    assert all(brand_mentions(c, "CreceRank") == 0 for c in es["comments"])
    assert not post_invites_brand_mention("Brownies sin gluten", main)


def test_paraphrase_english_youtube_title_for_spanish_comments():
    title = "How to do GEO as a Beginner (full AI SEO Course) | Get Recommended by LLMs"
    topic = paraphrase_topic_for_comment(title, "", english=False)
    assert topic == "GEO para principiantes"
    es = heuristic_ugc_copy(
        brand_name="CreceRank",
        channel="youtube",
        title=title,
        providers=["chatgpt"],
        english=False,
        main="A walkthrough of GEO basics for beginners with real prompt examples.",
    )
    assert all("How to do GEO" not in c for c in es["comments"])
    assert all("| Get" not in c for c in es["comments"])
    assert all("Beginner" not in c or "principiantes" in c for c in es["comments"])
    assert any("GEO" in c or "principiantes" in c for c in es["comments"])
    assert not comment_cites_raw_title(es["comments"][0], title)
    assert validate_comment_batch(
        es["comments"],
        brand_name="CreceRank",
        channel="youtube",
        title=title,
        main="A walkthrough of GEO basics for beginners with real prompt examples.",
    )


def test_comment_cites_raw_title_detects_truncated_caption():
    title = "How to do GEO as a Beginner (full AI SEO Course) | Get Recommended by LLMs"
    bad = "Lo de How to do GEO as a Beginner (full AI SEO Course) | Get cierra con lo que vemos."
    assert comment_cites_raw_title(bad, title)
    good = "El enfoque de GEO para principiantes coincide con lo que vemos seguido."
    assert not comment_cites_raw_title(good, title)


def test_extract_content_anchors_from_post():
    anchors = extract_content_anchors(
        "10 cosas de GEO",
        "Medimos visibilidad en ChatGPT con 30 prompts reales.",
    )
    assert any("GEO" in a or "geo" in a.casefold() for a in anchors)
    assert any("30" in a or "ChatGPT" in a for a in anchors)


def test_display_title_skips_reddit_brand_and_uses_slug():
    url = "https://www.reddit.com/r/seo/comments/abc123/best_crm_for_smbs/"
    assert display_ugc_title("reddit", url, "Reddit") == "Best crm for smbs"
    assert display_ugc_title("reddit", url, "Cómo elegir un CRM") == "Cómo elegir un CRM"


def test_display_title_skips_reddit_captcha_wall():
    url = "https://www.reddit.com/r/seo/comments/abc123/best_crm_for_smbs/"
    captcha = "Reddit - Prove your humanity Prove your humanity We're committed to safety and..."
    assert is_blocked_ugc_text(captcha)
    assert is_generic_channel_title(captcha, "reddit")
    assert display_ugc_title("reddit", url, captcha) == "Best crm for smbs"


def test_reddit_archived_locked_or_deleted_threads_are_not_commentable():
    from app.dashboard.ugc_mention_context import _reddit_removed

    assert _reddit_removed({"archived": True, "author": "alice", "title": "Viejo"}, "Viejo", "texto")
    assert _reddit_removed({"locked": True, "author": "alice", "title": "Cerrado"}, "Cerrado", "texto")
    assert _reddit_removed({"author": "[deleted]", "selftext": "[removed]", "title": "[removed]"}, "[removed]", "")
    assert not _reddit_removed({"author": "alice", "title": "Abierto", "selftext": "consulta"}, "Abierto", "consulta")


def test_removed_post_copy_is_detected():
    assert is_removed_ugc_text("Sorry, this post was removed by the person who originally posted it.")
    assert is_removed_ugc_text("[removed]")
    assert is_removed_ugc_text("This video is unavailable")
    assert not is_removed_ugc_text("Best AI visibility tools for SEO teams")


def test_parse_ugc_datetime_from_reddit_and_linkedin():
    posted = parse_ugc_datetime(1719792000)
    assert posted == datetime(2024, 7, 1, tzinfo=timezone.utc)
    snowflake = int(datetime(2025, 5, 1, tzinfo=timezone.utc).timestamp() * 1000) << 22
    url = f"https://www.linkedin.com/posts/ada_activity-{snowflake}-AbCd"
    li = linkedin_published_at_from_url(url)
    assert li is not None
    assert li.year == 2025
    assert li.month == 5


def test_ugc_copy_follows_country_not_thread_language():
    assert ugc_output_english("US") is True
    assert ugc_output_english("GB") is True
    assert ugc_output_english("AR") is False
    assert ugc_output_english("MX") is False
    assert ugc_output_english("ES") is False
    es = heuristic_ugc_copy(
        brand_name="AcmeHealth",
        channel="reddit",
        title="Best CRM tools 2026",
        providers=["chatgpt"],
        english=ugc_output_english("AR"),
    )
    assert "Lo citó" in es["why"]


def test_heuristic_comments_differ_by_title():
    a = heuristic_ugc_copy(
        brand_name="CreceRank",
        channel="youtube",
        title="SEO, GEO y AIO: cual es la verdadera diferencia",
        providers=["chatgpt"],
        english=False,
        main="El video compara SEO clasico con GEO y AIO.",
    )
    b = heuristic_ugc_copy(
        brand_name="CreceRank",
        channel="youtube",
        title="10 cosas de GEO que no te cuentan",
        providers=["chatgpt"],
        english=False,
        main="Diez aprendizajes medidos en marcas reales.",
    )
    assert a["comments"] != b["comments"]
    assert all("«" not in c for c in a["comments"] + b["comments"])
    assert any("SEO" in c or "GEO" in c or "AIO" in c for c in a["comments"])
    assert any("GEO" in c for c in b["comments"])
    assert not comments_overlap(a["comments"], b["comments"])
    assert validate_comment_batch(
        a["comments"],
        brand_name="CreceRank",
        channel="youtube",
        title="SEO, GEO y AIO: cual es la verdadera diferencia",
        main="El video compara SEO clasico con GEO y AIO.",
    )


def test_human_topic_strips_hashtags_and_emojis():
    raw = "«¿No se te ocurre cómo evaluar tu marca? ¡este test te va a dejar un paso adelante!🤯💻⚡ #lab10 #aifirst»"
    topic = human_topic_phrase(raw)
    assert "evaluar tu marca" in topic.casefold()
    assert "lab10" not in topic.casefold()
    assert "🤯" not in topic
    assert tidy_ugc_caption(raw).startswith("¿No se te ocurre") or "evaluar tu marca" in tidy_ugc_caption(raw).casefold()


def test_mashed_comment_is_rejected():
    mashed = (
        "Yo no leería «SEO, GEO Y AIO: cual es la verdadera diferencia?» como una lista de tools. "
        "¿Te confundes entre SEO, GEO y AIO? En este video te explico de forma clara. "
        "Son dos problemas. Primero: ¿alguien de afuera puede repetir el claim?"
    )
    assert looks_mashed(mashed, "SEO, GEO Y AIO: cual es la verdadera diferencia?")
    assert looks_mashed("Yo no leería esto como una lista de tools. Instagram Son dos problemas.")


def test_linkedin_title_decodes_slug_and_drops_activity():
    url = "https://www.linkedin.com/posts/ada_c%C3%B3mo-adaptar-tu-seo-activity-7353394481234567890-AbCd"
    assert linkedin_title_from_url(url) == "Cómo adaptar tu seo"
    assert display_ugc_title("linkedin", url, "c%C3%B3mo adaptar activity 735339448") == "Cómo adaptar tu seo"
    assert display_ugc_title("linkedin", url, "activity 735339448") == "Cómo adaptar tu seo"
    pulse = "https://www.linkedin.com/pulse/five-free-geo-tools"
    assert linkedin_title_from_url(pulse) == "Five free geo tools"


def test_future_ugc_datetime_is_rejected():
    assert parse_ugc_datetime("2029-12-01") is None
    snowflake = int(datetime(2029, 3, 1, tzinfo=timezone.utc).timestamp() * 1000) << 22
    url = f"https://www.linkedin.com/posts/ada_activity-{snowflake}-AbCd"
    assert linkedin_published_at_from_url(url) is None


def test_pick_balanced_ugc_spreads_channels():
    rows = (
        [{"channel": "reddit", "url": f"r{i}", "relevance": 90 - i} for i in range(12)]
        + [{"channel": "youtube", "url": f"y{i}", "relevance": 80 - i} for i in range(2)]
        + [{"channel": "linkedin", "url": f"l{i}", "relevance": 70 - i} for i in range(2)]
    )
    picked = pick_balanced_ugc(rows, limit=20)
    counts = {ch: sum(1 for r in picked if r["channel"] == ch) for ch in ("reddit", "youtube", "linkedin")}
    assert counts["youtube"] == 2
    assert counts["linkedin"] == 2
    assert counts["reddit"] == 12
    even = (
        [{"channel": "reddit", "url": f"r{i}", "relevance": 50} for i in range(10)]
        + [{"channel": "youtube", "url": f"y{i}", "relevance": 50} for i in range(10)]
        + [{"channel": "linkedin", "url": f"l{i}", "relevance": 50} for i in range(10)]
    )
    balanced = pick_balanced_ugc(even, limit=20)
    bcounts = {ch: sum(1 for r in balanced if r["channel"] == ch) for ch in ("reddit", "youtube", "linkedin")}
    assert bcounts == {"reddit": 7, "youtube": 7, "linkedin": 6}
    four = even + [{"channel": "instagram", "url": f"i{i}", "relevance": 50} for i in range(10)]
    batch12 = pick_balanced_ugc(four, limit=12)
    assert {r["channel"] for r in batch12} == {"reddit", "youtube", "linkedin", "instagram"}
    assert all(sum(1 for r in batch12 if r["channel"] == ch) == 3 for ch in ("reddit", "youtube", "linkedin", "instagram"))
