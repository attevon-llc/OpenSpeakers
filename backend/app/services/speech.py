"""Turning a speech request into queued jobs, for /api and /v1 alike."""

from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy.orm import Session

from app.core.params import extra_error
from app.core.registry import ModelSpec, get_registry, model_info, queue_for
from app.db import model_settings as settings_repository
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.gpu import presence
from app.services.jobs import move_job
from app.services.model_settings import resolve
from app.services.script import MAX_TEXT_CHARS, Turn, transcript, voice_error
from app.services.voices import as_uuid, find_profile, short_reference, unfit_reason
from app.tasks.tts_tasks import generate_tts

logger = logging.getLogger(__name__)


class SpeechError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def offline_message(worker: str) -> str:
    return f"The {worker} worker is not running"


def require_worker(spec: ModelSpec) -> None:
    """503 rather than queueing work that no worker will take."""
    if spec.queue not in presence.online_queues():
        raise SpeechError(503, offline_message(model_info(spec)["name"]))


def is_builtin_voice(spec: ModelSpec, voice: str) -> bool:
    return voice in spec.voices or bool(
        spec.voice_pattern and re.fullmatch(spec.voice_pattern, voice)
    )


def check_reference(spec: ModelSpec, path: str) -> None:
    """Refuse a new clip that is too short for the model it is saved with."""
    if spec.reference_min_seconds is None:
        return
    if problem := short_reference(path, spec.reference_min_seconds):
        raise SpeechError(
            400,
            f"Model {spec.id} needs at least {spec.reference_min_seconds:g} s of speech "
            f"in the reference clip: {problem}",
        )


def check_fit(spec: ModelSpec, profile: VoiceProfile, ref_text: str | None = None) -> None:
    if reason := unfit_reason(spec, profile, ref_text):
        raise SpeechError(400, f"Voice {profile.name!r} does not fit model {spec.id}: {reason}")


def find_voice(db: Session, spec: ModelSpec, voice: str) -> tuple[str | None, VoiceProfile | None]:
    """The voice lookup of /api and /v1: a built-in voice of this model, or any saved voice.

    Returns (voice id for the job, profile); the id is None when ``voice`` names neither.
    """
    if is_builtin_voice(spec, voice):
        return voice, None
    if profile := find_profile(db, voice):
        return str(profile.id), profile
    if as_uuid(voice):
        raise SpeechError(404, "Voice profile not found")
    # Models compare names exactly, so a name in another case gets the registry's spelling.
    return next((known for known in spec.voices if known.lower() == voice.lower()), None), None


def resolve_voice(
    db: Session, spec: ModelSpec, voice: str | None, ref_text: str | None = None
) -> tuple[str | None, VoiceProfile | None]:
    """(voice id for the job, profile): a built-in voice of this model, or any saved voice."""
    if not voice:
        if spec.requires_voice:
            raise SpeechError(400, f"Model {spec.id} needs a cloned voice")
        return None, None
    voice_id, profile = find_voice(db, spec, voice)
    if profile:
        check_fit(spec, profile, ref_text)
    if voice_id is not None:
        return voice_id, profile
    # A model would speak an unknown name in its default voice instead.
    if spec.free_voice:
        return voice, None
    raise SpeechError(400, f"Unknown voice {voice!r} for model {spec.id}")


def new_job(
    spec: ModelSpec,
    text: str,
    voice_id: str | None,
    profile: VoiceProfile | None,
    parameters: dict,
    batch_id: uuid.UUID | None = None,
) -> TTSJob:
    problem = extra_error(spec.params, parameters.get("extra") or {})
    if problem:
        raise SpeechError(400, problem)
    return TTSJob(
        model_id=spec.id,
        text=text,
        voice_id=voice_id,
        voice_profile_id=profile.id if profile else None,
        batch_id=batch_id,
        parameters=parameters,
        status=JobStatus.PENDING,
    )


def script_job(
    db: Session,
    spec: ModelSpec,
    voices: list[str | None],
    turns: list[Turn],
    parameters: dict,
) -> TTSJob:
    """One job for a whole script. Speakers nobody uses are dropped."""
    turns = [(speaker, text.strip()) for speaker, text in turns if text.strip()]
    if not turns:
        raise SpeechError(400, "The script has no text")
    length = sum(len(text) for _, text in turns)
    if length > MAX_TEXT_CHARS:
        raise SpeechError(
            400, f"The script is {length:,} characters; the limit is {MAX_TEXT_CHARS:,}"
        )
    used = sorted({speaker for speaker, _ in turns})
    if used[-1] >= len(voices):
        raise SpeechError(400, f"The script names speaker {used[-1] + 1}, who has no voice entry")

    resolved: list[str | None] = []
    for speaker in used:
        voice = None
        if voices[speaker]:
            voice, _profile = resolve_voice(db, spec, voices[speaker])
        resolved.append(voice)
    problem = voice_error(spec, [voice is not None for voice in resolved])
    if problem:
        raise SpeechError(400, problem)

    turns = [(used.index(speaker), text) for speaker, text in turns]
    parameters["script"] = {"speakers": resolved, "turns": [list(turn) for turn in turns]}
    return new_job(spec, transcript(turns), None, None, parameters)


def submit(db: Session, jobs: list[TTSJob]) -> None:
    """Persist the jobs, then queue them: a worker must find its row."""
    rows, registry = settings_repository.read_all(db), get_registry()
    for model_id in {job.model_id for job in jobs}:
        if spec := registry.get(model_id):
            if not resolve(spec, rows).enabled:
                raise SpeechError(409, f"Model {model_id} is disabled")
            require_worker(spec)
    db.add_all(jobs)
    db.commit()
    for index, job in enumerate(jobs):
        try:
            generate_tts.apply_async(args=[str(job.id)], queue=queue_for(job.model_id))
        except Exception as exc:  # kombu, redis and socket errors share no base class
            logger.exception("Could not queue job %s", job.id)
            for stranded in jobs[index:]:
                move_job(db, stranded.id, JobStatus.FAILED, error_message="Could not be queued")
            raise SpeechError(503, "The job queue is unavailable") from exc
