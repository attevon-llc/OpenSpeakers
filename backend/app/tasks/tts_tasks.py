"""Celery tasks for TTS generation and voice cloning.

All GPU inference happens here — never in the FastAPI process.
The Celery worker runs with --concurrency=1 to prevent GPU memory contention.

Progress is published to Redis pub/sub (see app.api.websockets) so the
FastAPI WebSocket endpoint can stream it to the browser in real time.
"""

from __future__ import annotations

import base64
import io
import logging
import subprocess
import time
import uuid
import wave
from pathlib import Path

from app.core.celery import celery_app
from app.core.config import settings
from app.core.registry import get_registry, queue_for
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.models.base import GenerateRequest
from app.services.events import publish_progress as _pub
from app.services.jobs import move_job
from app.services.reference import fit_reference
from app.services.voices import as_uuid
from app.tasks.base import TTSTask

logger = logging.getLogger(__name__)


def _get_db():
    """Create a standalone DB session (not a FastAPI dependency)."""
    from app.core.database import SessionLocal

    return SessionLocal()


def _wait_for_transcript(profile: VoiceProfile, db, timeout_s: float = 5.0) -> None:
    """Briefly poll the DB for ASR completion before generation kicks off.

    The auto-transcribe pipeline normally finishes well before the user
    submits a TTS job, but a short clip uploaded immediately followed by a
    generate request can race the ASR task. We refresh the existing
    ``profile`` row every 250 ms up to ``timeout_s`` and return silently on
    timeout — downstream models still have their no-transcript fallback
    paths. Using ``db.refresh`` avoids issuing a fresh SELECT each tick.
    """
    deadline = time.monotonic() + max(0.0, timeout_s)
    while time.monotonic() < deadline:
        if profile.reference_text_status != "pending":
            return
        time.sleep(0.25)
        try:
            db.refresh(profile)
        except Exception:
            # Row deleted out from under us, or session error — give up
            # quietly; downstream models have a no-transcript fallback.
            return


def _build_request(db, job: TTSJob) -> GenerateRequest:
    """Turn a job row into a model request, resolving a voice profile to its audio.

    Each model expects ``request.voice_id`` to be either a built-in voice or a path on disk.
    A job made from a profile stores the profile UUID, which must be rewritten here, otherwise
    cloning silently falls back to the model's default voice.
    """
    voice_id = job.voice_id
    profile: VoiceProfile | None = None
    if job.voice_profile_id:
        profile = db.query(VoiceProfile).filter(VoiceProfile.id == job.voice_profile_id).first()
        if not profile:
            raise ValueError(f"Voice profile {job.voice_profile_id} no longer exists")
        # ``embedding_path`` is a clone artefact only for the profile's own model; the eval
        # pipeline also caches its ``.npy`` speaker embedding there, which no TTS model reads.
        artifact = profile.embedding_path or ""
        if artifact.endswith(".npy") or profile.model_id != job.model_id:
            artifact = ""
        voice_id = artifact or profile.reference_audio_path
    elif voice_id and as_uuid(voice_id):
        # Deleting a profile unlinks its jobs; never fall back to the default voice.
        raise ValueError(f"Voice profile {voice_id} no longer exists")

    params = job.parameters or {}
    extra = dict(params.get("extra") or {})
    # Cloning models read the transcript from ``extra["ref_text"]``; a caller's own wins.
    if profile and profile.reference_text_status == "pending":
        _wait_for_transcript(profile, db, timeout_s=5.0)
    if profile and profile.reference_text and "ref_text" not in extra:
        extra["ref_text"] = profile.reference_text

    spec = get_registry().get(job.model_id)
    limit = spec.reference_max_seconds if spec else None
    if (
        profile
        and limit
        and profile.reference_segments
        and voice_id == profile.reference_audio_path
    ):
        edited = profile.reference_text if profile.reference_text_status == "manual" else None
        fitted = fit_reference(voice_id, profile.reference_segments, edited, limit)
        if fitted:
            voice_id = fitted[0]
            if not (params.get("extra") or {}).get("ref_text"):
                extra["ref_text"] = fitted[1]

    return GenerateRequest(
        text=job.text,
        voice_id=voice_id,
        speed=params.get("speed", 1.0),
        pitch=params.get("pitch", 0.0),
        language=params.get("language", "en"),
        extra=extra,
    )


def _synthesize(model, request: GenerateRequest, job_id: str) -> tuple[bytes, float, str]:
    """Return (audio, seconds, format), publishing PCM chunks as they arrive when streaming."""
    if not getattr(model, "supports_streaming", False):
        result = model.generate(request)
        return result.audio_bytes, result.duration_seconds, result.format

    sample_rate = 24000
    chunks: list[bytes] = []
    for index, pcm16 in enumerate(model.stream_generate(request)):
        chunks.append(pcm16)
        _pub(
            job_id,
            {
                "type": "audio_chunk",
                "chunk_data": base64.b64encode(pcm16).decode("ascii"),
                "chunk_index": index,
                "sample_rate": sample_rate,
            },
        )
    pcm = b"".join(chunks)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buffer.getvalue(), len(pcm) / 2 / sample_rate, "wav"


def _save_audio(job_id: str, audio: bytes, audio_format: str, output_format: str) -> Path:
    """Write the audio, transcoding when another format was asked for."""
    output_dir = Path(settings.AUDIO_OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{job_id}.{audio_format}"
    path.write_bytes(audio)
    codec = {"mp3": "libmp3lame", "ogg": "libvorbis"}.get(output_format)
    if not codec or output_format == audio_format:
        return path
    target = output_dir / f"{job_id}.{output_format}"
    command = ["ffmpeg", "-y", "-i", str(path), "-codec:a", codec, str(target)]
    if subprocess.run(command, capture_output=True, timeout=120).returncode != 0:
        logger.warning("Transcoding job %s to %s failed", job_id, output_format)
        return path
    path.unlink(missing_ok=True)
    return target


def _score_similarity(job: TTSJob) -> None:
    """Queue speaker-similarity scoring of a cloned-voice job. Never fails the job."""
    if not (job.voice_profile_id and job.output_path):
        return
    try:
        from app.tasks.eval_tasks import compute_similarity

        compute_similarity.apply_async(args=[str(job.id)], queue=queue_for("kokoro"))
    except Exception:
        logger.exception("Failed to dispatch similarity task for job %s", job.id)


def _progress(job_id: str, step: str, percent: int, detail: str) -> None:
    _pub(job_id, {"type": "progress", "step": step, "percent": percent, "detail": detail})


def _fail(job_id: str, message: str) -> None:
    """Record a failure in a session of its own: the task's may be the thing that broke."""
    _pub(job_id, {"type": "error", "message": message})
    try:
        with _get_db() as db:
            move_job(db, uuid.UUID(job_id), JobStatus.FAILED, error_message=message)
    except Exception:
        logger.exception("Failed to update job status for %s", job_id)


def _cancelled(job_id: str) -> dict:
    _pub(job_id, {"type": "error", "message": "Job cancelled"})
    return {"job_id": job_id, "status": "cancelled"}


# Celery's time limits and terminating revoke do not exist in the threads pool; a hung job is
# ended by the ModelManager watchdog (MAX_GENERATION_SECONDS).
@celery_app.task(
    bind=True,
    base=TTSTask,
    name="app.tasks.tts_tasks.generate_tts",
    max_retries=0,
    track_started=True,
)
def generate_tts(self: TTSTask, job_id: str) -> dict:
    """Generate TTS audio for the given job.

    Publishes WebSocket-compatible progress events to Redis throughout execution.
    """
    db = _get_db()
    model_id = "?"
    try:
        job_uuid = uuid.UUID(job_id)
        job = db.get(TTSJob, job_uuid)
        if not job:
            raise ValueError(f"Job {job_id} not found")
        model_id = job.model_id

        # Cancelled while queued, or redelivered after it already ended.
        if not move_job(db, job_uuid, JobStatus.RUNNING, celery_task_id=self.request.id):
            return {"job_id": job_id, "status": "skipped"}

        _pub(job_id, {"type": "status", "status": "running", "detail": "Job picked up by worker…"})

        t_start = time.monotonic()

        params = job.parameters or {}
        _progress(job_id, "model_loading", 0, f"Loading {model_id}…")
        with self.manager.session(
            model_id,
            hostname=self.request.hostname or "",
            keep_alive=params.get("keep_alive"),
            on_timeout=lambda: _fail(job_id, "Generation took too long"),
        ) as model:
            # The wait for the GPU can be long: the job may have been cancelled meanwhile.
            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                return _cancelled(job_id)
            _progress(job_id, "model_loading", 100, f"{model_id} loaded, starting synthesis…")
            request = _build_request(db, job)
            _progress(job_id, "generating", 0, f"Generating {len(job.text)} characters…")
            audio_bytes, duration_seconds, audio_format = _synthesize(model, request, job_id)

        _progress(job_id, "generating", 100, "Saving audio…")
        output_path = _save_audio(
            job_id, audio_bytes, audio_format, params.get("output_format", "wav")
        )

        processing_time_ms = int((time.monotonic() - t_start) * 1000)
        if not move_job(
            db,
            job_uuid,
            JobStatus.COMPLETE,
            output_path=str(output_path),
            duration_seconds=duration_seconds,
            processing_time_ms=processing_time_ms,
        ):
            output_path.unlink(missing_ok=True)
            return _cancelled(job_id)

        db.refresh(job)
        _score_similarity(job)

        _pub(
            job_id,
            {
                "type": "complete",
                "job_id": job_id,
                "audio_url": f"/api/tts/jobs/{job_id}/audio",
                "duration": duration_seconds,
                "processing_ms": processing_time_ms,
            },
        )

        logger.info(
            "Job %s complete: %.1fs audio in %dms (model=%s)",
            job_id,
            duration_seconds,
            processing_time_ms,
            model_id,
        )

        return {"job_id": job_id, "status": "complete", "output_path": str(output_path)}

    except Exception as exc:
        logger.exception("Job %s failed (model=%s)", job_id, model_id)
        db.rollback()
        _fail(job_id, str(exc))
        raise
    finally:
        db.close()


@celery_app.task(
    name="app.tasks.tts_tasks.clone_voice",
    max_retries=0,
    track_started=True,
    soft_time_limit=300,
    time_limit=360,
)
def clone_voice(voice_profile_id: str) -> dict:
    """Record the clone metadata for a VoiceProfile record.

    The reference audio must already be saved to disk before calling this task.
    """
    db = _get_db()
    try:
        profile = (
            db.query(VoiceProfile).filter(VoiceProfile.id == uuid.UUID(voice_profile_id)).first()
        )
        if not profile:
            raise ValueError(f"VoiceProfile {voice_profile_id} not found")

        logger.info("Cloning voice %r with model %s", profile.name, profile.model_id)
        # Every model's clone_voice only records the reference: no weights, no GPU.
        model = get_registry()[profile.model_id].load_class()()
        if not model.supports_voice_cloning:
            raise ValueError(f"Model {profile.model_id} does not support voice cloning")
        metadata = model.clone_voice(audio_path=profile.reference_audio_path, name=profile.name)

        profile.extra_info = metadata
        if "embedding_path" in metadata:
            profile.embedding_path = metadata["embedding_path"]
        db.commit()

        logger.info("Voice cloning complete for profile %s", voice_profile_id)
        return {"voice_profile_id": voice_profile_id, "status": "complete"}
    except Exception:
        logger.exception("Voice cloning failed for %s", voice_profile_id)
        raise
    finally:
        db.close()
