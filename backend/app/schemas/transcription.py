from __future__ import annotations

from pydantic import BaseModel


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
