"""The real app over a SQLite file, with task dispatch recorded instead of sent."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core import database
from app.core.config import settings
from app.core.database import Base, get_db
from app.db import model_settings
from app.gpu import state as state_module
from app.main import app
from app.tasks import asr_tasks, eval_tasks, tts_tasks
from tests.fakes import FakeRedis

_read_all = model_settings.read_all  # taken before the autouse fixture replaces it


class SqliteApp:
    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.url = f"sqlite:///{path / 'app.db'}"
        self.monkeypatch = monkeypatch
        self.sent: list[tuple[str, list, str]] = []
        self.client = TestClient(app)
        self.sessions: sessionmaker[Session]
        self.restart()
        monkeypatch.setattr(model_settings, "read_all", _read_all)
        monkeypatch.setattr(settings, "AUDIO_OUTPUT_DIR", str(path / "audio"))
        monkeypatch.setattr(
            state_module, "_store", state_module.ModelStateStore(FakeRedis()), raising=False
        )
        for task in (
            tts_tasks.generate_tts,
            tts_tasks.clone_voice,
            asr_tasks.transcribe_reference,
            asr_tasks.align_reference,
            eval_tasks.embed_voice,
        ):
            monkeypatch.setattr(task, "apply_async", self._recorder(task.name.rsplit(".")[-1]))

    def _recorder(self, name: str):
        return lambda args, queue: self.sent.append((name, args, queue))

    def restart(self) -> None:
        """A new engine over the same file: only what was persisted survives."""
        engine = create_engine(self.url, connect_args={"check_same_thread": False})
        event.listen(engine, "connect", lambda conn, _r: conn.execute("PRAGMA foreign_keys=ON"))
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine, autoflush=False)
        self.monkeypatch.setattr(database, "SessionLocal", self.sessions)

        def _get_db() -> Iterator[Session]:
            with self.sessions() as db:
                yield db

        self.monkeypatch.setitem(app.dependency_overrides, get_db, _get_db)
