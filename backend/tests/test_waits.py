"""Requests that wait on a worker must not starve the rest of the API (app/core/waits.py)."""

from __future__ import annotations

import io
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn

from app.core.config import settings
from app.db.models import VoiceProfile
from app.main import app
from app.tasks import asr_tasks, eval_tasks
from tests.sqlite_app import SqliteApp

_RESULT = {"text": "Hello.", "language": "en", "duration": 1.0, "segments": []}
_WAITERS = 60


class _Pending:
    def __init__(self, get: Callable[[], object]) -> None:
        self._get = get

    def get(self, timeout: float) -> object:
        assert timeout > 0
        return self._get()


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


def _asr(monkeypatch: pytest.MonkeyPatch, get: Callable[[], object]) -> None:
    monkeypatch.setattr(asr_tasks.transcribe_upload, "apply_async", lambda **_kwargs: _Pending(get))


def _transcribe(client, path: str = "/api/transcriptions") -> httpx.Response:
    files = {"file": ("a.wav", io.BytesIO(b"RIFFfake"), "audio/wav")}
    return client.post(path, files=files)


@pytest.fixture
def server(request: pytest.FixtureRequest) -> Iterator[str]:
    """The app under uvicorn, so requests and the thread pool behave as they do in service."""
    request.getfixturevalue("api")
    listening = socket.socket()
    listening.bind(("127.0.0.1", 0))
    listening.listen(128)
    running = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=running.run, kwargs={"sockets": [listening]})
    thread.start()
    yield f"http://127.0.0.1:{listening.getsockname()[1]}"
    running.should_exit = True
    thread.join(timeout=30)
    listening.close()


def test_waiting_transcriptions_leave_health_responsive(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()
    _asr(monkeypatch, lambda: release.wait(20) and _RESULT)
    answered = threading.Semaphore(0)
    responses: list[httpx.Response] = []

    def post() -> None:
        with httpx.Client(base_url=server, timeout=60) as client:
            responses.append(_transcribe(client))
        answered.release()

    threads = [threading.Thread(target=post) for _ in range(_WAITERS)]
    for thread in threads:
        thread.start()
    try:
        # All but the eight that may wait are answered while the worker is still busy.
        deadline = time.monotonic() + 10
        refused = 0
        while refused < _WAITERS - 8 and answered.acquire(timeout=deadline - time.monotonic()):
            refused += 1
        started = time.monotonic()
        httpx.get(f"{server}/health", timeout=60).raise_for_status()
        health_seconds = time.monotonic() - started
        early = [response.status_code for response in responses]
    finally:
        release.set()
        for thread in threads:
            thread.join(timeout=60)

    assert health_seconds < 0.5
    assert early == [503] * (_WAITERS - 8)
    assert {r.headers["retry-after"] for r in responses if r.status_code == 503} == {"5"}
    assert sorted(r.status_code for r in responses) == [200] * 8 + [503] * (_WAITERS - 8)


@pytest.mark.parametrize("path", ["/api/transcriptions", "/v1/audio/transcriptions"])
def test_a_failed_wait_frees_its_slot(
    api: SqliteApp, path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> object:
        raise TimeoutError("no answer")

    _asr(monkeypatch, fail)
    codes = [_transcribe(api.client, path).status_code for _ in range(10)]
    _asr(monkeypatch, lambda: _RESULT)
    last = _transcribe(api.client, path)

    assert codes == [503] * 10
    assert last.json()["text"] == "Hello."


def test_the_similarity_test_holds_no_database_connection_while_it_waits(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    voice = uuid.uuid4()
    with api.sessions() as db:
        db.add(VoiceProfile(id=voice, name="v", model_id="f5-tts", reference_audio_path="/a.wav"))
        db.commit()
    engine = api.sessions.kw["bind"]
    held: list[int] = []

    def score() -> float:
        held.append(engine.pool.checkedout())
        return 0.5

    monkeypatch.setattr(
        eval_tasks.reference_similarity, "apply_async", lambda **_kwargs: _Pending(score)
    )

    response = api.client.post(
        f"/api/voices/{voice}/test", files={"audio": ("t.wav", b"abc", "audio/wav")}
    )

    assert response.json() == {"similarity": 0.5}
    assert held == [0]
