"""Transcribe an uploaded file on the ASR worker and wait for the text."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.core.registry import ASR_QUEUE
from app.db.models import VoiceProfile
from app.gpu import presence
from app.services.speech import SpeechError, offline_message
from app.services.uploads import save_upload
from app.tasks.asr_tasks import transcribe_upload

logger = logging.getLogger(__name__)

_OFFLINE = offline_message("transcription")
_SKIPPED = "transcript_error"  # key of a voice's extra_info: why it has no transcript


def worker_online() -> bool:
    return ASR_QUEUE in presence.online_queues()


def require_worker() -> None:
    if not worker_online():
        raise SpeechError(503, _OFFLINE)


def mark_skipped(profile: VoiceProfile) -> None:
    """Instead of queueing a transcription that would stay pending: say why there is none."""
    profile.reference_text_status = "failed"
    profile.extra_info = {**(profile.extra_info or {}), _SKIPPED: _OFFLINE}


def clear_skipped(profile: VoiceProfile) -> None:
    if profile.extra_info and _SKIPPED in profile.extra_info:
        profile.extra_info = {k: v for k, v in profile.extra_info.items() if k != _SKIPPED}


def model_names() -> list[str]:
    """The names /v1/audio/transcriptions accepts; all mean the worker's WHISPER_MODEL."""
    return ["whisper-1", f"faster-whisper-{settings.WHISPER_MODEL}"]


def transcribe_file(upload: UploadFile, language: str | None, prompt: str | None) -> dict:
    """{"text", "language", "duration", "segments"}. Blocks: call through core.waits.run_waiting."""
    require_worker()
    folder = Path(settings.AUDIO_OUTPUT_DIR).resolve() / "uploads"
    with tempfile.TemporaryDirectory(dir=_made(folder)) as scratch:
        path = save_upload(upload, Path(scratch) / "audio", settings.MAX_UPLOAD_MB)
        try:
            pending = transcribe_upload.apply_async(
                args=[str(path), language or None, prompt or None],
                queue=ASR_QUEUE,
                expires=settings.OPENAI_WAIT_SECONDS,
            )
            return pending.get(timeout=settings.OPENAI_WAIT_SECONDS)
        except Exception as exc:  # timeout, broker or the worker's own error
            logger.warning("Transcription failed: %s", exc)
            raise SpeechError(503, "Transcription is not available") from exc


def _made(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def words(segments: list[dict]) -> list[dict]:
    return [word for segment in segments for word in segment.get("words") or []]
