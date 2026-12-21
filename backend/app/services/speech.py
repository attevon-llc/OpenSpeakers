"""Turning a speech request into queued jobs, for /api and /v1 alike."""

from __future__ import annotations

import re
import uuid

from sqlalchemy.orm import Session

from app.core.registry import ModelSpec, queue_for
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.services.voices import as_uuid, find_profile
from app.tasks.tts_tasks import generate_tts


class SpeechError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def is_builtin_voice(spec: ModelSpec, voice: str) -> bool:
    return voice in spec.voices or bool(
        spec.voice_pattern and re.fullmatch(spec.voice_pattern, voice)
    )


def resolve_voice(
    db: Session, spec: ModelSpec, voice: str | None
) -> tuple[str | None, VoiceProfile | None]:
    """(voice id for the job, profile). Unknown names pass through to the model."""
    if not voice:
        return None, None
    if is_builtin_voice(spec, voice):
        return voice, None
    profile = find_profile(db, voice)
    if profile:
        if not spec.supports_cloning:
            raise SpeechError(400, f"Model {spec.id} cannot use a cloned voice")
        return str(profile.id), profile
    if as_uuid(voice):
        raise SpeechError(404, "Voice profile not found")
    return voice, None


def new_job(
    spec: ModelSpec,
    text: str,
    voice_id: str | None,
    profile: VoiceProfile | None,
    parameters: dict,
    batch_id: uuid.UUID | None = None,
) -> TTSJob:
    return TTSJob(
        model_id=spec.id,
        text=text,
        voice_id=voice_id,
        voice_profile_id=profile.id if profile else None,
        batch_id=batch_id,
        parameters=parameters,
        status=JobStatus.PENDING,
    )


def submit(db: Session, jobs: list[TTSJob]) -> None:
    """Persist the jobs, then queue them: a worker must find its row."""
    db.add_all(jobs)
    db.commit()
    for job in jobs:
        generate_tts.apply_async(args=[str(job.id)], queue=queue_for(job.model_id))
