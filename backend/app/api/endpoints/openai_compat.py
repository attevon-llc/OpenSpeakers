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
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, Security, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.endpoints.system import gpu_stats
from app.core.config import settings
from app.core.database import get_db
from app.core.registry import (
    ModelSpec,
    capabilities,
    get_registry,
    model_info,
    resolve_model,
)
from app.core.waits import run_waiting
from app.db import model_settings as settings_repository
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.gpu.state import read_model_states
from app.schemas.models import FeedModel, FeedPool, StatusFeed
from app.schemas.transcription import Transcription, VerboseTranscription
from app.services.audio import FORMATS, convert
from app.services.jobs import move_job
from app.services.model_settings import choose_gpu, resolve
from app.services.script import MAX_TEXT_CHARS
from app.services.speech import (
    check_fit,
    find_voice,
    new_job,
    offline_message,
    submit,
)
from app.services.transcription import model_names, transcribe_file, words
from app.services.voices import unfit_reason

logger = logging.getLogger(__name__)

_POLL_SECONDS = 0.25


_bearer = HTTPBearer(auto_error=False, description="Required only when API_TOKEN is set")


def require_token(credentials: HTTPAuthorizationCredentials | None = Security(_bearer)) -> None:
    if not settings.API_TOKEN:
        return
    if not credentials or not secrets.compare_digest(
        credentials.credentials.encode(), settings.API_TOKEN.encode()
    ):
        raise HTTPException(401, detail="Invalid API token", headers={"WWW-Authenticate": "Bearer"})


router = APIRouter(prefix="/v1", tags=["openai-compat"], dependencies=[Depends(require_token)])


def _parse_keep_alive(value: str | int | None) -> int | None:
    """Ollama-style keep_alive ("5m", "1h", "30s", -1, 0) as seconds; None = idle timeout."""
    if value is None or isinstance(value, int):
        return value
    text = value.strip().lower()
    unit = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(text[-1:])
    return int(text[:-1]) * unit if unit else int(text)


class VoiceRef(BaseModel):
    id: str


class OpenAISpeechRequest(BaseModel):
    model: str = Field("tts-1", description="A model id or alias from /v1/models")
    input: str = Field(
        ...,
        min_length=1,
        max_length=MAX_TEXT_CHARS,
        description="Long input is split at sentence ends and joined into one file",
    )
    voice: str | VoiceRef = Field(
        "alloy",
        description="OpenAI voice name, built-in voice, or a saved voice's id or name "
        "(/v1/audio/voices)",
    )
    response_format: Literal["mp3", "wav", "opus", "aac", "flac", "pcm"] = "mp3"
    speed: float = Field(1.0, ge=0.25, le=4.0, description="Limited to 0.5-2.0 by the models")
    stream_format: Literal["audio"] | None = Field(None, description="SSE is not supported")
    language: str | None = Field(
        None, description="BCP-47 code; the voice's own language when omitted"
    )
    extra: dict = Field(default_factory=dict, description="Model-specific settings (/api/models)")
    keep_alive: str | int | None = Field(
        None,
        description='Ollama-style: -1 keep loaded, 0 unload after, "5m"; null = idle timeout.',
    )

    @field_validator("keep_alive")
    @classmethod
    def _keep_alive_is_a_duration(cls, value: str | int | None) -> int | None:
        return _parse_keep_alive(value)


def _openai_voice_names() -> list[str]:
    return sorted({name for spec in get_registry().values() for name in spec.openai_voices})


def _model_for(spec: ModelSpec, profile: VoiceProfile, ref_text: str | None) -> ModelSpec:
    """A tier name takes a model that can use the voice, preferring the one it was made with."""
    registry = get_registry()
    candidates = [spec, registry.get(profile.model_id), *registry.values()]
    return next((s for s in candidates if s and not unfit_reason(s, profile, ref_text)), spec)


def _voice_for(
    db: Session, spec: ModelSpec, model_name: str, voice: str, ref_text: str | None
) -> tuple[ModelSpec, str | None, VoiceProfile | None]:
    """Resolve the voice: built-in or saved as /api does, then an OpenAI voice name."""
    voice_id, profile = find_voice(db, spec, voice)
    if profile:
        if model_name in spec.aliases:
            spec = _model_for(spec, profile, ref_text)
        check_fit(spec, profile, ref_text)
    if voice_id is not None:
        return spec, voice_id, profile
    if voice in _openai_voice_names():
        return spec, spec.openai_voices.get(voice, spec.default_voice), None
    if spec.free_voice:
        return spec, voice, None
    raise HTTPException(400, detail=f"Unknown voice {voice!r}; see /v1/audio/voices")


def _language_of(spec: ModelSpec, voice_id: str | None, profile: VoiceProfile | None) -> str:
    if profile:
        return profile.reference_language or "en"
    return spec.voice_meta.get(voice_id or "", {}).get("language", "en")


def _create_job(db: Session, req: OpenAISpeechRequest) -> uuid.UUID:
    spec = resolve_model(req.model)
    if spec is None:
        raise HTTPException(404, detail=f"Unknown model {req.model!r}; see /v1/models")
    voice = req.voice.id if isinstance(req.voice, VoiceRef) else req.voice
    ref_text = req.extra.get("ref_text")
    spec, voice_id, profile = _voice_for(db, spec, req.model, voice, ref_text)
    if spec.requires_voice and profile is None:
        raise HTTPException(400, detail=f"Model {spec.id} needs a cloned voice")
    parameters = {
        "speed": max(0.5, min(2.0, req.speed)),
        "language": req.language or _language_of(spec, voice_id, profile),
        "output_format": "wav",  # converted on the way out
        "extra": req.extra,
        "keep_alive": req.keep_alive,
    }
    job = new_job(spec, req.input, voice_id, profile, parameters)
    submit(db, [job])
    return job.id


def _poll(db: Session, job_id: uuid.UUID) -> tuple[JobStatus, str | None, str | None, float | None]:
    job = db.get(TTSJob, job_id, populate_existing=True)
    if job is None:
        raise HTTPException(500, detail="The job was deleted")
    state = (job.status, job.output_path, job.error_message, job.duration_seconds)
    db.rollback()  # hand the connection back between polls
    return state


async def _wait_for_audio(db: Session, job_id: uuid.UUID) -> tuple[Path, float | None]:
    deadline = time.monotonic() + settings.OPENAI_WAIT_SECONDS
    while True:
        status, output_path, error, seconds = await run_in_threadpool(_poll, db, job_id)
        if status == JobStatus.COMPLETE:
            break
        if status in (JobStatus.FAILED, JobStatus.CANCELLED):
            logger.warning("Speech job %s failed: %s", job_id, error)
            raise HTTPException(500, detail="Speech generation failed")
        if time.monotonic() >= deadline:
            # A job nobody waits for must not occupy the GPU later.
            await run_in_threadpool(move_job, db, job_id, JobStatus.CANCELLED)
            raise HTTPException(504, detail="Generation timed out")
        await asyncio.sleep(_POLL_SECONDS)
    if not output_path or not Path(output_path).is_file():
        raise HTTPException(500, detail="Audio file not found")
    return Path(output_path), seconds


@router.post(
    "/audio/speech",
    response_class=Response,
    responses={
        200: {
            "description": "The audio, in response_format (default mp3)",
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type, _args in FORMATS.values()
            },
        }
    },
)
async def openai_speech(req: OpenAISpeechRequest, db: Session = Depends(get_db)) -> Response:
    """OpenAI-compatible TTS. Responds when the audio is ready."""
    job_id = await run_in_threadpool(_create_job, db, req)
    path, seconds = await _wait_for_audio(db, job_id)
    headers = {} if seconds is None else {"X-Audio-Seconds": f"{seconds:.3f}"}
    media_type, output_args = FORMATS[req.response_format]
    filename = f"speech.{req.response_format}"
    if output_args is None:
        return FileResponse(path, media_type=media_type, filename=filename, headers=headers)
    return Response(
        await convert(path, output_args),
        media_type=media_type,
        headers={**headers, "Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/audio/transcriptions",
    response_model=Transcription | VerboseTranscription,
    responses={200: {"content": {"text/plain": {}}}},
)
async def openai_transcription(
    file: UploadFile = File(...),
    model: str = Form("whisper-1"),
    language: str = Form("", max_length=8),
    prompt: str = Form("", max_length=1000),
    response_format: Literal["json", "text", "verbose_json"] = Form("json"),
) -> Response | Transcription | VerboseTranscription:
    """OpenAI-compatible transcription on the ASR worker."""
    if model not in model_names():
        raise HTTPException(404, detail=f"Unknown transcription model {model!r}; see /v1/models")
    result = await run_waiting(transcribe_file, file, language, prompt)
    if response_format == "text":
        return PlainTextResponse(result["text"])
    if response_format == "json":
        return Transcription(text=result["text"])
    return VerboseTranscription(**result, words=words(result["segments"]))


def _entry(name: str, kind: str, abilities: list[str], best_for: str, warm: bool) -> dict:
    return {
        "id": name,
        "object": "model",
        "owned_by": "openspeakers",
        "kind": kind,
        "capabilities": abilities,
        "best_for": best_for,
        "status": {"value": "loaded" if warm else "unloaded"},
    }


def _speech_models(db: Session) -> list[dict]:
    """Every id and alias, with llama-swap's "is it cold" status of the model behind it."""
    states, rows = read_model_states(), settings_repository.read_all(db)
    return [
        _entry(
            name,
            "speech",
            capabilities(spec),
            spec.best_for,
            states.get(spec.id, {}).get("state") in ("loading", "loaded"),
        )
        for spec in get_registry().values()
        if resolve(spec, rows).enabled
        for name in (spec.id, *spec.aliases)
    ]


def _models(db: Session) -> list[dict]:
    listening = ["transcription", "segment_timestamps", "word_timestamps"]
    return _speech_models(db) + [
        _entry(name, "transcription", listening, "Speech to text", False) for name in model_names()
    ]


@router.get("/models")
def openai_list_models(db: Session = Depends(get_db)) -> dict:
    return {"object": "list", "data": _models(db)}


@router.get("/models/{model_id}")
def openai_get_model(model_id: str, db: Session = Depends(get_db)) -> dict:
    for model in _models(db):
        if model["id"] == model_id:
            return model
    raise HTTPException(404, detail=f"Unknown model {model_id!r}; see /v1/models")


@router.get("/audio/models")
def openai_audio_models(db: Session = Depends(get_db)) -> dict:
    return {"models": [{"id": model["id"]} for model in _speech_models(db)]}


_FEED_STATES = {"idle": "stopped", "offline": "stopped", "loaded": "ready"}


def _pool(gpu: int) -> FeedPool:
    nvml = gpu_stats(gpu).get("nvidia_smi", {})
    return FeedPool(
        name=f"gpu{gpu}",
        gpu=gpu,
        limit_mb=nvml.get("memory_total_mb"),
        used_mb=nvml.get("memory_used_mb"),
    )


@router.get("/status", response_model=StatusFeed)
def status_feed(db: Session = Depends(get_db)) -> StatusFeed:
    """Load state and GPU placement of every model, for a gateway or dashboard to poll."""
    states, rows = read_model_states(), settings_repository.read_all(db)
    models = []
    for spec in get_registry().values():
        state = states.get(spec.id, {})
        name = state.get("state", "idle")
        wanted = resolve(spec, rows)
        title = model_info(spec)["name"]
        reason = None
        if not wanted.enabled:
            reason = "disabled"
        elif name == "offline":
            reason = offline_message(title)
        models.append(
            FeedModel(
                id=spec.id,
                name=title,
                state=_FEED_STATES.get(name, name),
                gpu=state.get("gpu", choose_gpu(spec, wanted.gpu, [])),
                vram_mb=round(spec.vram_gb * 1024),
                expected_load_s=spec.load_seconds,
                since=state.get("since"),
                busy=state.get("busy", False),
                available=reason is None,
                reason=reason,
            )
        )
    pools = [_pool(gpu) for gpu in sorted({model.gpu for model in models})]
    return StatusFeed(updated_at=int(time.time()), pools=pools, models=models)


@router.get("/audio/voices")
def openai_audio_voices(db: Session = Depends(get_db)) -> dict:
    """OpenAI names, saved voices (by id, shown by name) and every built-in voice."""
    voices = {name: name for name in _openai_voice_names()}
    saved = db.query(VoiceProfile.id, VoiceProfile.name).order_by(VoiceProfile.name).limit(500)
    voices.update({str(row.id): row.name for row in saved})
    for spec in get_registry().values():
        voices.update({voice: voice for voice in spec.voices})
    return {"voices": [{"id": i, "name": n} for i, n in voices.items()]}
