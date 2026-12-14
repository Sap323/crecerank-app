"""Normalización de prompts, slugs y etiquetas de mes."""

from __future__ import annotations

import re
import unicodedata

_MONTHS_ES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def strip_accents(value: str) -> str:
    n = unicodedata.normalize("NFD", value or "")
    return "".join(c for c in n if unicodedata.category(c) != "Mn")


def slugify(value: str) -> str:
    raw = strip_accents(value).lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return raw or "rubro"


def normalize_match(value: str) -> str:
    raw = strip_accents(value).lower()
    raw = re.sub(r"[^a-z0-9]+", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def normalize_prompt(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def render_prompt(template: str, rubro: str, city: str) -> str:
    return template.format(rubro=rubro, ciudad=city)


def periodo_label(periodo: str) -> str:
    try:
        year, month = (periodo or "").split("-", 1)
        name = _MONTHS_ES[int(month) - 1]
    except (ValueError, IndexError):
        return periodo or ""
    return f"{name} {year}"
