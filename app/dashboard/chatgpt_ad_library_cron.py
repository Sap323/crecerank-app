"""Selección diaria, rotación y guardarraíl de presupuesto para capturas de ads."""
from __future__ import annotations

import hashlib
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from app.dashboard.admin_chatgpt_ad_library import (
    CAPTURE_CREDITS_PER_RUN,
    start_capture_job,
)
from app.dashboard.models import ChatgptAdLibraryRun, ChatgptAdSeedPrompt

logger = logging.getLogger(__name__)
_cron_lock = threading.Lock()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        parsed = value
    elif value:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    else:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _month_start(now: datetime) -> datetime:
    return now.astimezone(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def prompt_rotation_shard(pair_id: str, shards: int) -> int:
    count = max(1, int(shards))
    digest = hashlib.sha256(str(pair_id or "").strip().encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % count


def _monthly_reserved_credits(db: Session, now: datetime) -> int:
    rows = (
        db.query(ChatgptAdLibraryRun)
        .filter(ChatgptAdLibraryRun.created_at >= _month_start(now))
        .all()
    )
    total = 0
    for row in rows:
        if row.actual_credits is not None:
            total += int(row.actual_credits)
        elif row.status in ("queued", "running"):
            total += int(row.estimated_credits or 0)
    return total


def _last_prompt_attempts(rows: Iterable[ChatgptAdLibraryRun]) -> Dict[str, datetime]:
    latest: Dict[str, datetime] = {}
    for row in rows:
        data = row.data if isinstance(row.data, dict) else {}
        summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
        for run in summary.get("runs") or []:
            if not isinstance(run, dict):
                continue
            prompt_id = str(run.get("prompt_id") or "").strip()
            captured_at = _parse_datetime(run.get("captured_at"))
            if prompt_id and captured_at and (prompt_id not in latest or captured_at > latest[prompt_id]):
                latest[prompt_id] = captured_at
    return latest


def _parse_country_codes(raw: str) -> List[str]:
    return sorted(
        {
            str(country or "").strip().upper()
            for country in (raw or "").split(",")
            if str(country or "").strip()
        }
    )


def _cron_paused_countries() -> frozenset[str]:
    """
    País(es) excluidos del cron automático (captura manual admin sigue igual).
    Default MX mientras la captura automática devuelve fill 0%.
    Vacío explícito: CHATGPT_AD_CRON_PAUSED_COUNTRIES=none
    """
    raw = (os.getenv("CHATGPT_AD_CRON_PAUSED_COUNTRIES") or "MX").strip()
    if raw.lower() in ("none", "0", "off", "false"):
        return frozenset()
    codes = _parse_country_codes(raw)
    if any(len(country) != 2 or not country.isalpha() for country in codes):
        raise ValueError("CHATGPT_AD_CRON_PAUSED_COUNTRIES debe contener códigos ISO-2")
    return frozenset(codes)


def _monthly_budget() -> int:
    raw = (os.getenv("CHATGPT_AD_MONTHLY_CREDIT_BUDGET") or "20000").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError("CHATGPT_AD_MONTHLY_CREDIT_BUDGET debe ser entero") from exc
    if value < CAPTURE_CREDITS_PER_RUN:
        raise ValueError("CHATGPT_AD_MONTHLY_CREDIT_BUDGET es demasiado bajo")
    return value


def run_due_ad_captures(
    db: Session,
    *,
    repetitions: int = 2,
    shards: int = 1,
    shard: Optional[int] = None,
    countries: Optional[Iterable[str]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    current = now or _utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    repeat_count = int(repetitions)
    shard_count = max(1, min(32, int(shards)))
    current_shard = current.date().toordinal() % shard_count if shard is None else int(shard)
    if current_shard < 0 or current_shard >= shard_count:
        raise ValueError("shard debe estar entre 0 y shards-1")
    if repeat_count < 1 or repeat_count > 10:
        raise ValueError("repetitions debe estar entre 1 y 10")
    selected_countries = _parse_country_codes(",".join(countries or []))
    if any(len(country) != 2 or not country.isalpha() for country in selected_countries):
        raise ValueError("countries debe contener códigos ISO-2")
    paused = _cron_paused_countries()
    if paused:
        selected_countries = [code for code in selected_countries if code not in paused]
    if countries and not selected_countries:
        return {
            "ok": True,
            "skipped": True,
            "reason": "countries_paused_for_cron",
            "paused_countries": sorted(paused),
            "countries": [],
            "jobs": [],
        }

    country_key = ",".join(selected_countries) if selected_countries else "all"
    source_key = (
        f"ad-library:{current.date().isoformat()}:"
        f"c{country_key}:s{current_shard}-of-{shard_count}:r{repeat_count}"
    )
    with _cron_lock:
        existing = db.query(ChatgptAdLibraryRun).order_by(ChatgptAdLibraryRun.created_at.desc()).all()
        for row in existing:
            data = row.data if isinstance(row.data, dict) else {}
            if data.get("source_key") == source_key:
                return {
                    "ok": True,
                    "skipped": True,
                    "reason": "already_scheduled",
                    "source_key": source_key,
                    "jobs": [{"job_id": row.job_id, "status": row.status}],
                }

        prompts = (
            db.query(ChatgptAdSeedPrompt)
            .filter(ChatgptAdSeedPrompt.activo.is_(True))
            .order_by(ChatgptAdSeedPrompt.country, ChatgptAdSeedPrompt.prompt_id)
            .all()
        )
        latest = _last_prompt_attempts(existing)
        eligible = []
        for prompt in prompts:
            if prompt.country in paused:
                continue
            if selected_countries and prompt.country not in selected_countries:
                continue
            if prompt_rotation_shard(prompt.pair_id, shard_count) != current_shard:
                continue
            last = latest.get(prompt.prompt_id)
            if last and last + timedelta(days=max(1, int(prompt.cadencia_dias))) > current:
                continue
            eligible.append(prompt)

        budget = _monthly_budget()
        reserved = _monthly_reserved_credits(db, current)
        projected = len(eligible) * repeat_count * CAPTURE_CREDITS_PER_RUN
        if reserved + projected > budget:
            logger.warning(
                "Ad-library cron cancelado por presupuesto: reservado=%s proyectado=%s presupuesto=%s",
                reserved,
                projected,
                budget,
            )
            return {
                "ok": True,
                "skipped": True,
                "reason": "monthly_budget_would_be_exceeded",
                "alert": "La captura no se lanzó para no superar el presupuesto mensual.",
                "monthly_budget": budget,
                "credits_reserved_or_spent": reserved,
                "credits_projected": projected,
                "credits_remaining": max(0, budget - reserved),
                "eligible_prompts": len(eligible),
                "source_key": source_key,
                "shard": current_shard,
                "shards": shard_count,
                "countries": selected_countries,
            }
        if not eligible:
            return {
                "ok": True,
                "skipped": True,
                "reason": "no_prompts_due",
                "monthly_budget": budget,
                "credits_reserved_or_spent": reserved,
                "source_key": source_key,
                "shard": current_shard,
                "shards": shard_count,
                "countries": selected_countries,
                "jobs": [],
            }

        by_country: Dict[str, List[str]] = {}
        for prompt in eligible:
            by_country.setdefault(prompt.country, []).append(prompt.prompt_id)
        jobs = []
        for country, prompt_ids in sorted(by_country.items()):
            jobs.append(
                start_capture_job(
                    country_iso=country,
                    repetitions=repeat_count,
                    set_mode="manual",
                    prompt_ids=prompt_ids,
                    source="cron",
                    source_key=source_key,
                )
            )
        return {
            "ok": True,
            "skipped": False,
            "source_key": source_key,
            "shard": current_shard,
            "shards": shard_count,
            "countries": selected_countries,
            "eligible_prompts": len(eligible),
            "task_count": len(eligible) * repeat_count,
            "estimated_credits": projected,
            "monthly_budget": budget,
            "credits_reserved_or_spent_before": reserved,
            "jobs": [
                {
                    "job_id": job["job_id"],
                    "country_iso": job["country_iso"],
                    "prompt_count": job["prompt_count"],
                    "task_count": job["task_count"],
                    "estimated_credits": job["estimated_credits"],
                }
                for job in jobs
            ],
        }
