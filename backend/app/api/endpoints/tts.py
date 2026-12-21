"""TTS generation endpoints."""

from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.celery import celery_app
from app.core.config import settings
from app.core.database import get_db
from app.core.registry import ModelSpec, get_registry
from app.db.models import JobStatus, TTSJob
from app.schemas.tts import (
    BatchGenerateRequest,
    BatchGenerateResponse,
    BatchStatusResponse,
    GenerateRequest,
    GenerateResponse,
    JobDeleteRequest,
    JobListResponse,
    JobResponse,
    ScriptRequest,
)
from app.services.audio_jobs import create_audio_job
from app.services.events import publish_progress
from app.services.jobs import delete_finished_jobs, move_job
from app.services.speech import new_job, resolve_voice, script_job, submit

router = APIRouter(prefix="/tts", tags=["tts"])


def _spec_or_404(model_id: str) -> ModelSpec:
    spec = get_registry().get(model_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown model_id: {model_id}")
    return spec


@router.post("/generate", response_model=GenerateResponse, status_code=202)
def create_tts_job(request: GenerateRequest, db: Session = Depends(get_db)) -> GenerateResponse:
    """Submit a TTS generation request.

    Returns immediately with a job_id. Poll /tts/jobs/{job_id} for status.
    """
    spec = _spec_or_404(request.model_id)
    parameters = {
        "speed": request.speed,
        "pitch": request.pitch,
        "language": request.language,
        "output_format": request.output_format,
        "extra": request.extra,
        "keep_alive": request.keep_alive,
    }
    ref_text = request.extra.get("ref_text")
    voice_id, profile = resolve_voice(db, spec, request.voice_id, ref_text)
    job = new_job(spec, request.text, voice_id, profile, parameters)
    submit(db, [job])
    return GenerateResponse(job_id=job.id, status=JobStatus.PENDING)


@router.post("/script", response_model=GenerateResponse, status_code=202)
def create_script_job(request: ScriptRequest, db: Session = Depends(get_db)) -> GenerateResponse:
    """Submit long-form or multi-speaker speech: one job, one audio file."""
    spec = _spec_or_404(request.model_id)
    parameters = request.model_dump(
        include={"speed", "pitch", "language", "output_format", "extra", "keep_alive"}
    )
    job = script_job(
        db,
        spec,
        [speaker.voice_id for speaker in request.speakers],
        [(turn.speaker, turn.text) for turn in request.turns],
        parameters,
    )
    submit(db, [job])
    return GenerateResponse(job_id=job.id, status=JobStatus.PENDING)


@router.post("/convert", response_model=GenerateResponse, status_code=202)
def convert_voice(
    file: UploadFile = File(..., description="Recording to convert, at most 30 s"),
    model_id: str = Form(..., description="A model with the voice_conversion capability"),
    voice_id: str = Form(..., max_length=128, description="Saved voice id or name"),
    speed: float = Form(1.0, ge=0.5, le=2.0),
    db: Session = Depends(get_db),
) -> GenerateResponse:
    """Say an uploaded recording in a saved voice."""
    spec = _spec_or_404(model_id)
    if not spec.supports_conversion:
        raise HTTPException(400, detail=f"Model {spec.id} cannot convert voices")
    voice = resolve_voice(db, spec, voice_id)
    if voice[1] is None:
        raise HTTPException(404, detail="Voice profile not found")
    text = f"Voice conversion of {Path(file.filename or 'a recording').name}"
    parameters = {"task": "convert", "speed": speed}
    job_id = create_audio_job(db, spec, file, text, voice, parameters)
    return GenerateResponse(job_id=job_id, status=JobStatus.PENDING)


@router.post("/edit", response_model=GenerateResponse, status_code=202)
def edit_speech(
    file: UploadFile = File(..., description="Recording to edit, at most 30 s"),
    model_id: str = Form(..., description="A model with the speech_editing capability"),
    text: str = Form(..., min_length=1, max_length=1000, description="The whole edited transcript"),
    start: float = Form(..., ge=0, description="Start of the replaced part, seconds"),
    end: float = Form(..., gt=0, description="End of the replaced part, seconds"),
    duration: float | None = Form(
        None, gt=0, le=30, description="Seconds for the new words; default: as long as before"
    ),
    db: Session = Depends(get_db),
) -> GenerateResponse:
    """Replace some words of a recording, in the same voice."""
    spec = _spec_or_404(model_id)
    if not spec.supports_editing:
        raise HTTPException(400, detail=f"Model {spec.id} cannot edit speech")
    if end <= start:
        raise HTTPException(400, detail="end must be after start")
    parameters = {"task": "edit", "span": [start, end], "duration": duration or end - start}
    job_id = create_audio_job(db, spec, file, text, (None, None), parameters)
    return GenerateResponse(job_id=job_id, status=JobStatus.PENDING)


@router.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db)) -> JobResponse:
    """Get the status and result of a TTS job."""
    job = db.query(TTSJob).filter(TTSJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobResponse.model_validate(job)


@router.get("/jobs/{job_id}/audio", response_class=FileResponse)
def get_job_audio(job_id: uuid.UUID, db: Session = Depends(get_db)):
    """Download the generated audio file for a completed job."""
    job = db.query(TTSJob).filter(TTSJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != JobStatus.COMPLETE:
        raise HTTPException(status_code=409, detail=f"Job is {job.status.value}, not complete")
    if not job.output_path or not Path(job.output_path).exists():
        raise HTTPException(status_code=404, detail="Audio file not found")

    ext = Path(job.output_path).suffix.lower()
    media_types = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".ogg": "audio/ogg"}
    media_type = media_types.get(ext, "audio/wav")
    filename = f"tts_{job_id}{ext}"

    return FileResponse(
        path=job.output_path,
        media_type=media_type,
        filename=filename,
    )


@router.get("/jobs", response_model=JobListResponse)
def list_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    model_id: str | None = Query(None),
    status: JobStatus | None = Query(None),
    search: str | None = Query(None),
    db: Session = Depends(get_db),
) -> JobListResponse:
    """List recent TTS jobs, newest first."""
    q = db.query(TTSJob)
    if model_id:
        q = q.filter(TTSJob.model_id == model_id)
    if status:
        q = q.filter(TTSJob.status == status)
    if search:
        q = q.filter(TTSJob.text.ilike(f"%{search}%"))

    total = q.count()
    jobs = (
        q.order_by(TTSJob.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    )

    return JobListResponse(
        jobs=[JobResponse.model_validate(j) for j in jobs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.delete("/jobs/{job_id}", status_code=204)
def cancel_job(job_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    """Cancel a pending or running TTS job."""
    job = db.get(TTSJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    task_id = job.celery_task_id
    if not move_job(db, job_id, JobStatus.CANCELLED):
        raise HTTPException(
            status_code=409, detail=f"Cannot cancel job with status: {job.status.value}"
        )
    # A queued task is dropped; a running one finishes and its audio is discarded.
    if task_id:
        celery_app.control.revoke(task_id)
    publish_progress(str(job_id), {"type": "error", "message": "Job cancelled"})


@router.post("/jobs/delete", status_code=204)
def delete_jobs(request: JobDeleteRequest, db: Session = Depends(get_db)) -> None:
    """Delete finished jobs and their audio. Unfinished jobs are skipped."""
    delete_finished_jobs(db, request.ids)


@router.post("/batch", response_model=BatchGenerateResponse, status_code=202)
def batch_generate(
    request: BatchGenerateRequest, db: Session = Depends(get_db)
) -> BatchGenerateResponse:
    """Submit multiple TTS lines as a batch."""
    spec = _spec_or_404(request.model_id)
    ref_text = request.extra.get("ref_text")
    voice_id, profile = resolve_voice(db, spec, request.voice_id, ref_text)
    parameters = {
        "speed": request.speed,
        "language": request.language,
        "output_format": request.output_format,
        "extra": request.extra,
    }
    batch_id = uuid.uuid4()
    jobs = [
        new_job(spec, line.strip(), voice_id, profile, parameters, batch_id)
        for line in request.lines
        if line.strip()
    ]
    submit(db, jobs)
    return BatchGenerateResponse(batch_id=batch_id, job_ids=[j.id for j in jobs], total=len(jobs))


@router.get("/batches/{batch_id}", response_model=BatchStatusResponse)
def get_batch(
    batch_id: uuid.UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> BatchStatusResponse:
    """Get the status of all jobs in a batch.

    Returns ``status_counts`` (always the full aggregate across the batch) plus a
    paginated ``jobs`` list. Default page size of 100 matches the batch submission
    cap, so a single call is sufficient for ordinary use.
    """
    # Aggregate counts in the DB — avoids loading every row just to count statuses.
    rows = (
        db.query(TTSJob.status, func.count(TTSJob.id))
        .filter(TTSJob.batch_id == batch_id)
        .group_by(TTSJob.status)
        .all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Batch not found")

    status_counts: dict[str, int] = {status.value: count for status, count in rows}
    total = sum(status_counts.values())

    # Paginate the jobs list — ordered by created_at so the first page is
    # deterministic (the submission order).
    offset = (page - 1) * page_size
    jobs = (
        db.query(TTSJob)
        .filter(TTSJob.batch_id == batch_id)
        .order_by(TTSJob.created_at.asc())
        .offset(offset)
        .limit(page_size)
        .all()
    )

    return BatchStatusResponse(
        batch_id=batch_id,
        total=total,
        status_counts=status_counts,
        jobs=[JobResponse.model_validate(j) for j in jobs],
    )


@router.get("/batches/{batch_id}/zip", response_class=StreamingResponse)
def get_batch_zip(batch_id: uuid.UUID, db: Session = Depends(get_db)) -> StreamingResponse:
    """Download a ZIP archive of all completed audio files in a batch."""
    jobs = (
        db.query(TTSJob)
        .filter(TTSJob.batch_id == batch_id, TTSJob.status == JobStatus.COMPLETE)
        .all()
    )
    if not jobs:
        raise HTTPException(status_code=404, detail="No completed jobs found in batch")

    # Only include files that live under the configured audio output dir — defence in
    # depth against any future code path that sets output_path from untrusted input.
    audio_root = Path(settings.AUDIO_OUTPUT_DIR).resolve()

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, job in enumerate(jobs, 1):
            if not job.output_path:
                continue
            output_path = Path(job.output_path).resolve()
            try:
                output_path.relative_to(audio_root)
            except ValueError:
                continue  # path escapes the audio dir — skip
            if not output_path.exists():
                continue
            zf.write(output_path, arcname=f"{i:03d}_{job.id}{output_path.suffix}")
    zip_buf.seek(0)

    return StreamingResponse(
        zip_buf,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=batch_{batch_id}.zip"},
    )
