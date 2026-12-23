"""The job WebSocket ends a job whose worker died without publishing anything."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from pathlib import Path

import pytest

from app.api import websockets
from app.db.models import JobStatus, TTSJob
from tests.sqlite_app import SqliteApp

_RECHECK = 0.2


class _PubSub:
    """Delivers ``published``, then stays silent as a dead worker does.

    After ``give_up`` silent polls it publishes a marker, so a socket that never
    rechecks the row fails the test instead of hanging it.
    """

    def __init__(self, published: list[dict], give_up: int = 400) -> None:
        self.published, self.silent_left = list(published), give_up

    async def subscribe(self, _channel: str) -> None:
        return None

    async def get_message(self, **_kwargs) -> dict | None:
        await asyncio.sleep(0.005)
        if self.published:
            return {"data": json.dumps(self.published.pop(0))}
        self.silent_left -= 1
        if self.silent_left <= 0:
            return {"data": json.dumps({"type": "error", "message": "row never rechecked"})}
        return None

    async def aclose(self) -> None:
        return None


class _Redis:
    def __init__(self, published: list[dict]) -> None:
        self.published = published

    def pubsub(self) -> _PubSub:
        return _PubSub(self.published)

    async def aclose(self) -> None:
        return None


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


def test_socket_reports_a_job_that_failed_without_an_event(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = {"type": "progress", "step": "generating", "percent": 10}
    monkeypatch.setattr(websockets.aioredis, "from_url", lambda *_a, **_k: _Redis([live]))
    monkeypatch.setattr(websockets, "_RECHECK_SECONDS", _RECHECK)
    job = TTSJob(id=uuid.uuid4(), model_id="kokoro", text="x", status=JobStatus.RUNNING)
    job_id = job.id
    with api.sessions() as db:
        db.add(job)
        db.commit()

    with api.client.websocket_connect(f"/ws/jobs/{job_id}") as socket:
        assert socket.receive_json()["type"] == "status"
        assert socket.receive_json() == live
        with api.sessions() as db:
            row = db.get(TTSJob, job_id)
            row.status, row.error_message = JobStatus.FAILED, "worker lost"
            db.commit()
        failed_at = time.monotonic()
        assert socket.receive_json() == {"type": "error", "message": "worker lost"}
        assert time.monotonic() - failed_at < _RECHECK + 1
