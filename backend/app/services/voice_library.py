"""Voices made from a result, and further reference clips of a voice."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.registry import get_registry
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.services.speech import SpeechError, check_reference, require_worker
from app.services.uploads import save_upload

MAX_CLIPS = 5
MAX_CLIP_SECONDS = 15  # what Fish Speech takes of one reference


def _voices_dir() -> Path:
    folder = Path(settings.AUDIO_OUTPUT_DIR).resolve() / "voices"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def profile_from_job(db: Session, job_id: uuid.UUID, name: str, model_id: str) -> VoiceProfile:
    """A saved voice whose clip is a finished result and whose transcript is its text."""
    spec = get_registry().get(model_id)
    if spec is None or not spec.supports_cloning:
        raise SpeechError(400, f"Model {model_id} cannot clone voices")
    require_worker(spec)  # the new voice is handed to that model's worker
    job = db.get(TTSJob, job_id)
    if job is None:
        raise SpeechError(404, "Job not found")
    if (job.parameters or {}).keys() & {"script", "task"}:
        raise SpeechError(400, "Only the speech of one voice can be saved")
    if job.status != JobStatus.COMPLETE or not job.output_path:
        raise SpeechError(409, "The job has no audio yet")
    source = Path(job.output_path)
    if not source.is_file():
        raise SpeechError(404, "Audio file not found")
    check_reference(spec, str(source))
    profile_id = uuid.uuid4()
    clip = _voices_dir() / f"{profile_id}{source.suffix}"
    shutil.copyfile(source, clip)  # deleting the job must not take the voice with it
    profile = VoiceProfile(
        id=profile_id,
        name=name,
        model_id=model_id,
        reference_audio_path=str(clip),
        reference_text=job.text,
        reference_text_status="manual",
        reference_language=(job.parameters or {}).get("language"),
    )
    db.add(profile)
    db.commit()
    return profile


def add_clip(db: Session, profile: VoiceProfile, upload: UploadFile, text: str | None) -> str:
    """Store one more clip of the voice; returns its id."""
    import librosa

    clips = list(profile.extra_references or [])
    if len(clips) >= MAX_CLIPS:
        raise SpeechError(400, f"A voice takes at most {MAX_CLIPS} further clips")
    clip_id = uuid.uuid4().hex
    path = save_upload(upload, _voices_dir() / f"{profile.id}-{clip_id}", settings.MAX_UPLOAD_MB)
    try:
        seconds = librosa.get_duration(path=path)
    except Exception as exc:  # soundfile and audioread raise unrelated types
        path.unlink(missing_ok=True)
        raise SpeechError(400, "The file is not readable audio") from exc
    if seconds > MAX_CLIP_SECONDS:
        path.unlink(missing_ok=True)
        raise SpeechError(400, f"A further clip is at most {MAX_CLIP_SECONDS} seconds")
    profile.extra_references = [*clips, {"id": clip_id, "path": str(path), "reference_text": text}]
    db.commit()
    return clip_id


def remove_clip(db: Session, profile: VoiceProfile, clip_id: str) -> None:
    clips = list(profile.extra_references or [])
    gone = [clip for clip in clips if clip["id"] == clip_id]
    if not gone:
        raise SpeechError(404, "Clip not found")
    profile.extra_references = [clip for clip in clips if clip["id"] != clip_id]
    db.commit()
    Path(gone[0]["path"]).unlink(missing_ok=True)


def clip_paths(profile: VoiceProfile) -> list[Path]:
    return [Path(clip["path"]) for clip in profile.extra_references or []]
