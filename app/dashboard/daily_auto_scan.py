"""
Análisis automático semanal (misma lógica que POST /dashboard/run): una corrida por marca.

Quién entra:
  - Usuarios con **acceso activo**: Inicial, Profesional, Admin, Prueba con trial vigente.
  - **No** entra plan Equipo interno ni Prueba con trial vencido.

Orden de cola: primero trials activos, luego planes de pago, luego admins (más marcas).

Ventana nominal: **una vez por semana** a la hora configurada en America/Montevideo.
Por defecto el countdown usa **viernes, sábado y domingo de noche, a la 01:00 UY**
(sábado, domingo y lunes 01:00; shards 0, 1 y 2 en ese orden).
Ajustá con WEEKLY_AUTO_SCAN_WEEKDAYS en orden de shard (ej. 5,6,0),
o WEEKLY_AUTO_SCAN_WEEKDAY (un solo día), WEEKLY_AUTO_SCAN_HOUR_UY y WEEKLY_AUTO_SCAN_MINUTE_UY.

Una corrida por cada marca del usuario (no solo la activa). Varios scans en la misma corrida del cron
comparten source == 'daily_cron' (histórico). Al terminar, el mismo correo post-análisis que un run manual
(vía run_scan_background_task → send_scan_ready_email al email del dueño de la marca). Hueco entre salidas de cola vía queue_ready_at según
cantidad de prompts (DAILY_CRON_SECONDS_PER_PROMPT, tope DAILY_CRON_MAX_GAP_SECONDS,
suelo DAILY_CRON_STAGGER_SECONDS). Un solo análisis ejecuta Cloro a la vez (cola global).

Requiere en el servidor: DAILY_AUTO_SCAN_ENABLED=1, CRON_SECRET, y uno o más jobs **semanales** que llamen
POST /internal/cron/daily-analyses con header X-Cron-Secret (ver render.yaml / DEPLOY_RENDER.md).

Para repartir la cola: tres crons con `?shard=0&shards=3`, `?shard=1&shards=3` y `?shard=2&shards=3`
(o WEEKLY_CRON_SHARD / WEEKLY_CRON_SHARDS en cada job de Render). Las marcas encolables
(prompts + variaciones) se reparten en tercios iguales (orden por brand_id; diferencia máxima 1 entre shards).
"""
from __future__ import annotations

import logging
import os
import time
from collections import Counter
from datetime import datetime, timedelta, time as dt_time, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.auth.models import User
from app.plans import (
    PLAN_ADMIN,
    effective_plan,
    is_trial_plan_user,
    trial_end_utc,
    user_eligible_for_weekly_auto_scan,
)
from app.setup.context import list_user_brands, list_variation_strings_for_brand_id
from app.dashboard.models import Scan
from app.dashboard.run_scan import (
    analysis_prompt_snapshot_from_brand,
    prompts_for_scan_execution,
)
from app.dashboard.scan_queue import try_start_next_queued_scan
from app.audit.service import record_audit_event

logger = logging.getLogger(__name__)

UY_TZ = ZoneInfo("America/Montevideo")
DAILY_CRON_SOURCE = "daily_cron"


def _weekly_auto_scan_target_hm() -> tuple[int, int]:
    try:
        h = int((os.getenv("WEEKLY_AUTO_SCAN_HOUR_UY") or "1").strip())
    except ValueError:
        h = 1
    try:
        m = int((os.getenv("WEEKLY_AUTO_SCAN_MINUTE_UY") or "0").strip())
    except ValueError:
        m = 0
    h = max(0, min(23, h))
    m = max(0, min(59, m))
    return h, m


def _weekly_auto_scan_weekday() -> int:
    """0 = lunes … 6 = domingo (datetime.weekday)."""
    try:
        wd = int((os.getenv("WEEKLY_AUTO_SCAN_WEEKDAY") or "0").strip())
    except ValueError:
        wd = 0
    return max(0, min(6, wd))


def _parse_weekday_list(raw: str) -> list[int]:
    days: list[int] = []
    seen: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            d = int(part)
        except ValueError:
            continue
        if 0 <= d <= 6 and d not in seen:
            seen.add(d)
            days.append(d)
    return days


def _weekly_auto_scan_shard_weekdays() -> list[int]:
    """
    Días UY en orden de shard (0=lunes … 6=domingo).
    Default: sábado, domingo y lunes a la 01:00 (viernes, sábado y domingo de noche).
    WEEKLY_AUTO_SCAN_WEEKDAYS respeta ese orden; no se reordena.
    """
    raw_multi = (os.getenv("WEEKLY_AUTO_SCAN_WEEKDAYS") or "").strip()
    if raw_multi:
        days = _parse_weekday_list(raw_multi)
        if days:
            return days
    raw_single = os.getenv("WEEKLY_AUTO_SCAN_WEEKDAY")
    if raw_single is not None and str(raw_single).strip() != "":
        return [_weekly_auto_scan_weekday()]
    return [5, 6, 0]


def _weekly_auto_scan_weekdays() -> list[int]:
    return _weekly_auto_scan_shard_weekdays()


def weekday_for_weekly_shard(shard: int) -> int | None:
    """Día UY del cron que corresponde a este shard."""
    days = _weekly_auto_scan_shard_weekdays()
    if 0 <= shard < len(days):
        return days[shard]
    return None


def shard_for_weekly_weekday(weekday: int, shards: int = 3) -> int | None:
    """Shard de esta noche (weekday UY). None si ese día no corre el cron."""
    days = _weekly_auto_scan_shard_weekdays()
    if weekday not in days:
        return None
    shard = days.index(weekday)
    if shards < 1 or shard >= shards:
        return None
    return shard


def _aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def next_cron_window_utc(
    now: datetime | None = None,
    *,
    weekdays: list[int] | None = None,
) -> datetime:
    """Próxima ventana (hora UY) en cualquiera de los weekdays dados."""
    now_uy = _aware_utc(now or datetime.now(timezone.utc)).astimezone(UY_TZ)
    days = weekdays if weekdays is not None else _weekly_auto_scan_weekdays()
    if not days:
        days = [5, 6, 0]
    h, m = _weekly_auto_scan_target_hm()
    for add in range(0, 14):
        day = now_uy.date() + timedelta(days=add)
        if day.weekday() not in days:
            continue
        cand = datetime.combine(day, dt_time(h, m, 0), tzinfo=UY_TZ)
        if cand > now_uy:
            return cand.astimezone(timezone.utc)
    day = now_uy.date() + timedelta(days=7)
    while day.weekday() not in days:
        day += timedelta(days=1)
    return datetime.combine(day, dt_time(h, m, 0), tzinfo=UY_TZ).astimezone(timezone.utc)


def next_auto_scan_utc(now: datetime | None = None) -> datetime:
    """Próxima ventana nominal (vie/sáb/dom de noche, 01:00 UY por defecto)."""
    return next_cron_window_utc(now)


def _weekday_on_current_cron(last_weekday: int) -> int | None:
    """
    Si el último auto-análisis cayó en un día que sigue en el cron, se queda en ese día.
    El cron viejo de lunes (0) y martes (1) se mapea a sábado y domingo.
    """
    configured = _weekly_auto_scan_weekdays()
    if last_weekday in configured:
        return last_weekday
    legacy_shard_day = {0: 5, 1: 6}.get(last_weekday)
    if legacy_shard_day in configured:
        return legacy_shard_day
    return None


def next_auto_scan_after_last_cron(
    last_started: datetime,
    now: datetime | None = None,
) -> datetime:
    """
    Si hay un auto-análisis previo, el siguiente es el mismo shard a la hora del cron.
    Si esa ventana ya pasó, usa la próxima global.
    """
    now_utc = _aware_utc(now or datetime.now(timezone.utc))
    last_uy = _aware_utc(last_started).astimezone(UY_TZ)
    h, m = _weekly_auto_scan_target_hm()
    target_wd = _weekday_on_current_cron(last_uy.date().weekday())
    if target_wd is None:
        return next_cron_window_utc(now_utc)
    now_uy = now_utc.astimezone(UY_TZ)
    for add in range(0, 14):
        day = now_uy.date() + timedelta(days=add)
        if day.weekday() != target_wd:
            continue
        if day <= last_uy.date():
            continue
        cand = datetime.combine(day, dt_time(h, m, 0), tzinfo=UY_TZ)
        if cand > now_uy:
            return cand.astimezone(timezone.utc)
    return next_cron_window_utc(now_utc, weekdays=[target_wd])


def next_auto_scan_utc_for_brand(
    db: Session,
    brand_id: str,
    now: datetime | None = None,
) -> datetime:
    """Countdown de esta marca: el día de su shard, o el de su último daily_cron."""
    now_utc = _aware_utc(now or datetime.now(timezone.utc))
    try:
        shard = weekly_shard_for_brand(db, brand_id)
    except Exception:
        logger.exception("weekly shard lookup brand_id=%s", brand_id)
        shard = None
    if shard is not None:
        wd = weekday_for_weekly_shard(shard)
        if wd is not None:
            return next_cron_window_utc(now_utc, weekdays=[wd])
    last = (
        db.query(Scan.started_at)
        .filter(
            Scan.brand_id == brand_id,
            Scan.source == DAILY_CRON_SOURCE,
            Scan.started_at.isnot(None),
        )
        .order_by(Scan.started_at.desc())
        .first()
    )
    if last and last[0] is not None:
        return next_auto_scan_after_last_cron(last[0], now_utc)
    return next_auto_scan_utc(now_utc)


def next_auto_scan_local_label() -> str:
    """Etiqueta fija para panel (hora UY del cron)."""
    h, m = _weekly_auto_scan_target_hm()
    return f"{h:02d}:{m:02d}"


def _has_running_scan(db: Session, brand_id: str) -> bool:
    """True si esta marca tiene análisis en Cloro o cerrando fuentes (no cuenta solo en cola)."""
    return (
        db.query(Scan.id)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.is_(None),
            Scan.execution_status.in_(("running", "finalizing")),
        )
        .first()
        is not None
    )


def _has_pending_daily_cron_scan(db: Session, brand_id: str, prompt_set: str | None = None) -> bool:
    """Evita encolar dos auto-análisis semanales del mismo set si el cron se reintenta."""
    from app.dashboard.prompt_sets import prompt_set_column_equals

    q = db.query(Scan.id).filter(
        Scan.brand_id == brand_id,
        Scan.source == DAILY_CRON_SOURCE,
        Scan.finished_at.is_(None),
        Scan.execution_status.in_(("queued", "running", "finalizing")),
    )
    if prompt_set:
        q = q.filter(prompt_set_column_equals(Scan.prompt_set, prompt_set))
    return q.first() is not None


def _set_has_in_progress_scan(db: Session, brand_id: str, prompt_set: str) -> bool:
    """True si este set ya está en Cloro o cerrando fuentes."""
    from app.dashboard.prompt_sets import prompt_set_column_equals

    return (
        db.query(Scan.id)
        .filter(
            Scan.brand_id == brand_id,
            Scan.finished_at.is_(None),
            Scan.execution_status.in_(("running", "finalizing")),
            prompt_set_column_equals(Scan.prompt_set, prompt_set),
        )
        .first()
        is not None
    )


_CRON_RESPONSE_SAMPLE_LIMIT = 25


def _cron_append_sample(
    samples: list[dict[str, str]],
    entry: dict[str, str],
) -> None:
    if len(samples) < _CRON_RESPONSE_SAMPLE_LIMIT:
        samples.append(entry)


def _weekly_cron_user_order(user: User) -> tuple[int, float, str]:
    """Menor tupla primero: trial (0), pago (1), admin (2), no elegible (3)."""
    if not user_eligible_for_weekly_auto_scan(user):
        return (3, 0.0, user.id)
    if is_trial_plan_user(user):
        te = trial_end_utc(user)
        return (0, te.timestamp() if te else 0.0, user.id)
    if effective_plan(user) == PLAN_ADMIN:
        return (2, 0.0, user.id)
    return (1, 0.0, user.id)


def _weekly_cron_brand_skip_reason(db: Session, brand) -> str | None:
    """None si la marca puede encolarse en el cron (algún set con prompts + variaciones)."""
    from app.dashboard.enqueue_scan import prompt_sets_to_enqueue

    if not prompt_sets_to_enqueue(db, brand):
        return "no_prompts"
    if not list_variation_strings_for_brand_id(db, brand.id):
        return "no_variations"
    return None


def _weekly_cron_candidate_brand_ids(db: Session, eligible_users: list[User]) -> list[str]:
    ids: list[str] = []
    for user in eligible_users:
        for brand in list_user_brands(db, user.id):
            if _weekly_cron_brand_skip_reason(db, brand) is None:
                ids.append(brand.id)
    return ids


def balanced_weekly_cron_shard_map(brand_ids: list[str], shards: int) -> dict[str, int]:
    """
    Reparto parejo y estable: orden por brand_id, mitades iguales (diff máx. 1 entre shards).
    """
    if shards <= 1:
        return {(bid or "").strip(): 0 for bid in brand_ids if (bid or "").strip()}
    sorted_ids = sorted({(bid or "").strip() for bid in brand_ids if (bid or "").strip()})
    n = len(sorted_ids)
    if n == 0:
        return {}
    base, extra = divmod(n, shards)
    assignment: dict[str, int] = {}
    offset = 0
    for s in range(shards):
        count = base + (1 if s < extra else 0)
        for bid in sorted_ids[offset : offset + count]:
            assignment[bid] = s
        offset += count
    return assignment


def _build_weekly_cron_shard_map(db: Session, eligible_users: list[User], shards: int) -> dict[str, int]:
    return balanced_weekly_cron_shard_map(_weekly_cron_candidate_brand_ids(db, eligible_users), shards)


_shard_map_cache: tuple[float, int, dict[str, int]] | None = None
_SHARD_MAP_TTL_SECONDS = 300


def weekly_shard_for_brand(db: Session, brand_id: str) -> int | None:
    """Shard de esta marca en el reparto actual. Cache corto: el cron es semanal."""
    global _shard_map_cache
    shards = weekly_cron_shard_count()
    now_m = time.monotonic()
    if (
        _shard_map_cache
        and _shard_map_cache[1] == shards
        and now_m - _shard_map_cache[0] < _SHARD_MAP_TTL_SECONDS
    ):
        return _shard_map_cache[2].get((brand_id or "").strip())
    users = db.query(User).all()
    eligible = [u for u in users if user_eligible_for_weekly_auto_scan(u)]
    mapping = _build_weekly_cron_shard_map(db, eligible, shards)
    _shard_map_cache = (now_m, shards, mapping)
    return mapping.get((brand_id or "").strip())


def _gap_seconds_for_prompt_count(prompt_count: int) -> int:
    """
    Tiempo estimado que ocupará un análisis antes de arrancar el siguiente (hueco acumulativo).
    Por defecto ~150 s por prompt, máximo 25 min; nunca menos que DAILY_CRON_STAGGER_SECONDS.
    """
    try:
        floor = float((os.getenv("DAILY_CRON_STAGGER_SECONDS") or "90").strip())
    except ValueError:
        floor = 90.0
    floor = max(0.0, floor)
    try:
        per = float((os.getenv("DAILY_CRON_SECONDS_PER_PROMPT") or "150").strip())
    except ValueError:
        per = 150.0
    per = max(30.0, per)
    try:
        cap = int((os.getenv("DAILY_CRON_MAX_GAP_SECONDS") or str(25 * 60)).strip())
    except ValueError:
        cap = 25 * 60
    cap = max(int(floor), cap)

    if prompt_count <= 0:
        return max(60, int(floor))

    raw = int(prompt_count * per)
    return int(max(floor, min(cap, raw)))


def run_daily_auto_scans_for_all_users(
    db: Session,
    *,
    shard: int = 0,
    shards: int = 1,
) -> dict[str, Any]:
    """
    Programa un análisis por marca elegible en cola global.
    Huecos vía queue_ready_at (misma lógica acumulativa que antes con Timers).

    shard/shards: solo las marcas asignadas a este shard (reparto parejo entre candidatas).
    """
    if shards < 1:
        shards = 1
    if shard < 0 or shard >= shards:
        return {
            "scheduled_count": 0,
            "skipped_count": 0,
            "error_count": 1,
            "errors_sample": [{"error": f"shard inválido: {shard} (shards={shards})"}],
            "shard": shard,
            "shards": shards,
        }
    try:
        from app.dashboard.run_scan import abandon_stale_blocking_scans_global

        abandon_stale_blocking_scans_global(db)
    except Exception:
        logger.exception("abandon_stale_blocking_scans_global (daily cron)")
        try:
            db.rollback()
        except Exception:
            pass

    users = db.query(User).order_by(User.created_at.asc()).all()
    users_sorted = sorted(users, key=_weekly_cron_user_order)
    eligible_users = [u for u in users_sorted if user_eligible_for_weekly_auto_scan(u)]
    shard_map = _build_weekly_cron_shard_map(db, eligible_users, shards)
    skip_reasons: Counter = Counter()
    skipped_sample: list[dict[str, str]] = []
    scheduled_count = 0
    scheduled_sample: list[dict[str, str]] = []
    error_count = 0
    errors_sample: list[dict[str, str]] = []
    cumulative_delay_sec = 0.0

    def _skip(reason: str, entry: dict[str, str]) -> None:
        skip_reasons[reason] += 1
        _cron_append_sample(skipped_sample, {**entry, "reason": reason})

    for user in users_sorted:
        uid = user.id
        if not user_eligible_for_weekly_auto_scan(user):
            _skip("not_weekly_scan_eligible", {"user_id": uid})
            continue

        brands = list_user_brands(db, uid)
        if not brands:
            _skip("no_brands", {"user_id": uid})
            continue

        for brand in brands:
            assigned_shard = shard_map.get(brand.id)
            if assigned_shard is None:
                skip_reason = _weekly_cron_brand_skip_reason(db, brand)
                if skip_reason:
                    _skip(skip_reason, {"user_id": uid, "brand_id": brand.id})
                continue
            if assigned_shard != shard:
                _skip(f"cron_shard_{shard}_of_{shards}", {"user_id": uid, "brand_id": brand.id})
                continue
            try:
                from app.dashboard.enqueue_scan import prompt_sets_to_enqueue

                variation_strings = list_variation_strings_for_brand_id(db, brand.id)
                if not variation_strings:
                    _skip("no_variations", {"user_id": uid, "brand_id": brand.id})
                    continue

                sets = prompt_sets_to_enqueue(db, brand)
                if not sets:
                    _skip("no_prompts", {"user_id": uid, "brand_id": brand.id})
                    continue

                for prompt_set in sets:
                    if _has_pending_daily_cron_scan(db, brand.id, prompt_set):
                        _skip(
                            "daily_cron_already_pending",
                            {"user_id": uid, "brand_id": brand.id, "prompt_set": prompt_set},
                        )
                        continue
                    if _set_has_in_progress_scan(db, brand.id, prompt_set):
                        _skip(
                            "scan_already_running",
                            {"user_id": uid, "brand_id": brand.id, "prompt_set": prompt_set},
                        )
                        continue

                    prompts = prompts_for_scan_execution(db, brand, prompt_set=prompt_set)
                    if not prompts:
                        _skip("no_prompts", {"user_id": uid, "brand_id": brand.id, "prompt_set": prompt_set})
                        continue

                    n_prompts = len(prompts)
                    gap_after_this_scan = _gap_seconds_for_prompt_count(n_prompts)
                    delay_sec = cumulative_delay_sec
                    cumulative_delay_sec += float(gap_after_this_scan)
                    ready_at = None
                    if delay_sec > 0:
                        ready_at = datetime.now(timezone.utc) + timedelta(seconds=int(delay_sec))

                    scan = Scan(
                        brand_id=brand.id,
                        brand_url_at_scan=(brand.url or "").strip() or None,
                        analysis_prompt_text_at_scan=analysis_prompt_snapshot_from_brand(
                            db, brand, prompt_set=prompt_set
                        ),
                        source=DAILY_CRON_SOURCE,
                        execution_status="queued",
                        queue_ready_at=ready_at,
                        fast_scan=is_trial_plan_user(user),
                        prompt_set=prompt_set,
                    )
                    db.add(scan)
                    db.commit()
                    db.refresh(scan)

                    record_audit_event(
                        category="scan",
                        action="scan.started",
                        actor_user_id=uid,
                        subject_user_id=uid,
                        resource_type="scan",
                        resource_id=scan.id,
                        detail={
                            "brand_id": brand.id,
                            "source": DAILY_CRON_SOURCE,
                            "prompt_set": prompt_set,
                        },
                    )

                    scheduled_count += 1
                    _cron_append_sample(
                        scheduled_sample,
                        {
                            "user_id": uid,
                            "scan_id": scan.id,
                            "brand_id": brand.id,
                            "prompt_set": prompt_set,
                            "prompt_count": str(n_prompts),
                            "start_after_seconds": str(int(delay_sec)),
                            "estimated_gap_after_seconds": str(gap_after_this_scan),
                        },
                    )
                    logger.info(
                        "daily cron: scan %s… set=%s prompts=%s start_in=%.0fs gap_after=%ss",
                        scan.id[:8],
                        prompt_set,
                        n_prompts,
                        delay_sec,
                        gap_after_this_scan,
                    )
            except Exception as e:
                logger.exception("daily auto scan user_id=%s brand_id=%s: %s", uid, brand.id, e)
                try:
                    db.rollback()
                except Exception:
                    pass
                error_count += 1
                _cron_append_sample(
                    errors_sample,
                    {
                        "user_id": uid,
                        "brand_id": brand.id,
                        "error": str(e)[:500],
                    },
                )

    try_start_next_queued_scan()

    skipped_count = sum(skip_reasons.values())
    logger.info(
        "daily cron fin: scheduled=%s skipped=%s errors=%s por_motivo=%s",
        scheduled_count,
        skipped_count,
        error_count,
        dict(skip_reasons),
    )

    return {
        "shard": shard,
        "shards": shards,
        "scheduled_count": scheduled_count,
        "skipped_count": skipped_count,
        "error_count": error_count,
        "skipped_by_reason": dict(skip_reasons),
        "note": (
            "Este endpoint solo programa scans en cola y arranca el primero; no espera a que terminen. "
            "Duraciones de 60–120+ min por análisis son normales con muchos prompts."
        ),
        "stagger_floor_seconds": (os.getenv("DAILY_CRON_STAGGER_SECONDS") or "90").strip(),
        "seconds_per_prompt": (os.getenv("DAILY_CRON_SECONDS_PER_PROMPT") or "150").strip(),
        "max_gap_seconds": (os.getenv("DAILY_CRON_MAX_GAP_SECONDS") or str(25 * 60)).strip(),
        "scheduled_sample": scheduled_sample,
        "skipped_sample": skipped_sample,
        "errors_sample": errors_sample,
    }


def _preview_weekly_auto_scan_shard_slice(
    db: Session,
    eligible_users: list[User],
    *,
    shard: int,
    shards: int,
    shard_map: dict[str, int],
) -> tuple[int, int, Counter]:
    brands_in_shard = 0
    would_schedule = 0
    skip_reasons: Counter = Counter()
    for user in eligible_users:
        for brand in list_user_brands(db, user.id):
            assigned_shard = shard_map.get(brand.id)
            if assigned_shard is None:
                skip_reason = _weekly_cron_brand_skip_reason(db, brand)
                if skip_reason:
                    skip_reasons[skip_reason] += 1
                continue
            if assigned_shard != shard:
                skip_reasons["cron_shard_filtered"] += 1
                continue
            brands_in_shard += 1
            if _has_running_scan(db, brand.id):
                skip_reasons["scan_already_running"] += 1
                continue
            would_schedule += 1
    return brands_in_shard, would_schedule, skip_reasons


def preview_weekly_auto_scan_stats(
    db: Session,
    *,
    shard: int = 0,
    shards: int = 1,
) -> dict[str, Any]:
    """
    Conteo en seco (no encola): usuarios elegibles, marcas por dueño y cuántas programarían
    en una corrida del cron (misma lógica de skips que run_daily_auto_scans_for_all_users).
    """
    if shards < 1:
        shards = 1
    shard = max(0, min(shards - 1, shard))

    users = db.query(User).order_by(User.created_at.asc()).all()
    eligible_users = [u for u in users if user_eligible_for_weekly_auto_scan(u)]
    brands_owned_total = sum(len(list_user_brands(db, u.id)) for u in eligible_users)
    shard_map = _build_weekly_cron_shard_map(db, eligible_users, shards)

    brands_in_shard, would_schedule, skip_reasons = _preview_weekly_auto_scan_shard_slice(
        db, eligible_users, shard=shard, shards=shards, shard_map=shard_map
    )

    per_shard = None
    if shards > 1:
        per_shard = {}
        for s in range(shards):
            b, w, _ = _preview_weekly_auto_scan_shard_slice(
                db, eligible_users, shard=s, shards=shards, shard_map=shard_map
            )
            per_shard[str(s)] = {"brands_in_shard": b, "would_schedule_count": w}

    return {
        "shard": shard,
        "shards": shards,
        "users_total": len(users),
        "eligible_users_count": len(eligible_users),
        "ineligible_users_count": len(users) - len(eligible_users),
        "brands_owned_by_eligible_users": brands_owned_total,
        "brands_in_shard": brands_in_shard,
        "would_schedule_count": would_schedule,
        "skipped_preview_by_reason": dict(skip_reasons),
        "per_shard": per_shard,
        "note": (
            "would_schedule_count es el máximo que encolaría un POST con este shard; "
            "la cola global ejecuta de a un análisis. Con 3 crons (viernes, sábado y domingo de noche), "
            "cada marca recibe como máximo un auto-análisis por semana."
        ),
    }


def weekly_cron_shard_count() -> int:
    """Particiones del cron semanal (Render: vie/sáb/dom de noche, shards=3)."""
    try:
        return max(1, min(16, int((os.getenv("WEEKLY_CRON_SHARDS") or "3").strip())))
    except ValueError:
        return 3


def count_weekly_cron_active_brands(db: Session, *, shards: int | None = None) -> int:
    """
    Marcas que el cron semanal encolaría (suma de todos los shards).
    Misma lógica de elegibilidad que run_daily_auto_scans_for_all_users.
    """
    shards = weekly_cron_shard_count() if shards is None else max(1, min(16, shards))
    preview = preview_weekly_auto_scan_stats(db, shard=0, shards=shards)
    if shards == 1:
        return int(preview.get("would_schedule_count") or 0)
    per_shard = preview.get("per_shard") or {}
    return sum(int(v.get("would_schedule_count") or 0) for v in per_shard.values())


def daily_auto_scan_enabled() -> bool:
    return os.getenv("DAILY_AUTO_SCAN_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")
