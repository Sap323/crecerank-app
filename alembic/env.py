from logging.config import fileConfig
import os
from dotenv import load_dotenv

load_dotenv()
from app.db_url import prepare_database_url_for_process

prepare_database_url_for_process()

from sqlalchemy import engine_from_config
from sqlalchemy import pool
from alembic import context

from app.database import Base

# Import all models so that Base.metadata has every table
from app.auth import models as auth_models  # noqa: F401
from app.setup import models as setup_models  # noqa: F401
from app.dashboard import models as dashboard_models  # noqa: F401
from app.dashboard.autopilot import models as autopilot_models  # noqa: F401
from app.billing import models as billing_models  # noqa: F401
from app.referrals import models as referral_models  # noqa: F401

config = context.config
target_metadata = Base.metadata

if config.config_file_name is not None:
    # disable_existing_loggers=False: al correr migraciones dentro del lifespan de FastAPI,
    # el fileConfig por defecto desactivaba TODOS los loggers ya creados (app, uvicorn.access…)
    # y el servicio quedaba mudo en Render después del arranque.
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def get_url():
    return prepare_database_url_for_process()


def run_migrations_offline() -> None:
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {}) or {}
    configuration["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
