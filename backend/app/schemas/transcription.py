from __future__ import annotations

from pydantic import BaseModel, field_validator


class TranscriptWord(BaseModel):
    start: float
    end: float
    word: str


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str


class Transcription(BaseModel):
    text: str


class VerboseTranscription(BaseModel):
    """OpenAI's verbose_json."""

    task: str = "transcribe"
    text: str
    language: str
    duration: float
    segments: list[TranscriptSegment]
    words: list[TranscriptWord]

    @field_validator("language", mode="before")
    @classmethod
    def _undetermined(cls, value: str | None) -> str:
        return value or "und"  # ISO 639: undetermined
