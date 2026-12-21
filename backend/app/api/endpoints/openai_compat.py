"""OpenAI-compatible speech API, for Open WebUI and the OpenAI SDKs.

    client = OpenAI(base_url="http://localhost:8080/v1", api_key="not-needed")
    client.audio.speech.create(model="tts-1", voice="alloy", input="Hello!")

Open WebUI reads ``/v1/audio/models`` and ``/v1/audio/voices``.
https://github.com/open-webui/open-webui/blob/main/backend/open_webui/routers/audio/__init__.py
A bearer token is required only when ``API_TOKEN`` is set.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.registry import ModelSpec, get_registry, resolve_model
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.services.audio import FORMATS, convert
from app.services.speech import is_builtin_voice, new_job, submit
from app.services.voices import find_profile

logger = logging.getLogger(__name__)

_POLL_SECONDS = 0.25


def require_token(authorization: str = Header("")) -> None:
    if not settings.API_TOKEN:
        return
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(
        token.encode(), settings.API_TOKEN.encode()
    ):
        raise HTTPException(401, detail="Invalid API token", headers={"WWW-Authenticate": "Bearer"})


router = APIRouter(prefix="/v1", tags=["openai-compat"], dependencies=[Depends(require_token)])


def _parse_keep_alive(value: str | int | None) -> int | None:
    """Ollama-style keep_alive ("5m", "1h", "30s", -1, 0) as seconds; None = idle timeout."""
    if value is None or isinstance(value, int):
        return value
    text = value.strip().lower()
    unit = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(text[-1:])
    try:
        return int(text[:-1]) * unit if unit else int(text)
    except ValueError:
        return None


class OpenAISpeechRequest(BaseModel):
    model: str = "tts-1"
    input: str = Field(..., min_length=1, max_length=4096)
    voice: str = "alloy"
    response_format: str = "mp3"
    speed: float = Field(1.0, ge=0.25, le=4.0)
    keep_alive: str | int | None = Field(
        None,
        description='Ollama-style: -1 keep loaded, 0 unload after, "5m"; null = idle timeout.',
    )


def _openai_voice_names() -> list[str]:
    return sorted({name for spec in get_registry().values() for name in spec.openai_voices})


def _voice_for(
    db: Session, spec: ModelSpec, model_name: str, voice: str
) -> tuple[ModelSpec, str | None, VoiceProfile | None]:
    """Resolve the voice: built-in, then saved profile, then an OpenAI voice name."""
    if is_builtin_voice(spec, voice):
        return spec, voice, None
    profile = find_profile(db, voice)
    if profile:
        if model_name in spec.aliases:  # a tier name uses the model the voice was made for
            spec = get_registry().get(profile.model_id, spec)
        if not spec.supports_cloning:
            raise HTTPException(400, detail=f"Model {spec.id} cannot use a cloned voice")
        return spec, str(profile.id), profile
    if voice in _openai_voice_names():
        return spec, spec.openai_voices.get(voice, spec.default_voice), None
    if spec.free_voice:
        return spec, voice, None
    raise HTTPException(400, detail=f"Unknown voice {voice!r}; see /v1/audio/voices")


def _create_job(db: Session, req: OpenAISpeechRequest) -> uuid.UUID:
    spec = resolve_model(req.model)
    if spec is None:
        raise HTTPException(404, detail=f"Unknown model {req.model!r}; see /v1/models")
    if req.response_format not in FORMATS:
        raise HTTPException(400, detail=f"response_format must be one of {', '.join(FORMATS)}")
    spec, voice_id, profile = _voice_for(db, spec, req.model, req.voice)
    if spec.requires_voice and profile is None:
        raise HTTPException(400, detail=f"Model {spec.id} needs a cloned voice")
    parameters = {
        "speed": max(0.5, min(2.0, req.speed)),
        "language": "en",
        "output_format": "wav",  # converted on the way out
        "extra": {},
        "keep_alive": _parse_keep_alive(req.keep_alive),
    }
    job = new_job(spec, req.input, voice_id, profile, parameters)
    submit(db, [job])
    return job.id


def _poll(db: Session, job_id: uuid.UUID) -> tuple[JobStatus, str | None, str | None]:
    job = db.get(TTSJob, job_id, populate_existing=True)
    state = (job.status, job.output_path, job.error_message)
    db.rollback()  # hand the connection back between polls
    return state


def _cancel(db: Session, job_id: uuid.UUID) -> None:
    db.query(TTSJob).filter(
        TTSJob.id == job_id, TTSJob.status.in_([JobStatus.PENDING, JobStatus.RUNNING])
    ).update({TTSJob.status: JobStatus.CANCELLED})
    db.commit()


async def _wait_for_audio(db: Session, job_id: uuid.UUID) -> Path:
    deadline = time.monotonic() + settings.OPENAI_WAIT_SECONDS
    while True:
        status, output_path, error = await run_in_threadpool(_poll, db, job_id)
        if status == JobStatus.COMPLETE:
            break
        if status in (JobStatus.FAILED, JobStatus.CANCELLED):
            logger.warning("Speech job %s failed: %s", job_id, error)
            raise HTTPException(500, detail="Speech generation failed")
        if time.monotonic() >= deadline:
            # A job nobody waits for must not occupy the GPU later.
            await run_in_threadpool(_cancel, db, job_id)
            raise HTTPException(504, detail="Generation timed out")
        await asyncio.sleep(_POLL_SECONDS)
    if not output_path or not Path(output_path).is_file():
        raise HTTPException(500, detail="Audio file not found")
    return Path(output_path)


@router.post("/audio/speech")
async def openai_speech(req: OpenAISpeechRequest, db: Session = Depends(get_db)) -> Response:
    """OpenAI-compatible TTS. Responds when the audio is ready."""
    job_id = await run_in_threadpool(_create_job, db, req)
    path = await _wait_for_audio(db, job_id)
    media_type, output_args = FORMATS[req.response_format]
    filename = f"speech.{req.response_format}"
    if output_args is None:
        return FileResponse(path, media_type=media_type, filename=filename)
    return Response(
        await convert(path, output_args),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _model_ids() -> list[str]:
    return [name for spec in get_registry().values() for name in (spec.id, *spec.aliases)]


@router.get("/models")
def openai_list_models() -> dict:
    models = [{"id": i, "object": "model", "owned_by": "openspeakers"} for i in _model_ids()]
    return {"object": "list", "data": models}


@router.get("/audio/models")
def openai_audio_models() -> dict:
    return {"models": [{"id": i} for i in _model_ids()]}


@router.get("/audio/voices")
def openai_audio_voices(db: Session = Depends(get_db)) -> dict:
    """OpenAI names, saved voices (by id, shown by name) and every built-in voice."""
    voices = {name: name for name in _openai_voice_names()}
    saved = db.query(VoiceProfile.id, VoiceProfile.name).order_by(VoiceProfile.name).limit(500)
    voices.update({str(row.id): row.name for row in saved})
    for spec in get_registry().values():
        voices.update({voice: voice for voice in spec.voices})
    return {"voices": [{"id": i, "name": n} for i, n in voices.items()]}
