"""Costos medidos en el log de Cloro (async, 10 oct 2026) y topes de la cosecha."""

from __future__ import annotations

PROVIDERS = ("chatgpt", "aioverview", "gemini")
RUNS_PER_PROVIDER = 2

# Créditos por tarea async. ChatGPT incluye shopping, searchQueries y ads.
CREDITS_BY_PROVIDER = {
    "chatgpt": 7,
    "aioverview": 5,
    "gemini": 4,
}

CREDITS_PER_PROMPT = sum(CREDITS_BY_PROVIDER[p] for p in PROVIDERS) * RUNS_PER_PROVIDER  # 32
RESPONSES_PER_PROMPT = len(PROVIDERS) * RUNS_PER_PROVIDER  # 6
# Cada pregunta tiene 6 respuestas. Con 4 ya se cierra y no se piden las que faltan.
CLOSE_MIN_RESPONSES = 4

MONTHLY_ALLOWANCE = 250_000
CREDIT_FLOOR = 25_000
HARVEST_BUDGET = 115_000
IN_FLIGHT_MAX = 6
HARVEST_PRIORITY = 3
TASK_TIMEOUT_MINUTES = 12

TEMPLATES = (
    ("mejores", "¿Cuáles son los mejores {rubro} en {ciudad}?"),
    ("recomiendame", "Recomiéndame {rubro} en {ciudad}"),
    ("top10", "Top 10 {rubro} en {ciudad}"),
)

CITIES = (
    ("madrid", "Madrid", "ES", 0),
    ("barcelona", "Barcelona", "ES", 1),
    ("valencia", "Valencia", "ES", 2),
    ("cdmx", "Ciudad de México", "MX", 3),
    ("guadalajara", "Guadalajara", "MX", 4),
    ("monterrey", "Monterrey", "MX", 5),
    ("montevideo", "Montevideo", "UY", 6),
    ("maldonado", "Maldonado", "UY", 7),
    ("canelones", "Canelones", "UY", 8),
)
