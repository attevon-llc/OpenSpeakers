"""POST /api/tts/jobs/delete removes finished jobs and their audio."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.core.config import settings
from app.db.models import JobStatus, TTSJob
from tests.sqlite_app import SqliteApp


def test_finished_jobs_and_audio_go_and_running_ones_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = SqliteApp(tmp_path, monkeypatch)
    audio = Path(settings.AUDIO_OUTPUT_DIR) / "done.wav"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"audio")
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"not ours")
    jobs = {
        name: TTSJob(id=uuid.uuid4(), model_id="kokoro", text=name, status=status, output_path=path)
        for name, status, path in (
            ("done", JobStatus.COMPLETE, str(audio)),
            ("odd", JobStatus.FAILED, str(outside)),
            ("running", JobStatus.RUNNING, None),
        )
    }
    ids = {name: job.id for name, job in jobs.items()}
    with api.sessions() as db:
        db.add_all(jobs.values())
        db.commit()

    response = api.client.post("/api/tts/jobs/delete", json={"ids": [str(i) for i in ids.values()]})

    assert response.status_code == 204
    with api.sessions() as db:
        assert {name for name, i in ids.items() if db.get(TTSJob, i)} == {"running"}
    assert not audio.exists()
    assert outside.exists()


def test_more_than_100_ids_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    api = SqliteApp(tmp_path, monkeypatch)
    ids = [str(uuid.uuid4()) for _ in range(101)]
    assert api.client.post("/api/tts/jobs/delete", json={"ids": ids}).status_code == 422
