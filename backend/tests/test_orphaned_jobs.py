"""A job left running by a worker that stopped is failed when that worker starts again."""

from __future__ import annotations

import types
from pathlib import Path

import pytest

from app.core import celery
from app.core.registry import queue_for
from app.db.models import JobStatus, TTSJob
from tests.sqlite_app import SqliteApp


def test_a_starting_worker_fails_only_its_own_orphaned_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = SqliteApp(tmp_path, monkeypatch)
    with api.sessions() as db:
        rows = [
            TTSJob(model_id="f5-tts", text="a", status=JobStatus.RUNNING),
            TTSJob(model_id="f5-tts", text="b", status=JobStatus.PENDING),
            TTSJob(model_id="kokoro", text="c", status=JobStatus.RUNNING),
        ]
        db.add_all(rows)
        db.commit()
        ids = [row.id for row in rows]
    queues = types.SimpleNamespace(consume_from={queue_for("f5-tts"): None})
    worker = types.SimpleNamespace(
        app=types.SimpleNamespace(amqp=types.SimpleNamespace(queues=queues))
    )

    celery.fail_orphaned_jobs_of(instance=worker)

    with api.sessions() as db:
        jobs = [db.get(TTSJob, job_id) for job_id in ids]
        assert [job.status for job in jobs] == [
            JobStatus.FAILED,
            JobStatus.PENDING,
            JobStatus.RUNNING,
        ]
        assert "stopped" in jobs[0].error_message
