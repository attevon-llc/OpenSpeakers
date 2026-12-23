"""The language an external transcription server reports, as the short code we store."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import httpx
import pytest

from app.asr import whisper
from app.core.config import settings
from app.schemas.transcription import VerboseTranscription


def _remote(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, language: str | None):
    body = {"text": "hello", "language": language, "duration": 1.0}

    def post(_client: httpx.Client, url: str, **_kwargs) -> httpx.Response:
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", post)
    monkeypatch.setattr(settings, "ASR_BASE_URL", "http://asr.invalid/v1")
    clip = tmp_path / "clip.wav"
    clip.write_bytes(b"x")
    return whisper.transcribe(clip)


@pytest.mark.parametrize(
    ("reported", "stored"),
    [
        ("Swedish", None),
        ("norwegian nynorsk", None),
        ("sv", "sv"),
        ("yue", "yue"),
        ("English", "en"),
        (None, "und"),
    ],
)
def test_a_language_is_a_code_or_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, reported: str | None, stored: str | None
) -> None:
    assert _remote(monkeypatch, tmp_path, reported).language == stored


def test_an_unnamed_language_is_undetermined_in_the_response(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    result = asdict(_remote(monkeypatch, tmp_path, "Swedish"))

    assert VerboseTranscription(**result, words=[]).language == "und"
