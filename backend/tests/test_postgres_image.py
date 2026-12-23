"""The database server is the openspeakers image: PostgreSQL 18 with pgvector and VectorChord."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.db_fixtures import migrated_session

pytestmark = pytest.mark.db


@pytest.fixture
def db() -> Iterator[Session]:
    with migrated_session() as session:
        yield session


def test_server_is_postgresql_18(db: Session) -> None:
    assert int(db.scalar(text("SHOW server_version_num"))) >= 180000


def test_migrations_install_both_extensions(db: Session) -> None:
    names = set(db.scalars(text("SELECT extname FROM pg_extension")))
    assert {"vector", "vchord"} <= names


def test_vchord_is_preloaded_without_a_command(db: Session) -> None:
    assert "vchord" in db.scalar(text("SHOW shared_preload_libraries"))
