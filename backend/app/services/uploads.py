"""Saving uploaded audio."""

from __future__ import annotations

from pathlib import Path

from fastapi import UploadFile

from app.services.speech import SpeechError

_CHUNK = 1024 * 1024
AUDIO_SUFFIXES = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac", ".mp4", ".webm"}


def save_upload(upload: UploadFile, stem: Path, max_mb: int) -> Path:
    """Write to ``stem`` plus the upload's audio suffix; the client's file name is not used."""
    suffix = Path(upload.filename or "").suffix.lower()
    path = stem.with_suffix(suffix if suffix in AUDIO_SUFFIXES else ".wav")
    size = 0
    with path.open("wb") as out:
        while chunk := upload.file.read(_CHUNK):
            size += len(chunk)
            if size > max_mb * _CHUNK:
                path.unlink()
                raise SpeechError(413, f"The file is over {max_mb} MB")
            out.write(chunk)
    return path
