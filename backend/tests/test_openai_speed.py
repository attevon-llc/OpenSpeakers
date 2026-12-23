"""``/v1`` accepts OpenAI's speed range and limits it to what the models take."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import settings
from app.tasks import tts_tasks
from tests.sqlite_app import SqliteApp
from tests.test_openai_api import Worker


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


@pytest.mark.parametrize(("asked", "queued"), [(4.0, 2.0), (0.25, 0.5), (1.5, 1.5)])
def test_speed_is_limited_to_the_model_range(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch, asked: float, queued: float
) -> None:
    worker = Worker(api)
    monkeypatch.setattr(tts_tasks.generate_tts, "apply_async", worker)
    body = {"model": "tts-1", "input": "Hello.", "voice": "alloy", "speed": asked}
    assert api.client.post("/v1/audio/speech", json=body).status_code == 200
    [(job, _queue)] = worker.jobs
    assert job.parameters["speed"] == queued
