"""Which database Alembic opens, and the names it gives constraints. No server needed."""

from __future__ import annotations

import contextlib
import re
import types
from collections.abc import Callable
from pathlib import Path

import pytest
import sqlalchemy
from alembic import command
from alembic.config import Config
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.core.config import settings
from app.db import migrations
from app.db.models import Base  # importing the models registers their tables

BACKEND = Path(__file__).resolve().parents[1]


class _Opened(Exception):
    pass


def _database_opened_by(run: Callable[[], None], monkeypatch: pytest.MonkeyPatch) -> str:
    """The URL env.py builds its engine from; nothing connects."""

    def capture(configuration: dict, **_kwargs: object) -> None:
        raise _Opened(configuration["sqlalchemy.url"])

    monkeypatch.setattr(sqlalchemy, "engine_from_config", capture)
    with pytest.raises(_Opened) as opened:
        run()
    return str(opened.value)


def _config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    return config


def test_a_url_the_caller_set_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config()
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://u:p@nowhere:1/scratch")
    opened = _database_opened_by(lambda: command.current(config), monkeypatch)
    assert opened == "postgresql+psycopg://u:p@nowhere:1/scratch"


def test_the_ini_file_names_no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """A URL there would look like one the caller set."""
    monkeypatch.chdir(BACKEND)
    assert Config("alembic.ini").get_main_option("sqlalchemy.url") is None


def test_startup_migrations_open_the_apps_database_with_its_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "POSTGRES_PASSWORD", "s3cret")
    url = sqlalchemy.make_url(settings.DATABASE_URL)
    engine = types.SimpleNamespace(url=url, connect=lambda: contextlib.nullcontext())
    monkeypatch.setattr(migrations, "engine", engine)
    revision = types.SimpleNamespace(get_current_revision=lambda: None)
    monkeypatch.setattr(migrations.MigrationContext, "configure", lambda _conn: revision)
    monkeypatch.chdir(BACKEND)
    assert _database_opened_by(migrations.run_migrations, monkeypatch) == settings.DATABASE_URL


def test_unnamed_constraints_get_the_names_postgresql_would_give_them() -> None:
    """The released tables were created with PostgreSQL's own names; a drop must find them."""
    ddl = "".join(
        str(CreateTable(table).compile(dialect=postgresql.dialect()))
        for table in Base.metadata.sorted_tables
    )
    assert set(re.findall(r"CONSTRAINT (\w+)", ddl)) == {
        "job_embeddings_job_id_encoder_key",
        "job_embeddings_job_id_fkey",
        "job_embeddings_pkey",
        "model_settings_model_id_key",
        "model_settings_pkey",
        "tts_jobs_pkey",
        "tts_jobs_voice_profile_id_fkey",
        "voice_embeddings_pkey",
        "voice_embeddings_voice_profile_id_encoder_key",
        "voice_embeddings_voice_profile_id_fkey",
        "voice_profiles_pkey",
    }
    assert {index.name for table in Base.metadata.sorted_tables for index in table.indexes} == {
        "ix_tts_jobs_batch_id",
        "ix_tts_jobs_created_at_id",
        "ix_tts_jobs_model_id",
        "ix_tts_jobs_status",
        "ix_tts_jobs_voice_profile_id",
        "ix_voice_embeddings_embedding",
        "ix_voice_profiles_model_id",
    }
