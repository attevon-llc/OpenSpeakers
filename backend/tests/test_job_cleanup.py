"""The live-stack ``client`` fixture removes the jobs it created."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.db.models import JobStatus
from app.services.jobs import move_job
from tests.job_cleanup import remove_jobs, track_jobs
from tests.sqlite_app import SqliteApp


def test_every_job_a_client_creates_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sqlite = SqliteApp(tmp_path, monkeypatch)
    client = sqlite.client
    created = track_jobs(client)
    single = client.post("/api/tts/generate", json={"model_id": "kokoro", "text": "one"}).json()
    batch = client.post("/api/tts/batch", json={"model_id": "kokoro", "lines": ["a", "b"]}).json()
    refused = client.post("/api/tts/generate", json={"model_id": "kokoro", "text": ""})
    assert refused.status_code == 422
    assert created == [single["job_id"], *batch["job_ids"]]
    # One finished and two still queued, as after a test that timed out.
    with sqlite.sessions() as db:
        move_job(db, uuid.UUID(single["job_id"]), JobStatus.COMPLETE)

    remove_jobs(client, created)

    assert client.get("/api/tts/jobs").json()["total"] == 0
