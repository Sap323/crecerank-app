from sqlalchemy.engine.url import make_url

from app.db_url import normalize_database_url


def test_render_postgres_url_uses_psycopg2():
    url = normalize_database_url(
        "postgres://user:pass@dpg-abc.oregon-postgres.render.com/crecerank"
    )
    assert url.startswith("postgresql+psycopg2://")
    assert make_url(url).get_driver_name() == "psycopg2"


def test_explicit_driver_is_left_alone():
    raw = "postgresql+psycopg2://user:pass@localhost:5432/crecerank"
    assert normalize_database_url(raw) == raw
