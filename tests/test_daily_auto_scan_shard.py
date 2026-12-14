from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.auth.email_resend import build_scan_ready_email, scan_ready_email_subject
from app.dashboard.daily_auto_scan import (
    balanced_weekly_cron_shard_map,
    next_auto_scan_after_last_cron,
    next_auto_scan_utc,
    shard_for_weekly_weekday,
    weekday_for_weekly_shard,
)

UY = ZoneInfo("America/Montevideo")


def test_balanced_shard_partition_covers_all_brands():
    brands = [f"brand-{i:02d}" for i in range(40)]
    for shards in (1, 2, 4):
        shard_map = balanced_weekly_cron_shard_map(brands, shards)
        assert set(shard_map.keys()) == set(brands)
        assert all(0 <= s < shards for s in shard_map.values())


def test_balanced_shard_split_is_even():
    brands = [f"brand-{i:03d}" for i in range(50)]
    shard_map = balanced_weekly_cron_shard_map(brands, 2)
    counts = [sum(1 for s in shard_map.values() if s == shard) for shard in (0, 1)]
    assert counts == [25, 25]


def test_balanced_shard_split_odd_count_diff_at_most_one():
    brands = [f"brand-{i:03d}" for i in range(51)]
    shard_map = balanced_weekly_cron_shard_map(brands, 2)
    counts = [sum(1 for s in shard_map.values() if s == shard) for shard in (0, 1)]
    assert sorted(counts) == [25, 26]


def test_balanced_shard_assignment_is_stable():
    brands = ["z-brand", "a-brand", "m-brand"]
    first = balanced_weekly_cron_shard_map(brands, 2)
    second = balanced_weekly_cron_shard_map(list(reversed(brands)), 2)
    assert first == second


def test_scan_ready_email_subject_includes_brand():
    assert scan_ready_email_subject(success=True, brand_name="Acme") == (
        "Análisis de Acme en Crecerank terminado"
    )


def test_scan_ready_email_names_secondary_prompts():
    subject, html, text = build_scan_ready_email(
        success=True,
        visibility_pct=40,
        dashboard_url="https://app.crecerank.com/dashboard?prompt_set=secondary",
        brand_name="Acme",
        prompt_set="secondary",
    )
    assert subject == "Análisis de prompts secundarios de Acme en Crecerank terminado"
    assert "Tu análisis de prompts secundarios terminó" in html
    assert "prompts secundarios" in text
    fail_subject, fail_html, fail_text = build_scan_ready_email(
        success=False,
        error_message="timeout",
        dashboard_url="https://app.crecerank.com/dashboard?prompt_set=secondary",
        brand_name="Acme",
        prompt_set="secondary",
    )
    assert "prompts secundarios" in fail_subject
    assert "prompts secundarios" in fail_html
    assert "prompts secundarios" in fail_text


def test_shard_weekdays_are_friday_saturday_and_sunday_nights(monkeypatch):
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAYS", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAY", raising=False)
    assert weekday_for_weekly_shard(0) == 5  # sábado 01:00, viernes de noche
    assert weekday_for_weekly_shard(1) == 6  # domingo 01:00, sábado de noche
    assert weekday_for_weekly_shard(2) == 0  # lunes 01:00, domingo de noche
    assert shard_for_weekly_weekday(5) == 0
    assert shard_for_weekly_weekday(6) == 1
    assert shard_for_weekly_weekday(0) == 2
    assert shard_for_weekly_weekday(4) is None


def test_next_auto_scan_uses_three_night_windows(monkeypatch):
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAYS", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAY", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_HOUR_UY", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_MINUTE_UY", raising=False)

    friday = datetime(2026, 10, 16, 15, 0, tzinfo=UY)
    nxt = next_auto_scan_utc(friday)
    assert nxt == datetime(2026, 10, 17, 1, 0, tzinfo=UY).astimezone(timezone.utc)

    saturday_after = datetime(2026, 10, 17, 23, 30, tzinfo=UY)
    nxt_sun = next_auto_scan_utc(saturday_after)
    assert nxt_sun == datetime(2026, 10, 18, 1, 0, tzinfo=UY).astimezone(timezone.utc)

    sunday_after = datetime(2026, 10, 18, 2, 0, tzinfo=UY)
    nxt_mon = next_auto_scan_utc(sunday_after)
    assert nxt_mon == datetime(2026, 10, 19, 1, 0, tzinfo=UY).astimezone(timezone.utc)


def test_next_auto_scan_keeps_monday_and_maps_old_tuesday(monkeypatch):
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAYS", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAY", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_HOUR_UY", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_MINUTE_UY", raising=False)
    now = datetime(2026, 10, 14, 12, 0, tzinfo=UY)
    from_monday = next_auto_scan_after_last_cron(datetime(2026, 10, 12, 2, 10, tzinfo=UY), now)
    from_tuesday = next_auto_scan_after_last_cron(datetime(2026, 10, 13, 2, 10, tzinfo=UY), now)
    assert from_monday == datetime(2026, 10, 19, 1, 0, tzinfo=UY).astimezone(timezone.utc)
    assert from_tuesday == datetime(2026, 10, 18, 1, 0, tzinfo=UY).astimezone(timezone.utc)


def test_next_auto_scan_after_last_cron_keeps_same_weekday(monkeypatch):
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAYS", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_WEEKDAY", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_HOUR_UY", raising=False)
    monkeypatch.delenv("WEEKLY_AUTO_SCAN_MINUTE_UY", raising=False)
    last_saturday = datetime(2026, 10, 17, 1, 10, tzinfo=UY)
    now = datetime(2026, 10, 21, 12, 0, tzinfo=UY)
    nxt = next_auto_scan_after_last_cron(last_saturday, now)
    assert nxt == datetime(2026, 10, 24, 1, 0, tzinfo=UY).astimezone(timezone.utc)
