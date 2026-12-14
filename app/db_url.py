"""
Normalización de DATABASE_URL (Render, .env vacío, postgres://, pegar con saltos de línea).
Usado por app.database y alembic/env.py antes de create_engine.
"""
from __future__ import annotations

import os
from typing import Optional

_DEFAULT_DB = "postgresql://postgres:postgres@localhost:5432/crecerank"


def normalize_database_url(url: Optional[str]) -> str:
    if url is None:
        return _DEFAULT_DB
    u = url.strip()
    u = u.replace("\ufeff", "").replace("\u200b", "")
    u = u.strip().strip('"').strip("'").strip()
    # Pegar desde PDF/mail a veces mete saltos de línea en medio
    u = "".join(line.strip() for line in u.splitlines()).strip()
    if not u:
        return _DEFAULT_DB
    if u.startswith("postgres://"):
        u = "postgresql://" + u[len("postgres://") :]
    # SQLAlchemy 2.1 trata postgresql:// como psycopg 3. El proyecto instala psycopg2.
    if u.startswith("postgresql://"):
        u = "postgresql+psycopg2://" + u[len("postgresql://") :]
    return u


def with_render_ssl(url: str) -> str:
    if "render.com" in url and "sslmode=" not in url:
        return url + ("?sslmode=require" if "?" not in url else "&sslmode=require")
    return url


def prepare_database_url_for_process() -> str:
    """
    Lee DATABASE_URL del entorno, normaliza y escribe de vuelta en os.environ.
    Así Alembic puede importar app.database sin URL rota.
    """
    raw = os.getenv("DATABASE_URL")
    u = normalize_database_url(raw or "")
    u = with_render_ssl(u)
    os.environ["DATABASE_URL"] = u
    return u


def validate_sqlalchemy_url(url: str) -> None:
    """Levanta ValueError con texto útil si la URL no la entiende SQLAlchemy."""
    from sqlalchemy.engine.url import make_url

    try:
        make_url(url)
    except Exception as e:
        raise ValueError(
            "DATABASE_URL no es válida. Revisá:\n"
            "• Copiá la **External Database URL** de Render en **una sola línea** (sin espacios antes/después del = en .env).\n"
            "• Si la contraseña tiene caracteres especiales (@ : / # ?), en la URL tenés que usar la forma "
            "codificada (ej. @ → %40).\n"
            f"• Error técnico: {e}"
        ) from e
