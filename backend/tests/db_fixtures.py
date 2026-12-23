"""An empty PostgreSQL database of its own for the db tier, and a session on it migrated to head.

The database is ``openspeakers_migration_test`` on the app's server (``settings.DATABASE_URL``),
created and dropped again. Never the app's own: a migration round trip ends at base, which drops
every table. The server must be the openspeakers image (docker/postgres): migration 008 needs
pgvector and VectorChord.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import settings

BACKEND = Path(__file__).resolve().parents[1]
SCRATCH_DATABASE = "openspeakers_migration_test"


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    return config


@contextmanager
def scratch_database(cfg: Config) -> Iterator[str]:
    """A new, empty database that ``cfg`` points at; yields its URL."""
    app_url = make_url(settings.DATABASE_URL)
    url = app_url.set(database=SCRATCH_DATABASE).render_as_string(hide_password=False)
    admin = create_engine(app_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    drop = text(f'DROP DATABASE IF EXISTS "{SCRATCH_DATABASE}" WITH (FORCE)')
    with admin.connect() as connection:
        connection.execute(drop)
        connection.execute(text(f'CREATE DATABASE "{SCRATCH_DATABASE}"'))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    try:
        yield url
    finally:
        with admin.connect() as connection:
            connection.execute(drop)
        admin.dispose()


@contextmanager
def migrated_session() -> Iterator[Session]:
    """A session on a scratch database at head; whatever it commits is dropped with the database."""
    cfg = alembic_config()
    with scratch_database(cfg) as url:
        command.upgrade(cfg, "head")
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as db:
                yield db
        finally:
            engine.dispose()
