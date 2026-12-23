"""Celery tasks for objective evaluation metrics (Phase 5).

``compute_similarity`` runs ECAPA-TDNN on the reference and generated audio of a completed
cloned-voice TTS job and writes the cosine similarity (a float in [-1, 1]) to
``TTSJob.speaker_similarity``. Both voiceprints are kept in the database (app.db.embeddings): the
voice's is computed once and read back for every later job, the output's is stored with its score.
``embed_voice`` and ``backfill_voiceprints`` give every saved voice its voiceprint, so the library
can be searched by sound ("Sounds like").

The tasks are best-effort: any failure (model download, decode error, missing files) is logged
and the column is left ``None``. They must NEVER block or fail the originating TTS job.

They run on the scoring queue (``tts.kokoro``): the always-on worker-kokoro container is the
designated home for the speechbrain dependency, so we piggyback there to avoid a separate eval
worker.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from app.core.celery import celery_app
from app.db import embeddings
from app.db.models import VOICEPRINT_DIM, TTSJob, VoiceProfile
from app.eval import similarity

if TYPE_CHECKING:  # pragma: no cover — typing only
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

# How far from unit length a voiceprint read from an old .npy file may be and still be imported.
_NORM_TOLERANCE = 1e-3


def _get_db() -> Session:
    """Create a standalone DB session (matches tts_tasks.py pattern)."""
    from app.core.database import SessionLocal

    return SessionLocal()


def _resolve_reference_path(raw_path: str) -> str:
    """Return the path to the cleaned reference audio when available, else raw.

    ``prepare_reference_to_file`` returns a cached, cleaned WAV, so the embedding is computed on
    the same audio the model heard; if it fails we fall back to the raw upload path.
    """
    try:
        from app.models._ref_audio import prepare_reference_to_file

        cleaned = prepare_reference_to_file(raw_path, target_sr=16000, max_seconds=30)
        if cleaned and Path(cleaned).exists():
            return str(cleaned)
    except Exception:
        # Helper missing or raised — best-effort, fall back to raw path.
        logger.debug("prepare_reference_to_file unavailable; using raw reference audio")
    return raw_path


def _npy_voiceprint(path: str) -> np.ndarray | None:
    """The voiceprint an older release cached in a .npy file, if it is a usable one."""
    try:
        vector = np.load(path).astype(np.float32, copy=False)
    except Exception:
        logger.info("voiceprint file %s is unreadable; recomputing", path)
        return None
    if (
        vector.shape != (VOICEPRINT_DIM,)
        or abs(float(np.linalg.norm(vector)) - 1.0) > _NORM_TOLERANCE
    ):
        logger.info(
            "voiceprint file %s has shape %s or is not unit length; recomputing", path, vector.shape
        )
        return None
    return vector


def _fill_voice(voice_id: uuid.UUID) -> bool:
    """Store the voice's voiceprint (and its speech length when unmeasured) if it has none.

    A voiceprint cached in a ``.npy`` file by an older release is imported instead of recomputed,
    and the file is then no longer named by ``embedding_path`` (the file itself stays). Returns
    whether the voice has a voiceprint afterwards.
    """
    from app.services.voices import speech_seconds

    db = _get_db()
    try:
        profile = db.get(VoiceProfile, voice_id)
        if profile is None:
            return False
        has_voiceprint = embeddings.get_voice(db, voice_id, similarity.ENCODER) is not None
        npy = profile.embedding_path if (profile.embedding_path or "").endswith(".npy") else None
        raw_path = profile.reference_audio_path
        measure = profile.reference_speech_seconds is None
        # No transaction stays open across the decoding and the speaker model.
        db.rollback()

        vector = None
        if not has_voiceprint:
            vector = _npy_voiceprint(npy) if npy else None
            if vector is None:
                vector = similarity.speaker_embedding(_resolve_reference_path(raw_path))
        seconds = None
        if measure:
            try:
                seconds = speech_seconds(raw_path)
            except Exception:
                # The voiceprint is still worth keeping; the fit check falls back to decoding.
                logger.info("voice %s: speech length not measured", voice_id, exc_info=True)

        profile = db.get(VoiceProfile, voice_id)
        if profile is None:
            return False
        if vector is not None:
            embeddings.put_voice(db, voice_id, similarity.ENCODER, vector)
        if npy and profile.embedding_path == npy:
            profile.embedding_path = None
        if seconds is not None:
            profile.reference_speech_seconds = seconds
        db.commit()
        return True
    finally:
        db.close()


@celery_app.task(name="eval.embed_voice")
def embed_voice(voice_id: str) -> None:
    """Give a new voice its voiceprint, so "Sounds like" can answer before its first clone."""
    try:
        _fill_voice(uuid.UUID(voice_id))
    except Exception:
        logger.warning("embed_voice: voice %s has no voiceprint", voice_id, exc_info=True)


@celery_app.task(name="eval.backfill_voiceprints")
def backfill_voiceprints() -> int:
    """Give every voice without a voiceprint one; idempotent, sent once at worker start.

    Voices saved before the voiceprint tables (migration 008) have none and no stored speech
    length (migration 009); both are filled here. Returns how many voices were filled.
    """
    db = _get_db()
    try:
        voice_ids = [v.id for v in embeddings.voices_without_voiceprint(db, similarity.ENCODER)]
    finally:
        db.close()
    filled = 0
    for voice_id in voice_ids:
        try:
            filled += _fill_voice(voice_id)
        except Exception:
            logger.warning("backfill_voiceprints: voice %s skipped", voice_id, exc_info=True)
    logger.info("backfill_voiceprints: %d of %d voices filled", filled, len(voice_ids))
    return filled


@celery_app.task(name="eval.reference_similarity")
def reference_similarity(reference_path: str, sample_path: str) -> float:
    """Score an uploaded clip for the API, which has no speaker model of its own."""
    return float(similarity.reference_similarity(reference_path, sample_path))


@celery_app.task(name="eval.compute_similarity")
def compute_similarity(job_id: str) -> None:
    """Compute and persist speaker similarity for a completed cloned-voice job.

    Best-effort: catches all exceptions, logs them, and leaves
    ``TTSJob.speaker_similarity = None`` rather than failing the task.
    """
    db = _get_db()
    try:
        try:
            job_uuid = uuid.UUID(job_id)
        except (TypeError, ValueError):
            logger.warning("compute_similarity: invalid job_id %r", job_id)
            return

        job = db.query(TTSJob).filter(TTSJob.id == job_uuid).first()
        if job is None:
            logger.info("compute_similarity: job %s not found (deleted?)", job_id)
            return

        if job.voice_profile_id is None:
            logger.debug("compute_similarity: job %s has no voice_profile_id; skipping", job_id)
            return

        gen_path = job.output_path
        if not gen_path or not Path(gen_path).exists():
            logger.info(
                "compute_similarity: job %s has no audio_path on disk (%r); skipping",
                job_id,
                gen_path,
            )
            return

        profile = db.query(VoiceProfile).filter(VoiceProfile.id == job.voice_profile_id).first()
        if profile is None:
            logger.info(
                "compute_similarity: voice profile %s missing for job %s",
                job.voice_profile_id,
                job_id,
            )
            return

        if not profile.reference_audio_path or not Path(profile.reference_audio_path).exists():
            logger.info(
                "compute_similarity: reference audio missing for profile %s (path=%r)",
                profile.id,
                profile.reference_audio_path,
            )
            return

        voice_id, raw_path = profile.id, profile.reference_audio_path
        stored = embeddings.get_voice(db, voice_id, similarity.ENCODER)
        # No transaction stays open across the decoding and the speaker model.
        db.rollback()

        try:
            ref_emb = (
                stored
                if stored is not None
                else similarity.speaker_embedding(_resolve_reference_path(raw_path))
            )
        except Exception:
            logger.warning(
                "compute_similarity: reference embedding failed for profile %s",
                voice_id,
                exc_info=True,
            )
            return

        try:
            gen_emb = similarity.speaker_embedding(gen_path)
            score = similarity.cosine_similarity(ref_emb, gen_emb)
        except Exception:
            logger.warning(
                "compute_similarity: generated-audio embedding failed for job %s",
                job_id,
                exc_info=True,
            )
            return

        if stored is None:
            embeddings.put_voice(db, voice_id, similarity.ENCODER, ref_emb)
        embeddings.put_job(db, job_uuid, similarity.ENCODER, gen_emb)
        job = db.get(TTSJob, job_uuid)
        if job is None:
            db.rollback()
            return
        job.speaker_similarity = float(score)
        db.commit()
        logger.info("compute_similarity: job %s score=%.3f", job_id, score)
    except Exception:
        # Outermost guard — never let this task explode and retry forever.
        logger.exception("compute_similarity: unexpected failure for job %s", job_id)
    finally:
        db.close()
