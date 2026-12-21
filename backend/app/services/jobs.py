"""Job housekeeping."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import JobStatus, TTSJob

_FINISHED = (JobStatus.COMPLETE, JobStatus.FAILED, JobStatus.CANCELLED)


def move_job(db: Session, job_id: uuid.UUID, to: JobStatus, **values) -> bool:
    """Set an unfinished job's status; False when it already ended (a cancel wins)."""
    unfinished = TTSJob.status.in_((JobStatus.PENDING, JobStatus.RUNNING))
    if to in _FINISHED:
        values["completed_at"] = datetime.now(UTC)
    moved = (
        db.query(TTSJob)
        .filter(TTSJob.id == job_id, unfinished)
        .update({"status": to, **values}, synchronize_session=False)
    )
    db.commit()
    return bool(moved)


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
