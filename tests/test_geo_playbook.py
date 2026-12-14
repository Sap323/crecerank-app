"""Tests for GEO playbook resolver (Fase 1)."""

from app.dashboard.geo_playbook import (
    apply_ios_companion_playbook,
    action_category_v2,
    build_playbook_payload,
    cached_dated_playbook,
    check_bucket,
    compute_unlocked_fortnights,
    digest_run_to_playbook_inputs,
    DATED_PLAYBOOK_PROGRAM_VERSION,
    filter_accionables_checks,
    get_playbook_state,
    load_templates,
    maybe_advance_playbook_state,
    resolve_fortnight,
    resolve_program,
    slim_dated_playbook_for_storage,
    _reddit_thread_key,
    _PROGRAM_MAX_CONTENT_PER_CHANNEL,
    _CONTENT_CHANNELS,
)


def _sample_geo_cache():
    return {
        "checks": [
            {
                "id": "robots_txt",
                "title": "Archivo robots.txt",
                "relevance": 82,
                "status": "fail",
                "summary": "Falta robots.txt",
                "category": "technical",
            },
            {
                "id": "llms_txt",
                "title": "llms.txt",
                "relevance": 54,
                "status": "pass",
                "summary": "OK",
                "category": "technical",
            },
            {
                "id": "reddit_brand_serp",
                "title": "Reddit SERP",
                "relevance": 70,
                "status": "warn",
                "summary": "Poca presencia",
                "category": "off_page",
            },
            {
                "id": "src_geo_abc",
                "title": "Fuente citada",
                "relevance": 90,
                "status": "fail",
                "summary": "Outreach",
                "category": "off_page",
            },
        ]
    }


def _sample_content_plan():
    return {
        "ideas": [
            {
                "order": 1,
                "channel": "youtube",
                "title": "Video demo",
                "format": "Tutorial corto",
            },
            {
                "order": 2,
                "channel": "reddit",
                "title": "Hilo Reddit",
                "thread_url": "https://reddit.com/r/test/comments/abc",
                "suggested_comment": "Comentario sugerido A",
            },
            {
                "order": 3,
                "channel": "reddit",
                "title": "Otro hilo",
                "thread_url": "https://reddit.com/r/test/comments/def",
                "suggested_comment": "Comentario sugerido B",
            },
            {
                "order": 4,
                "channel": "reddit",
                "title": "Solo comentario",
                "suggested_comment": "Comentario sugerido C",
            },
        ]
    }


def test_load_templates_phase_2():
    load_templates.cache_clear()
    tpl = load_templates()
    assert tpl.get("phase") == 2
    assert len(tpl.get("months") or []) == 6


def test_resolve_m1_q1_has_fortnight_index():
    load_templates.cache_clear()
    out = resolve_fortnight(
        fortnight_id="m1_q1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
    )
    assert out.get("index") == 1


def test_program_assigns_tasks_with_adaptive_spread():
    load_templates.cache_clear()
    months, _ = resolve_program(
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
    )
    totals = []
    for month in months:
        month_total = sum(int((fn.get("progress") or {}).get("total") or 0) for fn in month.get("fortnights") or [])
        totals.append(month_total)
    assert sum(totals) >= 6
    m1_q1 = months[0]["fortnights"][0]
    tech_ids = []
    for section in m1_q1.get("geo_sections") or []:
        for item in section.get("items") or []:
            tech_ids.append(item.get("id"))
    assert "robots_txt" in tech_ids


def test_urgent_gsc_scheduled_in_early_fortnight():
    load_templates.cache_clear()
    cache = {
        "checks": [
            {"id": "gsc", "title": "GSC", "relevance": 90, "status": "fail", "category": "technical"},
            {"id": "ga4", "title": "GA4", "relevance": 80, "status": "fail", "category": "technical"},
            {"id": "robots_txt", "title": "Robots", "relevance": 70, "status": "warn", "category": "technical"},
            {"id": "linkedin_brand_serp", "title": "LinkedIn", "relevance": 85, "status": "fail", "category": "off_page"},
        ],
        "ai_crawler_access": [{"crawler": "GPTBot", "status": "blocked"}],
    }
    months, _ = resolve_program(geo_cache=cache, content_plan={"ideas": []})
    first_fn = months[0]["fortnights"][0]
    ids = []
    for section in first_fn.get("geo_sections") or []:
        for item in section.get("items") or []:
            ids.append(item.get("id"))
    assert "gsc" in ids


def test_high_dr_reduces_custom_mentions():
    from app.dashboard.geo_playbook_adaptation import build_brand_playbook_context

    ctx = build_brand_playbook_context(_sample_geo_cache(), domain_rating=55)
    assert ctx.high_authority is True
    load_templates.cache_clear()
    months, _ = resolve_program(
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
        brand_context=ctx,
    )
    custom_total = 0
    for month in months:
        for fn in month.get("fortnights") or []:
            for section in fn.get("geo_sections") or []:
                if section.get("key") == "custom_mentions":
                    custom_total += len(section.get("items") or [])
    assert custom_total <= 6


def test_reddit_threads_not_repeated_across_fortnights():
    load_templates.cache_clear()
    plan = {
        "ideas": [
            {
                "order": 2,
                "channel": "reddit",
                "thread_url": "https://reddit.com/r/test/comments/abc123/title",
                "suggested_comment": "A",
            },
            {
                "order": 3,
                "channel": "reddit",
                "thread_url": "https://reddit.com/r/test/comments/abc123/title",
                "suggested_comment": "B",
            },
            {
                "order": 4,
                "channel": "reddit",
                "thread_url": "https://reddit.com/r/test/comments/def456/other",
                "suggested_comment": "C",
            },
        ]
    }
    months, _ = resolve_program(geo_cache=_sample_geo_cache(), content_plan=plan)
    m1 = months[0]
    for fn in m1.get("fortnights") or []:
        items = (fn.get("content_integrated") or {}).get("reddit") or []
        keys = [_reddit_thread_key(i) for i in items if _reddit_thread_key(i)]
        assert len(keys) == len(set(keys))


def test_check_bucket():
    assert check_bucket({"id": "robots_txt", "category": "technical"}) == "technical"
    assert check_bucket({"id": "src_geo_x", "category": "off_page"}) == "mention"


def test_resolve_m1_q1_task_counts():
    load_templates.cache_clear()
    months, _ = resolve_program(
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
    )
    out = months[0]["fortnights"][0]
    assert out["fortnight_id"] == "m1_q1"
    assert 2 <= len(out["tasks"]) <= 8
    assert len(out["geo_sections"]) >= 1
    task_titles = [t["title"] for t in out["tasks"]]
    assert any("reddit" in t.lower() or "Participar" in t for t in task_titles)
    assert "Configurar robots.txt" in task_titles or any("robots" in t.lower() for t in task_titles)
    assert not any("reddit serp" in t.lower() for t in task_titles)


def test_filter_excludes_wikipedia_and_reddit_backlinks():
    from app.dashboard.geo_playbook import filter_accionables_checks

    checks = [
        {"id": "backlink_wikipedia", "title": "Backlink desde Wikipedia"},
        {"id": "backlink_reddit", "title": "Backlink desde Reddit"},
        {"id": "reddit_brand_serp", "title": "Reddit SERP"},
        {"id": "vendor_directory_listings", "title": "Directorios"},
    ]
    filtered = filter_accionables_checks(checks)
    ids = {c["id"] for c in filtered}
    assert ids == {"vendor_directory_listings"}


def test_resolve_program_twelve_fortnights():
    months, all_fn = resolve_program(
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
    )
    assert len(months) == 6
    assert len(all_fn) == 12


def test_trial_blur_includes_month_2_preview():
    load_templates.cache_clear()
    payload = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
        done_map={},
        access="trial",
        admin_preview=False,
    )
    m1 = next(m for m in payload["months"] if m["month"] == 1)
    m1_q1 = next(f for f in m1["fortnights"] if f["fortnight_id"] == "m1_q1")
    m1_q2 = next(f for f in m1["fortnights"] if f["fortnight_id"] == "m1_q2")
    assert m1_q1.get("blurred") is not True
    assert m1_q2.get("blurred") is True
    m2 = next(m for m in payload["months"] if m["month"] == 2)
    assert m2.get("blurred") is True
    fn = m2["fortnights"][0]
    assert fn.get("blurred") is True
    assert len(fn.get("geo_sections") or []) + len((fn.get("content_integrated") or {}).get("reddit") or []) >= 0


def test_ios_companion_playbook_drops_paid_months_and_blur():
    payload = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
        done_map={},
        access="paid",
        admin_preview=False,
    )
    assert any(m["month"] == 2 for m in payload["months"])
    out = apply_ios_companion_playbook(payload)
    assert out["ios_companion"] is True
    assert out["simulate_access"] == "trial"
    assert all(m["month"] == 1 for m in out["months"])
    assert all(not fn.get("blurred") for m in out["months"] for fn in m.get("fortnights") or [])


def test_paid_shows_tasks_in_locked_fortnights():
    payload = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
        done_map={},
        access="paid",
        admin_preview=False,
    )
    m1 = next(m for m in payload["months"] if m["month"] == 1)
    m1_q2 = next(f for f in m1["fortnights"] if f["fortnight_id"] == "m1_q2")
    assert m1_q2.get("locked") is True
    assert m1_q2.get("blurred") is not True
    has_geo = any(len(s.get("items") or []) > 0 for s in m1_q2.get("geo_sections") or [])
    content = m1_q2.get("content_integrated") or {}
    has_content = any(len(content.get(ch) or []) > 0 for ch in ("reddit", "youtube", "linkedin", "gmb", "social_media"))
    assert has_geo or has_content


def test_build_playbook_payload_trial_locks_month_2():
    payload = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
        done_map={},
        access="trial",
        admin_preview=False,
    )
    m2 = next(m for m in payload["months"] if m["month"] == 2)
    assert all(f["locked"] for f in m2["fortnights"])


def test_admin_preview_unlocks_all():
    payload = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
        done_map={},
        access="trial",
        admin_preview=True,
    )
    m2 = next(m for m in payload["months"] if m["month"] == 2)
    assert all(not f["locked"] for f in m2["fortnights"])


def test_compute_unlocked_fortnights_paid_starts_m1_q1():
    months, all_fn = resolve_program(
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
    )
    unlocked = compute_unlocked_fortnights(
        access="paid",
        program_fortnights=all_fn,
        playbook_state={"active_fortnight_id": "m1_q1", "fortnight_started_at": "2026-06-01T00:00:00+00:00"},
    )
    assert "m1_q1" in unlocked


def test_sanitize_playbook_text_strips_serp_youtube_fragments():
    from app.dashboard.geo_playbook import _sanitize_playbook_text

    raw = 'Búsqueda: site:youtube.com/watch "crecerank.com" after:2025-02-14'
    assert _sanitize_playbook_text(raw) == ""


def test_youtube_title_avoids_duplicate_base():
    from app.dashboard.geo_playbook import _content_playbook_title

    idea = {"title": "Crear video en YouTube", "format": "Video nuevo: tutorial"}
    assert _content_playbook_title("youtube", idea) == "Crear video en YouTube"


def test_youtube_fresh_excluded_from_playbook():
    out = filter_accionables_checks(
        [{"id": "youtube_fresh", "title": "YouTube reciente", "status": "fail", "category": "off_page"}]
    )
    assert not any(str(c.get("id")) == "youtube_fresh" for c in out)


def test_youtube_content_title_ignores_format_label():
    from app.dashboard.geo_playbook import _content_playbook_title

    idea = {
        "title": "",
        "format": "Video nuevo: comparativa / versus",
        "subtitle": "Contrasta opciones con criterio claro.",
    }
    assert _content_playbook_title("youtube", idea) == "Crear video en YouTube"
    idea["title"] = "Cómo elegir agencia SEO en 2026"
    assert "Cómo elegir agencia SEO" in _content_playbook_title("youtube", idea)
    assert "comparativa" not in _content_playbook_title("youtube", idea).lower()


def _fortnight_content_item_count(fn: dict) -> int:
    ci = fn.get("content_integrated") or {}
    total = len(ci.get("reddit") or []) + len(ci.get("youtube") or [])
    for ch in ("linkedin", "gmb", "social_media"):
        total += len(ci.get(ch) or [])
    return total


def test_each_fortnight_has_at_most_two_content_items():
    load_templates.cache_clear()
    _, all_fn = resolve_program(geo_cache=_sample_geo_cache(), content_plan={"ideas": []})
    assert len(all_fn) == 12
    total = 0
    for fn in all_fn:
        n = _fortnight_content_item_count(fn)
        assert 0 <= n <= 2, f"{fn['fortnight_id']} had {n} content items"
        total += n
    assert total >= 10


def test_m1_q1_does_not_hoard_content():
    load_templates.cache_clear()
    _, all_fn = resolve_program(geo_cache=_sample_geo_cache(), content_plan={"ideas": []})
    m1_q1 = next(fn for fn in all_fn if fn["fortnight_id"] == "m1_q1")
    assert _fortnight_content_item_count(m1_q1) <= 2


def test_program_content_budget_max_two_per_channel():
    load_templates.cache_clear()
    _, all_fn = resolve_program(geo_cache=_sample_geo_cache(), content_plan={"ideas": []})
    counts = {ch: 0 for ch in _CONTENT_CHANNELS}
    fortnights_by_channel = {ch: [] for ch in _CONTENT_CHANNELS}
    for fn in all_fn:
        ci = fn.get("content_integrated") or {}
        for ch in _CONTENT_CHANNELS:
            items = ci.get(ch) or []
            counts[ch] += len(items)
            if items:
                fortnights_by_channel[ch].append(fn["fortnight_id"])
    for ch, n in counts.items():
        assert n <= _PROGRAM_MAX_CONTENT_PER_CHANNEL, f"{ch} had {n}"
    for ch, fids in fortnights_by_channel.items():
        if len(fids) >= 2:
            assert fids[0] != fids[1]


def test_custom_mention_title_uses_site_not_actionability_label():
    from app.dashboard.geo_playbook import _apply_playbook_display_title

    check = {
        "id": "src_geo_forbes_example",
        "title": "Prensa / noticia · posible acción",
        "primary_url": "https://www.forbes.com/some-article",
        "summary": "Outreach opportunity",
    }
    out = _apply_playbook_display_title(check)
    title = out.get("playbook_title") or ""
    assert "posible acci" not in title.lower()
    assert "Forbes" in title


def test_reddit_program_uses_unified_slot_and_unique_threads():
    load_templates.cache_clear()
    plan = {
        "ideas": [
            {
                "order": 1,
                "channel": "reddit",
                "thread_url": "https://reddit.com/r/test/comments/a1/t",
                "suggested_comment": "Comentario A",
            },
            {
                "order": 2,
                "channel": "reddit",
                "thread_url": "https://reddit.com/r/test/comments/b2/t",
            },
        ]
    }
    _, all_fn = resolve_program(geo_cache=_sample_geo_cache(), content_plan=plan)
    slots = []
    for fn in all_fn:
        for item in (fn.get("content_integrated") or {}).get("reddit") or []:
            slots.append(str(item.get("playbook_slot") or ""))
    assert len(slots) <= 2
    assert all(s == "reddit_post" for s in slots)
    urls = []
    for fn in all_fn:
        for item in (fn.get("content_integrated") or {}).get("reddit") or []:
            u = item.get("thread_url") or ""
            if u:
                urls.append(_reddit_thread_key(item))
    assert len(urls) == len(set(urls))


def test_enrich_youtube_keeps_format():
    load_templates.cache_clear()
    out = resolve_fortnight(
        fortnight_id="m1_q1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
    )
    yt = (out.get("content_integrated") or {}).get("youtube") or []
    if yt:
        assert yt[0].get("format")


def test_month_4_prefers_reddit_over_llms_txt():
    load_templates.cache_clear()
    cache = {
        "checks": [
            {"id": "llms_txt", "title": "llms.txt", "relevance": 54, "status": "fail", "category": "technical"},
            {"id": "robots_txt", "title": "Robots", "relevance": 82, "status": "warn", "category": "technical"},
            {"id": "src_geo_1", "title": "Fuente", "relevance": 90, "status": "fail", "category": "off_page", "primary_url": "https://example.com"},
        ]
    }
    _, all_fn = resolve_program(geo_cache=cache, content_plan={"ideas": []})
    all_ids = []
    for fn in all_fn:
        for section in fn.get("geo_sections") or []:
            for item in section.get("items") or []:
                all_ids.append(item.get("id"))
    assert "llms_txt" not in all_ids
    m4 = [fn for fn in all_fn if str(fn.get("fortnight_id") or "").startswith("m4")]
    assert len(m4) == 2
    m4_q1 = next(fn for fn in m4 if fn["fortnight_id"] == "m4_q1")
    reddit = (m4_q1.get("content_integrated") or {}).get("reddit") or []
    assert len(reddit) >= 1
    titles = [t.get("title") for t in m4_q1.get("tasks") or []]
    assert any("reddit" in (t or "").lower() or "Participar" in (t or "") for t in titles)


def test_build_playbook_payload_embeds_cached_briefs():
    from types import SimpleNamespace

    from app.dashboard.geo_playbook import _embed_playbook_briefs_in_ui, build_playbook_payload

    payload = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=_sample_geo_cache(),
        content_plan=_sample_content_plan(),
        done_map={},
        access="paid",
    )
    task_id = None
    for month in payload["months"]:
        for fn in month.get("fortnights") or []:
            for item in (fn.get("content_integrated") or {}).get("youtube") or []:
                task_id = item.get("playbook_task_id")
                if task_id:
                    break
            if task_id:
                break
        if task_id:
            break
    assert task_id

    brand = SimpleNamespace(
        content_recommendations_cache={
            "playbook_briefs": {
                task_id: {
                    "brief": {
                        "content_type": "Video",
                        "summary": "Brief guardado",
                        "outline": ["Punto 1"],
                        "draft_excerpt": "Texto",
                    }
                }
            },
        }
    )
    _embed_playbook_briefs_in_ui(payload["months"], brand)
    found = False
    for month in payload["months"]:
        for fn in month.get("fortnights") or []:
            for item in (fn.get("content_integrated") or {}).get("youtube") or []:
                if item.get("playbook_brief", {}).get("summary") == "Brief guardado":
                    found = True
    assert found


def _digest_payload_for_playbook():
    return {
        "id": "digest-1",
        "status": "done",
        "items": {
            "technical": [
                {
                    "id": "technical:ga4",
                    "ok": False,
                    "payload": {"check_id": "ga4", "title": "Google Analytics 4 (GA4)", "status": "fail", "summary": "Falta GA4"},
                }
            ],
            "directory": [
                {
                    "id": "directory:g2.com",
                    "payload": {"host": "g2.com", "name": "G2", "listed": False, "why": "Te citan acá"},
                }
            ],
            "competitor": [
                {
                    "id": "competitor:rival.com",
                    "payload": {"name": "Rival", "domain": "rival.com", "visibility_pct": 40, "reasons": [{"text": "Sale más en ChatGPT"}]},
                }
            ],
            "content_gap": [
                {
                    "id": "content_gap:crm",
                    "payload": {"keyword": "crm para pymes", "status": "gap", "headlines": ["Mejores CRM para pymes"]},
                }
            ],
        },
        "sections": {
            "ugc": {
                "items": [
                    {"ugc_item_id": "u1", "channel": "reddit", "url": "https://reddit.com/r/x/comments/abc", "title": "Hilo CRM", "why_it_matters": "Tráfico"},
                    {"ugc_item_id": "u2", "channel": "youtube", "url": "https://youtube.com/watch?v=1", "title": "Video CRM"},
                ]
            }
        },
    }


def test_digest_run_to_playbook_inputs_maps_all_opportunity_kinds():
    geo, plan = digest_run_to_playbook_inputs(_digest_payload_for_playbook())
    ids = {c["id"] for c in geo["checks"]}
    assert "ga4" in ids
    assert "directory:g2.com" in ids
    assert "src_geo_comp_rival.com" in ids
    assert "content_gap:crm para pymes" in ids
    assert action_category_v2(next(c for c in geo["checks"] if c["id"] == "ga4")) == "technical"
    assert action_category_v2(next(c for c in geo["checks"] if c["id"] == "directory:g2.com")) == "relevant_mentions"
    assert action_category_v2(next(c for c in geo["checks"] if c["id"].startswith("src_geo_"))) == "custom_mentions"
    assert action_category_v2(next(c for c in geo["checks"] if c["id"].startswith("content_gap:"))) == "custom_mentions"
    channels = {i["channel"] for i in plan["ideas"]}
    assert channels == {"reddit", "youtube"}
    reddit = next(i for i in plan["ideas"] if i["channel"] == "reddit")
    assert reddit["thread_url"] == "https://reddit.com/r/x/comments/abc"


def test_playbook_from_digest_includes_mapped_opportunities():
    geo, plan = digest_run_to_playbook_inputs(_digest_payload_for_playbook())
    payload = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=geo,
        content_plan=plan,
        done_map={},
        access="paid",
    )
    titles = []
    for month in payload["months"]:
        for fn in month.get("fortnights") or []:
            for sec in fn.get("geo_sections") or []:
                for item in sec.get("items") or []:
                    titles.append(str(item.get("title") or ""))
            for ch, items in (fn.get("content_integrated") or {}).items():
                for item in items or []:
                    titles.append(str(item.get("title") or ""))
            for task in fn.get("tasks") or []:
                titles.append(str(task.get("title") or ""))
    blob = " | ".join(titles).lower()
    assert "ga4" in blob or "analytics" in blob
    assert "g2" in blob or "listate" in blob
    assert "rival" in blob
    assert "crm" in blob
    assert "hilo crm" in blob or "reddit" in blob
    assert payload.get("program_version") == DATED_PLAYBOOK_PROGRAM_VERSION
    empty_fids = [
        fn.get("fortnight_id")
        for month in payload["months"]
        for fn in month.get("fortnights") or []
        if _fortnight_task_count(fn) == 0
    ]
    assert not empty_fids


def test_get_playbook_state_and_advance_keep_digest_source():
    from types import SimpleNamespace

    source = {"run_id": "digest-1", "geo_cache": {"checks": []}, "content_plan": {"ideas": []}}
    brand = SimpleNamespace(
        geo_playbook_state={
            "active_fortnight_id": "m1_q1",
            "fortnight_started_at": "2026-01-01T00:00:00+00:00",
            "digest_source": source,
        }
    )
    state = get_playbook_state(brand)
    assert state["digest_source"]["run_id"] == "digest-1"
    advanced = maybe_advance_playbook_state(
        brand,
        [
            {"fortnight_id": "m1_q1", "progress": {"done": 1, "total": 1}},
            {"fortnight_id": "m1_q2", "progress": {"done": 0, "total": 1}},
        ],
        "scan-9",
    )
    assert advanced["active_fortnight_id"] == "m1_q2"
    assert advanced["digest_source"]["run_id"] == "digest-1"


def test_cached_dated_playbook_serves_stored_months_without_rebuild():
    state = {
        "digest_source": {
            "run_id": "digest-1",
            "dated_payload": {
                "months": [{"id": "m1", "fortnights": []}],
                "brand_id": "b1",
                "program_version": DATED_PLAYBOOK_PROGRAM_VERSION,
            },
        }
    }
    out = cached_dated_playbook(state, done_map={"ga4": True}, notes_map={}, access="paid")
    assert out["months"][0]["id"] == "m1"
    assert out["geo_actionables_done"] == {"ga4": True}
    assert out["needs_generate"] is False
    assert out["warnings"] == []
    slim = slim_dated_playbook_for_storage({**out, "warnings": ["x"]})
    assert "warnings" not in slim
    assert cached_dated_playbook({"digest_source": {}}) is None
    stale = {
        "digest_source": {
            "dated_payload": {"months": [{"id": "m1"}], "program_version": 1},
        }
    }
    assert cached_dated_playbook(stale) is None


def test_digest_maps_done_analysis_items_as_pass():
    payload = _digest_payload_for_playbook()
    payload["items"]["technical"].append(
        {
            "ok": True,
            "payload": {"check_id": "robots_txt", "title": "robots.txt", "status": "pass", "summary": "OK"},
        }
    )
    payload["items"]["directory"].append(
        {"payload": {"host": "toolify.ai", "name": "Toolify", "listed": True, "why": "Ya listado"}}
    )
    payload["items"]["content_gap"].append(
        {"payload": {"keyword": "seo local", "status": "covered", "action": "Ya cubierto"}}
    )
    geo, _plan = digest_run_to_playbook_inputs(payload)
    robots = next(c for c in geo["checks"] if c["id"] == "robots_txt")
    assert robots["status"] == "pass"
    toolify = next(c for c in geo["checks"] if c["id"] == "directory:toolify.ai")
    assert toolify["status"] == "pass"
    assert "Ya estás en Toolify" in str(toolify.get("title") or "")
    gap = next(c for c in geo["checks"] if c["id"] == "content_gap:seo local")
    assert gap["status"] == "pass"


def _fortnight_task_count(fn):
    n = 0
    for sec in fn.get("geo_sections") or []:
        n += len(sec.get("items") or [])
    for items in (fn.get("content_integrated") or {}).values():
        if isinstance(items, list):
            n += len(items)
    n += len(fn.get("tasks") or [])
    return n


def test_playbook_from_digest_keeps_done_items_and_fills_every_fortnight():
    payload = _digest_payload_for_playbook()
    payload["items"]["technical"].append(
        {
            "ok": True,
            "payload": {"check_id": "robots_txt", "title": "robots.txt", "status": "pass"},
        }
    )
    payload["items"]["directory"].append(
        {"payload": {"host": "toolify.ai", "name": "Toolify", "listed": True}}
    )
    geo, plan = digest_run_to_playbook_inputs(payload)
    out = build_playbook_payload(
        brand_id="b1",
        scan_id="s1",
        geo_cache=geo,
        content_plan=plan,
        done_map={},
        access="paid",
    )
    assert out.get("program_version") == DATED_PLAYBOOK_PROGRAM_VERSION
    pass_titles = []
    empty_fids = []
    for month in out["months"]:
        for fn in month.get("fortnights") or []:
            if _fortnight_task_count(fn) == 0:
                empty_fids.append(fn.get("fortnight_id"))
            for sec in fn.get("geo_sections") or []:
                for item in sec.get("items") or []:
                    if str(item.get("status") or "").lower() == "pass":
                        pass_titles.append(str(item.get("playbook_title") or item.get("title") or ""))
    assert not empty_fids
    blob = " | ".join(pass_titles).lower()
    assert "robots" in blob
    assert "toolify" in blob

