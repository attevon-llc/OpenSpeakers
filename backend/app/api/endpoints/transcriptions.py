"""Transcription for the web UI (/api); other apps use /v1/audio/transcriptions."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile

from app.schemas.transcription import VerboseTranscription
from app.services.transcription import transcribe_file, words

router = APIRouter(prefix="/transcriptions", tags=["transcriptions"])


@router.post("", response_model=VerboseTranscription)
def create_transcription(
    file: UploadFile = File(..., description="Audio to transcribe"),
    language: str = Form("", max_length=8, description="BCP-47 code; detected when empty"),
    prompt: str = Form("", max_length=1000, description="Names and terms to expect"),
) -> VerboseTranscription:
    result = transcribe_file(file, language, prompt)
    return VerboseTranscription(**result, words=words(result["segments"]))
