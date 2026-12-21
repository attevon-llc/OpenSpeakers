"""Reference-audio transcription with segment and word timestamps.

Local: a faster-whisper singleton (``WHISPER_*`` settings), lazy-loaded on first use.
https://github.com/SYSTRAN/faster-whisper/tree/v1.2.1
Optional: an OpenAI-compatible ``/audio/transcriptions`` endpoint (``ASR_BASE_URL``), with the
local model as fallback.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from app.core.config import settings

if TYPE_CHECKING:  # pragma: no cover — typing only
    from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)

_MODEL: WhisperModel | None = None
_MODEL_LOCK = threading.Lock()

# verbose_json names the language in English; the column holds a short code.
_LANGUAGE_CODES = {
    "english": "en",
    "chinese": "zh",
    "japanese": "ja",
    "korean": "ko",
    "french": "fr",
    "german": "de",
    "spanish": "es",
    "portuguese": "pt",
    "italian": "it",
    "russian": "ru",
    "dutch": "nl",
    "polish": "pl",
    "hindi": "hi",
    "arabic": "ar",
}


class WhisperTranscriptionError(RuntimeError):
    """Raised when transcription produces no usable transcript."""


@dataclass
class Transcript:
    text: str
    language: str
    # [{"start", "end", "text", "words": [{"start", "end", "word"}]}]
    segments: list[dict]


def _get_model() -> WhisperModel:
    """Return the lazily-initialised faster-whisper model singleton."""
    global _MODEL
    if _MODEL is not None:
        return _MODEL

    with _MODEL_LOCK:
        if _MODEL is not None:  # pragma: no cover — double-checked locking
            return _MODEL

        # Imported lazily so the backend container (which doesn't ship
        # faster-whisper) can still import this module for type hints.
        from faster_whisper import WhisperModel

        logger.info(
            "Loading faster-whisper model=%s device=%s compute_type=%s",
            settings.WHISPER_MODEL,
            settings.WHISPER_DEVICE,
            settings.WHISPER_COMPUTE_TYPE,
        )
        _MODEL = WhisperModel(
            settings.WHISPER_MODEL,
            device=settings.WHISPER_DEVICE,
            compute_type=settings.WHISPER_COMPUTE_TYPE,
        )
    return _MODEL


def _transcribe_local(path: Path) -> Transcript:
    segments, info = _get_model().transcribe(
        str(path), vad_filter=True, beam_size=5, word_timestamps=True
    )
    # ``segments`` is a generator; iterate once to materialise.
    result = [
        {
            "start": seg.start,
            "end": seg.end,
            "text": seg.text,
            "words": [{"start": w.start, "end": w.end, "word": w.word} for w in seg.words or []],
        }
        for seg in segments
    ]
    text = "".join(seg["text"] for seg in result).strip()
    return Transcript(text, (info.language or "").strip() or "und", result)


def _transcribe_remote(path: Path) -> Transcript:
    headers = {}
    if settings.ASR_API_KEY:
        headers["Authorization"] = f"Bearer {settings.ASR_API_KEY}"
    with httpx.Client(timeout=120) as client, path.open("rb") as audio:
        response = client.post(
            f"{settings.ASR_BASE_URL.rstrip('/')}/audio/transcriptions",
            headers=headers,
            data={
                "model": settings.ASR_MODEL,
                "response_format": "verbose_json",
                "timestamp_granularities[]": ["word", "segment"],
            },
            files={"file": (path.name, audio)},
        )
    response.raise_for_status()
    body = response.json()
    words = body.get("words") or []
    segments = []
    for seg in body.get("segments") or []:
        own = seg.get("words") or [w for w in words if seg["start"] <= w["start"] < seg["end"]]
        segments.append(
            {
                "start": seg["start"],
                "end": seg["end"],
                "text": seg["text"],
                "words": [{k: w[k] for k in ("start", "end", "word")} for w in own],
            }
        )
    language = (body.get("language") or "und").strip().lower()
    language = _LANGUAGE_CODES.get(language, language[:8])
    return Transcript((body.get("text") or "").strip(), language, segments)


def transcribe(audio_path: str | Path) -> Transcript:
    """Transcribe ``audio_path`` with timestamps.

    Raises:
        FileNotFoundError: if ``audio_path`` does not exist on disk.
        WhisperTranscriptionError: if the result is empty (e.g. the VAD filter dropped
            every segment as silence).
    """
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    result = None
    if settings.ASR_BASE_URL:
        try:
            result = _transcribe_remote(path)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("External transcription failed (%s); using the local model", exc)
    result = result or _transcribe_local(path)
    if not result.text:
        raise WhisperTranscriptionError(
            f"Transcription produced no text for {path} (silence or VAD-filtered)"
        )
    return result
