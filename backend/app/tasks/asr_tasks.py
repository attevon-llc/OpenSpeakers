"""Celery task that transcribes a voice profile's reference audio.

Runs on the dedicated ``tts.asr`` queue (``worker-asr`` container). The task
is idempotent and respects user edits: if the profile's
``reference_text_status`` has already been flipped to ``"manual"`` the task
returns without touching the row.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import asdict
from typing import TYPE_CHECKING

from app.core.celery import celery_app
from app.db.models import VoiceProfile

if TYPE_CHECKING:  # pragma: no cover — typing only
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def _get_db() -> Session:
    """Create a standalone DB session (not a FastAPI dependency)."""
    from app.core.database import SessionLocal

    return SessionLocal()


@celery_app.task(
    name="asr.transcribe_reference",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=2,
    track_started=True,
    soft_time_limit=180,
    time_limit=240,
)
def transcribe_reference(voice_profile_id: str) -> dict:
    """Run faster-whisper against ``voice_profile_id``'s reference audio.

    Persists ``reference_text``, ``reference_language`` and flips
    ``reference_text_status`` to ``"ready"`` (or ``"failed"`` on error).
    User-edited rows (status == ``"manual"``) are skipped so a late-running
    ASR task can never clobber an explicit edit.
    """
    # Lazy import — the ASR module pulls in faster-whisper which is only
    # installed in the worker-asr container.
    from app.asr.whisper import transcribe

    db = _get_db()
    profile: VoiceProfile | None = None
    try:
        try:
            pid = uuid.UUID(voice_profile_id)
        except (TypeError, ValueError):
            logger.warning("transcribe_reference: invalid uuid %r", voice_profile_id)
            return {"voice_profile_id": voice_profile_id, "status": "invalid"}

        profile = db.query(VoiceProfile).filter(VoiceProfile.id == pid).first()
        if profile is None:
            logger.info("transcribe_reference: profile %s not found", voice_profile_id)
            return {"voice_profile_id": voice_profile_id, "status": "missing"}

        # User-edited transcripts win over auto-detection unconditionally.
        if profile.reference_text_status == "manual":
            logger.info(
                "transcribe_reference: profile %s already manual — skipping",
                voice_profile_id,
            )
            return {"voice_profile_id": voice_profile_id, "status": "manual"}

        try:
            result = transcribe(profile.reference_audio_path)
            db.refresh(profile)  # the user may have typed a transcript meanwhile
        except Exception:
            # Re-raise after marking the row failed so Celery's retry kicks
            # in (autoretry_for=Exception, max_retries=2).
            db.refresh(profile)
            if profile.reference_text_status != "manual":
                profile.reference_text_status = "failed"
            raise

        if profile.reference_text_status == "manual":
            profile.reference_segments = result.segments
            return {"voice_profile_id": voice_profile_id, "status": "manual"}

        profile.reference_text = result.text
        profile.reference_language = result.language
        profile.reference_segments = result.segments
        profile.reference_text_status = "ready"
        logger.info(
            "transcribe_reference: profile %s ready (lang=%s, %d chars)",
            voice_profile_id,
            result.language,
            len(result.text),
        )
        return {
            "voice_profile_id": voice_profile_id,
            "status": "ready",
            "language": result.language,
        }
    finally:
        try:
            db.commit()
        except Exception:
            logger.exception("transcribe_reference: commit failed for %s", voice_profile_id)
            db.rollback()
        db.close()


@celery_app.task(name="asr.align_reference", soft_time_limit=180, time_limit=240)
def align_reference(voice_profile_id: str) -> dict:
    """Store the timestamps of a clip whose transcript the user typed. Never touches the text."""
    from app.asr.whisper import transcribe

    with _get_db() as db:
        profile = db.get(VoiceProfile, uuid.UUID(voice_profile_id))
        if profile is None:
            return {"voice_profile_id": voice_profile_id, "status": "missing"}
        result = transcribe(profile.reference_audio_path)
        profile.reference_segments = result.segments
        profile.reference_language = profile.reference_language or result.language
        db.commit()
    return {"voice_profile_id": voice_profile_id, "status": "aligned"}


@celery_app.task(name="asr.transcribe_upload", soft_time_limit=540, time_limit=600)
def transcribe_upload(path: str, language: str | None = None, prompt: str | None = None) -> dict:
    """A transcription request from the API, which waits for this result."""
    from app.asr.whisper import transcribe

    return asdict(transcribe(path, language=language, prompt=prompt, allow_empty=True))


@celery_app.task(name="asr.transcribe_clip", soft_time_limit=180, time_limit=240)
def transcribe_clip(voice_profile_id: str, clip_id: str) -> dict:
    """Write down what a voice's further reference clip says."""
    from app.asr.whisper import transcribe

    with _get_db() as db:
        profile = db.get(VoiceProfile, uuid.UUID(voice_profile_id))
        clips = list(profile.extra_references or []) if profile else []
        clip = next((c for c in clips if c["id"] == clip_id), None)
        if profile is None or clip is None:
            return {"voice_profile_id": voice_profile_id, "status": "missing"}
        text = transcribe(clip["path"]).text
        db.refresh(profile, with_for_update=True)  # clips may have changed meanwhile
        profile.extra_references = [
            {**c, "reference_text": text} if c["id"] == clip_id else c
            for c in profile.extra_references or []
        ]
        db.commit()
    return {"voice_profile_id": voice_profile_id, "status": "ready"}
