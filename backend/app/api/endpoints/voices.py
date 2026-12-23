"""Voice profile endpoints (cloned voices)."""

from __future__ import annotations

import logging
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.registry import ASR_QUEUE, get_registry, queue_for
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.schemas.voices import (
    MAX_REFERENCE_TEXT_LEN,
    BuiltinVoice,
    SimilarityTestResponse,
    VoiceFromJob,
    VoiceListResponse,
    VoiceProfileResponse,
    VoiceProfileUpdate,
    _normalise_reference_text,
)
from app.services import transcription, voice_library
from app.services.speech import SpeechError, check_reference, require_worker
from app.services.voices import model_fit
from app.tasks.eval_tasks import reference_similarity
from app.tasks.tts_tasks import clone_voice

logger = logging.getLogger(__name__)

_SCORE_TIMEOUT_SECONDS = 60


def _response(profile: VoiceProfile) -> VoiceProfileResponse:
    response = VoiceProfileResponse.model_validate(profile)
    response.works_with, response.unfit = model_fit(profile)
    return response


def _attach_similarity_stats(
    profiles: list[VoiceProfile], db: Session
) -> list[VoiceProfileResponse]:
    """Return ``VoiceProfileResponse`` objects with ``avg_similarity`` and
    ``similarity_count`` populated via a single aggregate query.

    A profile with no scored jobs reports ``avg_similarity=None`` and
    ``similarity_count=0``.
    """
    if not profiles:
        return []

    profile_ids = [p.id for p in profiles]

    rows = (
        db.query(
            TTSJob.voice_profile_id,
            func.avg(TTSJob.speaker_similarity).label("avg_sim"),
            func.count(TTSJob.id).label("count"),
        )
        .filter(
            TTSJob.voice_profile_id.in_(profile_ids),
            TTSJob.speaker_similarity.isnot(None),
            TTSJob.status == JobStatus.COMPLETE,
        )
        .group_by(TTSJob.voice_profile_id)
        .all()
    )
    stats: dict[uuid.UUID, tuple[float | None, int]] = {
        row.voice_profile_id: (
            float(row.avg_sim) if row.avg_sim is not None else None,
            int(row.count),
        )
        for row in rows
    }

    out: list[VoiceProfileResponse] = []
    for p in profiles:
        avg_sim, count = stats.get(p.id, (None, 0))
        resp = _response(p)
        resp.avg_similarity = avg_sim
        resp.similarity_count = count
        out.append(resp)
    return out


router = APIRouter(prefix="/voices", tags=["voices"])

# Max reference audio duration in seconds (enforced upstream by the task)
MAX_REFERENCE_AUDIO_MB = 50


@router.get("", response_model=VoiceListResponse)
def list_voices(
    model_id: str | None = None,
    db: Session = Depends(get_db),
) -> VoiceListResponse:
    """List the saved voices; with ``model_id``, those that model can speak in."""
    profiles = db.query(VoiceProfile).order_by(VoiceProfile.created_at.desc()).all()
    voices = _attach_similarity_stats(profiles, db)
    if model_id:
        voices = [voice for voice in voices if model_id in voice.works_with]
    return VoiceListResponse(voices=voices, total=len(voices))


@router.post("", response_model=VoiceProfileResponse, status_code=201)
def create_voice_profile(
    name: str = Form(..., min_length=1, max_length=128, description="Usable as `voice` later"),
    model_id: str = Form(..., description="A model with supports_cloning (GET /api/models)"),
    reference_audio: UploadFile = File(..., description="Clip of the voice, up to 50 MB"),
    reference_text: str = Form(
        "", max_length=MAX_REFERENCE_TEXT_LEN, description="Transcript; auto-detected if empty"
    ),
    db: Session = Depends(get_db),
) -> VoiceProfileResponse:
    """Upload reference audio and create a voice profile.

    The voice embedding is generated asynchronously via a Celery task. The
    reference transcript is auto-detected by faster-whisper unless the caller
    supplied ``reference_text`` (a power-user override that skips ASR).
    """
    spec = get_registry().get(model_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Model {model_id!r} not found")
    if not spec.supports_cloning:
        raise HTTPException(status_code=400, detail=f"Model {model_id!r} cannot clone voices")
    try:
        normalised_reference_text = _normalise_reference_text(reference_text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    require_worker(spec)
    # Validate file type — accept all common audio containers (ffmpeg handles decoding)
    ALLOWED_TYPES = {
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/flac",
        "audio/x-flac",
        "audio/ogg",
        "audio/opus",
        "audio/mp4",
        "audio/x-m4a",
        "audio/aac",
        "video/mp4",  # browsers sometimes report M4A as video/mp4
        "audio/webm",  # browser recordings
        "video/webm",
        "application/octet-stream",  # clients that do not name a type
    }
    content_type = (reference_audio.content_type or "").split(";")[0].strip()
    if content_type and content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported audio type: {content_type}. Use WAV, MP3, FLAC, M4A, or OGG.",
        )

    # Save reference audio
    voice_id = uuid.uuid4()
    audio_dir = Path(settings.AUDIO_OUTPUT_DIR) / "voices"
    audio_dir.mkdir(parents=True, exist_ok=True)

    # Whitelist extensions. The filename is user-controlled — taking only the
    # suffix via Path() and checking it against a known list means we can't
    # accidentally write an .exe or hit a case-difference issue in downstream
    # tools. The stored filename uses a generated UUID so the original basename
    # never reaches disk.
    ALLOWED_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac", ".mp4", ".webm"}
    ext = Path(reference_audio.filename or "ref.wav").suffix.lower()
    if not ext or ext not in ALLOWED_EXTS:
        ext = ".wav"
    ref_path = audio_dir / f"{voice_id}{ext}"

    with ref_path.open("wb") as f:
        shutil.copyfileobj(reference_audio.file, f)

    # Check file size
    size_mb = ref_path.stat().st_size / (1024 * 1024)
    if size_mb > MAX_REFERENCE_AUDIO_MB:
        ref_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=413,
            detail=f"Audio file too large: {size_mb:.1f} MB > {MAX_REFERENCE_AUDIO_MB} MB",
        )

    try:
        check_reference(spec, str(ref_path))
    except SpeechError:
        ref_path.unlink(missing_ok=True)
        raise

    # Create DB record. If the user supplied a transcript, persist it as
    # ``manual`` (and skip ASR entirely); otherwise mark it ``pending`` and
    # dispatch the auto-transcribe task below.
    if normalised_reference_text:
        ref_text_value: str | None = normalised_reference_text
        ref_text_status = "manual"
    else:
        ref_text_value = None
        ref_text_status = "pending"

    profile = VoiceProfile(
        id=voice_id,
        name=name,
        model_id=model_id,
        reference_audio_path=str(ref_path),
        reference_text=ref_text_value,
        reference_text_status=ref_text_status,
    )
    asr = settings.AUTO_TRANSCRIBE_REFERENCES and transcription.worker_online()
    if settings.AUTO_TRANSCRIBE_REFERENCES and not asr and ref_text_status == "pending":
        transcription.mark_skipped(profile)
    db.add(profile)
    db.commit()
    db.refresh(profile)

    # Dispatch embedding generation task (model-specific queue routing).
    clone_voice.apply_async(args=[str(profile.id)], queue=queue_for(model_id))

    # Dispatch auto-transcription unless the user pre-filled the transcript.
    # Sending args by name to keep the call site readable; the task lives in
    # a separate worker container so we route via apply_async + queue.
    # Every clip gets timestamps; a typed transcript is kept and only aligned.
    if asr:
        from app.tasks.asr_tasks import align_reference, transcribe_reference

        task = transcribe_reference if ref_text_status == "pending" else align_reference
        task.apply_async(args=[str(profile.id)], queue=ASR_QUEUE)

    return _response(profile)


def _profile_or_404(db: Session, voice_id: uuid.UUID) -> VoiceProfile:
    profile = db.get(VoiceProfile, voice_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")
    return profile


@router.post("/from-job", response_model=VoiceProfileResponse, status_code=201)
def create_voice_from_job(
    request: VoiceFromJob, db: Session = Depends(get_db)
) -> VoiceProfileResponse:
    """Save a finished result, such as a designed voice, to the voice library."""
    profile = voice_library.profile_from_job(db, request.job_id, request.name, request.model_id)
    db.refresh(profile)
    clone_voice.apply_async(args=[str(profile.id)], queue=queue_for(request.model_id))
    if settings.AUTO_TRANSCRIBE_REFERENCES and transcription.worker_online():
        from app.tasks.asr_tasks import align_reference

        align_reference.apply_async(args=[str(profile.id)], queue=ASR_QUEUE)
    return _response(profile)


@router.post("/{voice_id}/clips", response_model=VoiceProfileResponse, status_code=201)
def add_reference_clip(
    voice_id: uuid.UUID,
    reference_audio: UploadFile = File(..., description="Another clip of the voice, up to 15 s"),
    reference_text: str = Form(
        "", max_length=MAX_REFERENCE_TEXT_LEN, description="Transcript; auto-detected if empty"
    ),
    db: Session = Depends(get_db),
) -> VoiceProfileResponse:
    """Add a clip for models with the multi_reference capability."""
    profile = _profile_or_404(db, voice_id)
    try:
        text = _normalise_reference_text(reference_text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    clip_id = voice_library.add_clip(db, profile, reference_audio, text)
    if not text and settings.AUTO_TRANSCRIBE_REFERENCES and transcription.worker_online():
        from app.tasks.asr_tasks import transcribe_clip

        transcribe_clip.apply_async(args=[str(profile.id), clip_id], queue=ASR_QUEUE)
    db.refresh(profile)
    return _response(profile)


@router.delete("/{voice_id}/clips/{clip_id}", status_code=204)
def remove_reference_clip(voice_id: uuid.UUID, clip_id: str, db: Session = Depends(get_db)) -> None:
    voice_library.remove_clip(db, _profile_or_404(db, voice_id), clip_id)


# NOTE: /builtin/{model_id} must come BEFORE /{voice_id} to avoid route conflicts
@router.get("/builtin/{model_id}", response_model=list[BuiltinVoice])
def list_builtin_voices(model_id: str) -> list[BuiltinVoice]:
    """List built-in voices for a specific model."""
    spec = get_registry().get(model_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Model {model_id!r} not found")

    return [
        BuiltinVoice(model_id=model_id, **{k: v for k, v in voice.items() if k != "hidden"})
        for voice in spec.voice_meta.values()
        if not voice.get("hidden")
    ]


@router.get("/{voice_id}", response_model=VoiceProfileResponse)
def get_voice_profile(voice_id: uuid.UUID, db: Session = Depends(get_db)) -> VoiceProfileResponse:
    """Get a single voice profile by ID."""
    profile = db.query(VoiceProfile).filter(VoiceProfile.id == voice_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")
    return _attach_similarity_stats([profile], db)[0]


@router.patch("/{voice_id}", response_model=VoiceProfileResponse)
def update_voice_profile(
    voice_id: uuid.UUID,
    update: VoiceProfileUpdate,
    db: Session = Depends(get_db),
) -> VoiceProfileResponse:
    """Update name, description, tags, or reference transcript on a voice profile.

    Editing ``reference_text`` to a non-empty value flips the workflow status
    to ``"manual"`` so a late-running ASR task can never overwrite the user's
    edit. Clearing it (passing an empty string / ``None``) resets the status
    to ``"pending"`` and re-dispatches the auto-transcribe task.
    """
    profile = db.query(VoiceProfile).filter(VoiceProfile.id == voice_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")

    if update.name is not None:
        profile.name = update.name
    if update.description is not None:
        profile.description = update.description
    if update.tags is not None:
        profile.tags = update.tags

    # Track whether we need to (re-)dispatch ASR after the commit.
    redispatch_asr = False
    fields_set = update.model_fields_set
    if "reference_text" in fields_set:
        # ``_normalise_reference_text`` already turned empty/whitespace input
        # into ``None`` during validation.
        if update.reference_text is None:
            profile.reference_text = None
            profile.reference_text_status = "pending"
            transcription.clear_skipped(profile)
            if settings.AUTO_TRANSCRIBE_REFERENCES:
                redispatch_asr = transcription.worker_online()
                if not redispatch_asr:
                    transcription.mark_skipped(profile)
        else:
            profile.reference_text = update.reference_text
            profile.reference_text_status = "manual"
    if "reference_language" in fields_set and update.reference_language is not None:
        profile.reference_language = update.reference_language

    db.commit()
    db.refresh(profile)

    if redispatch_asr:
        from app.tasks.asr_tasks import transcribe_reference

        transcribe_reference.apply_async(args=[str(profile.id)], queue=ASR_QUEUE)

    return _response(profile)


@router.post("/{voice_id}/transcribe", response_model=VoiceProfileResponse)
def retranscribe_voice_profile(
    voice_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> VoiceProfileResponse:
    """Re-run the auto-transcribe task for a voice profile.

    Resets ``reference_text`` to ``None`` and ``reference_text_status`` to
    ``"pending"`` before dispatching. Useful when the audio file changed or
    the previous attempt failed.
    """
    profile = db.query(VoiceProfile).filter(VoiceProfile.id == voice_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")
    transcription.require_worker()

    transcription.clear_skipped(profile)
    profile.reference_text = None
    profile.reference_segments = None
    profile.reference_text_status = "pending"
    db.commit()
    db.refresh(profile)

    from app.tasks.asr_tasks import transcribe_reference

    transcribe_reference.apply_async(args=[str(profile.id)], queue=ASR_QUEUE)
    return _response(profile)


@router.post("/{voice_id}/test", response_model=SimilarityTestResponse)
def test_voice_similarity(
    voice_id: uuid.UUID,
    audio: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> SimilarityTestResponse:
    """Speaker similarity between the profile's reference and an uploaded clip.

    Scored by the Kokoro worker, which has the speaker model; 503 if it does not answer.
    """
    profile = db.get(VoiceProfile, voice_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")

    # The worker reads the clip from the shared audio volume.
    suffix = Path(audio.filename or "test.wav").suffix.lower() or ".wav"
    folder = Path(settings.AUDIO_OUTPUT_DIR).resolve() / "voices"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=folder, prefix="test_", suffix=suffix, delete=False
    ) as handle:
        shutil.copyfileobj(audio.file, handle)
        sample = Path(handle.name)

    try:
        result = reference_similarity.apply_async(
            args=[profile.reference_audio_path, str(sample)], queue=queue_for("kokoro")
        )
        similarity = result.get(timeout=_SCORE_TIMEOUT_SECONDS)
    except Exception as exc:  # timeout, broker or the worker's own error
        logger.warning("Similarity test of voice %s failed: %s", voice_id, exc)
        raise HTTPException(status_code=503, detail="Speaker scoring is not available") from exc
    finally:
        sample.unlink(missing_ok=True)

    return SimilarityTestResponse(similarity=similarity)


@router.get("/{voice_id}/audio", response_class=FileResponse)
def get_voice_audio(voice_id: uuid.UUID, db: Session = Depends(get_db)) -> FileResponse:
    """Return the reference audio file for a voice profile."""
    profile = db.query(VoiceProfile).filter(VoiceProfile.id == voice_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")

    ref_path = Path(profile.reference_audio_path)
    if not ref_path.exists():
        raise HTTPException(status_code=404, detail="Reference audio file not found on disk")

    ext = ref_path.suffix.lower()
    media_types = {
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".flac": "audio/flac",
        ".ogg": "audio/ogg",
        ".m4a": "audio/mp4",
    }
    media_type = media_types.get(ext, "audio/wav")

    return FileResponse(
        path=str(ref_path),
        media_type=media_type,
        filename=f"voice_{voice_id}{ext}",
    )


@router.delete("/{voice_id}", status_code=204)
def delete_voice_profile(voice_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    """Delete a voice profile and its associated files."""
    profile = db.query(VoiceProfile).filter(VoiceProfile.id == voice_id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")

    # Delete files
    for path_attr in ("reference_audio_path", "embedding_path"):
        path_str = getattr(profile, path_attr, None)
        if path_str:
            Path(path_str).unlink(missing_ok=True)

    for path in voice_library.clip_paths(profile):
        path.unlink(missing_ok=True)

    # Finished jobs stay in the history; they only lose the link to the profile.
    db.query(TTSJob).filter(TTSJob.voice_profile_id == profile.id).update(
        {TTSJob.voice_profile_id: None}
    )
    db.delete(profile)
    db.commit()
