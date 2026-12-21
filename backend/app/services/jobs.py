"""Job housekeeping."""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import JobStatus, TTSJob

_FINISHED = (JobStatus.COMPLETE, JobStatus.FAILED, JobStatus.CANCELLED)


def delete_finished_jobs(db: Session, job_ids: list[uuid.UUID]) -> None:
    """Remove finished jobs and their audio; unfinished ones are left alone."""
    finished = db.query(TTSJob).filter(TTSJob.id.in_(job_ids), TTSJob.status.in_(_FINISHED))
    audio_root = Path(settings.AUDIO_OUTPUT_DIR).resolve()
    paths = [Path(job.output_path).resolve() for job in finished if job.output_path]
    finished.delete(synchronize_session=False)
    db.commit()
    # Files last, and only ones inside the audio folder.
    for path in paths:
        if path.is_relative_to(audio_root):
            path.unlink(missing_ok=True)
