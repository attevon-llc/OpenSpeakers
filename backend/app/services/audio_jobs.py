"""Jobs made from an uploaded recording: voice conversion and speech editing."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.registry import ModelSpec
from app.db.models import VoiceProfile
from app.services.speech import new_job, submit
from app.services.uploads import save_upload


def create_audio_job(
    db: Session,
    spec: ModelSpec,
    upload: UploadFile,
    text: str,
    voice: tuple[str | None, VoiceProfile | None],
    parameters: dict,
) -> uuid.UUID:
    """Store the recording and queue the job; ``voice`` is ``resolve_voice``'s answer."""
    folder = Path(settings.AUDIO_OUTPUT_DIR).resolve() / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    source = save_upload(upload, folder / uuid.uuid4().hex, settings.MAX_UPLOAD_MB)
    try:
        job = new_job(spec, text, *voice, {**parameters, "source": str(source)})
        submit(db, [job])
    except Exception:
        source.unlink(missing_ok=True)
        raise
    return job.id
