"""Cupo del mes repartido en un tramo por día, sin bajar del piso de créditos."""

from __future__ import annotations

import math
import os
from calendar import monthrange
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from app.corpus.constants import (
    CREDIT_FLOOR,
    HARVEST_BUDGET,
    MONTHLY_ALLOWANCE,
)


def _int_env(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def monthly_allowance() -> int:
    return _int_env("CORPUS_MONTHLY_ALLOWANCE", MONTHLY_ALLOWANCE)


def credit_floor() -> int:
    return _int_env("CORPUS_CREDIT_FLOOR", CREDIT_FLOOR)


def harvest_budget() -> int:
    return _int_env("CORPUS_HARVEST_BUDGET", HARVEST_BUDGET)


def in_flight_max() -> int:
    return max(1, _int_env("CORPUS_IN_FLIGHT_MAX", 6))


UY = ZoneInfo("America/Montevideo")
# El tramo arranca a las 23:00 de Uruguay y puede seguir hasta las 08:00.
HARVEST_START_HOUR_UY = 23
HARVEST_END_HOUR_UY = 8


def _moment(now: Optional[datetime] = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def in_night_shift(now: Optional[datetime] = None) -> bool:
    """True desde las 23:00 de Uruguay hasta las 08:00 del día siguiente."""
    local = _moment(now).astimezone(UY)
    return local.hour >= HARVEST_START_HOUR_UY or local.hour < HARVEST_END_HOUR_UY


def days_left_in_month(now: Optional[datetime] = None) -> int:
    """Días que faltan del mes, contando hoy."""
    moment = _moment(now)
    total = monthrange(moment.year, moment.month)[1]
    return max(1, total - moment.day + 1)


def planned_harvest_credits() -> int:
    from app.corpus.catalog import credits_per_rubro, primary_rubro_count

    return credits_per_rubro() * primary_rubro_count()


def cycle_end(now: Optional[datetime] = None) -> datetime:
    """El ciclo termina cuando empieza el siguiente día 8."""
    start = cycle_start(now)
    if start.month == 12:
        return datetime(start.year + 1, 1, 8, tzinfo=timezone.utc)
    return datetime(start.year, start.month + 1, 8, tzinfo=timezone.utc)


def days_elapsed_in_cycle(now: Optional[datetime] = None) -> int:
    moment = _moment(now)
    start = cycle_start(moment)
    return max(1, (moment.date() - start.date()).days + 1)


def days_after_today_in_cycle(now: Optional[datetime] = None) -> int:
    """Días enteros que quedan después de hoy, antes del próximo día 8."""
    moment = _moment(now)
    end = cycle_end(moment)
    return max(0, (end.date() - moment.date()).days - 1)


def harvest_nights_left(now: Optional[datetime] = None) -> int:
    """Noches que faltan en el ciclo, incluida la de hoy."""
    moment = _moment(now)
    end = cycle_end(moment)
    return max(1, (end.date() - moment.date()).days)


def daily_credit_budget(
    now: Optional[datetime] = None,
    credits_already_spent: int = 0,
    customer_credits: Optional[float] = None,
) -> int:
    """Tope de esta noche: el cupo que todavía cabe en el ciclo, repartido.

    CORPUS_DAILY_CREDITS fija el tope y sirve para pruebas.
    """
    raw = (os.getenv("CORPUS_DAILY_CREDITS") or "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    room = spend_room(
        credits_spent=credits_already_spent,
        customer_credits=customer_credits,
        now=now,
    )
    if room <= 0:
        return 0
    return room // harvest_nights_left(now)


def cycle_start(now: Optional[datetime] = None) -> datetime:
    """El cupo se renueva el día 8. Del 1 al 7 sigue vigente el ciclo anterior."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    if moment.day >= 8:
        return datetime(moment.year, moment.month, 8, tzinfo=timezone.utc)
    if moment.month == 1:
        return datetime(moment.year - 1, 12, 8, tzinfo=timezone.utc)
    return datetime(moment.year, moment.month - 1, 8, tzinfo=timezone.utc)


def periodo_for(now: Optional[datetime] = None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    return f"{moment.year:04d}-{moment.month:02d}"


def spend_room(
    *,
    credits_spent: int,
    customer_credits: Optional[float],
    now: Optional[datetime] = None,
) -> int:
    """Créditos que la cosecha todavía puede usar en lo que queda del ciclo.

    Reserva el piso y lo que los análisis de clientes seguirían gastando al
    ritmo de este ciclo. Si no se puede leer ese gasto, manda el presupuesto fijo.
    """
    spent = max(0, int(credits_spent))
    if customer_credits is None:
        return max(0, harvest_budget() - spent)
    elapsed = days_elapsed_in_cycle(now)
    future_customer = (float(customer_credits) / elapsed) * days_after_today_in_cycle(now)
    remaining = (
        monthly_allowance()
        - float(customer_credits)
        - spent
        - future_customer
        - credit_floor()
    )
    return max(0, int(math.floor(remaining)))
