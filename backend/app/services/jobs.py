"""Job housekeeping."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.registry import get_registry
from app.db.models import JobStatus, TTSJob

_FINISHED = (JobStatus.COMPLETE, JobStatus.FAILED, JobStatus.CANCELLED)


def move_job(db: Session, job_id: uuid.UUID, to: JobStatus, **values) -> bool:
    """Set an unfinished job's status; False when it already ended (a cancel wins)."""
    unfinished = TTSJob.status.in_((JobStatus.PENDING, JobStatus.RUNNING))
    if to in _FINISHED:
        values["completed_at"] = datetime.now(UTC)
    changes: dict[Any, Any] = {"status": to, **values}
    moved = (
        db.query(TTSJob)
        .filter(TTSJob.id == job_id, unfinished)
        .update(changes, synchronize_session=False)
    )
    db.commit()
    return bool(moved)


def fail_orphaned_jobs(db: Session, queues: set[str]) -> int:
    """Fail the running jobs of the models served on ``queues``; returns how many."""
    models = [spec.id for spec in get_registry().values() if spec.queue in queues]
    moved = (
        db.query(TTSJob)
        .filter(TTSJob.model_id.in_(models), TTSJob.status == JobStatus.RUNNING)
        .update(
            {
                "status": JobStatus.FAILED,
                "error_message": "The worker stopped while running this job; submit it again",
                "completed_at": datetime.now(UTC),
            },
            synchronize_session=False,
        )
    )
    db.commit()
    return moved


def delete_finished_jobs(db: Session, job_ids: list[uuid.UUID]) -> None:
    """Remove finished jobs and their audio; unfinished ones are left alone."""
    finished = db.query(TTSJob).filter(TTSJob.id.in_(job_ids), TTSJob.status.in_(_FINISHED))
    audio_root = Path(settings.AUDIO_OUTPUT_DIR).resolve()
    paths = [
        Path(path).resolve()
        for job in finished
        for path in (job.output_path, (job.parameters or {}).get("source"))
        if path
    ]
    finished.delete(synchronize_session=False)
    db.commit()
    # Files last, and only ones inside the audio folder.
    for path in paths:
        if path.is_relative_to(audio_root):
            path.unlink(missing_ok=True)
