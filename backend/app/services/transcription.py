"""Transcribe an uploaded file on the ASR worker and wait for the text."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.services.speech import SpeechError
from app.services.uploads import save_upload
from app.tasks.asr_tasks import transcribe_upload

logger = logging.getLogger(__name__)


def model_names() -> list[str]:
    """The names /v1/audio/transcriptions accepts; all mean the worker's WHISPER_MODEL."""
    return ["whisper-1", f"faster-whisper-{settings.WHISPER_MODEL}"]


def transcribe_file(upload: UploadFile, language: str | None, prompt: str | None) -> dict:
    """{"text", "language", "duration", "segments"}. Blocks: call from a sync endpoint."""
    folder = Path(settings.AUDIO_OUTPUT_DIR).resolve() / "uploads"
    with tempfile.TemporaryDirectory(dir=_made(folder)) as scratch:
        path = save_upload(upload, Path(scratch) / "audio", settings.MAX_UPLOAD_MB)
        try:
            pending = transcribe_upload.apply_async(
                args=[str(path), language or None, prompt or None],
                queue="tts.asr",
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
