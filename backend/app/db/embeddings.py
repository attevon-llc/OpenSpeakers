"""Voiceprints: the SQL of voice_embeddings and job_embeddings (migration 008).

pgvector's SQLAlchemy type (https://github.com/pgvector/pgvector-python, SQLAlchemy section) takes a
numpy array or a list and reads back a list, which ``_array`` turns into float32. Callers commit:
one transaction per unit of work.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import JobEmbedding, VoiceEmbedding, VoiceProfile


@dataclass(frozen=True)
class Match:
    voice_id: uuid.UUID
    name: str
    similarity: float  # 1 - cosine distance


def _array(value: Sequence[float]) -> np.ndarray:
    return np.asarray(value, dtype=np.float32)


def get_voice(db: Session, voice_id: uuid.UUID, encoder: str) -> np.ndarray | None:
    """voice_embeddings_voice_profile_id_encoder_key: the voice's voiceprint, or None."""
    value = db.scalar(
        select(VoiceEmbedding.embedding).where(
            VoiceEmbedding.voice_profile_id == voice_id, VoiceEmbedding.encoder == encoder
        )
    )
    return None if value is None else _array(value)


def put_voice(db: Session, voice_id: uuid.UUID, encoder: str, embedding: np.ndarray) -> None:
    """Insert, or replace on voice_embeddings_voice_profile_id_encoder_key."""
    statement = insert(VoiceEmbedding).values(
        voice_profile_id=voice_id, encoder=encoder, embedding=embedding
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[VoiceEmbedding.voice_profile_id, VoiceEmbedding.encoder],
            set_={"embedding": statement.excluded.embedding},
        )
    )


def put_job(db: Session, job_id: uuid.UUID, encoder: str, embedding: np.ndarray) -> None:
    """Insert, or replace on job_embeddings_job_id_encoder_key."""
    statement = insert(JobEmbedding).values(job_id=job_id, encoder=encoder, embedding=embedding)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[JobEmbedding.job_id, JobEmbedding.encoder],
            set_={"embedding": statement.excluded.embedding},
        )
    )


def voices_without_voiceprint(db: Session, encoder: str) -> list[VoiceProfile]:
    """Voices with no row for ``encoder``: an anti-join on voice_embeddings_voice_profile_id_encoder_key.

    Reads the whole voice list once (the backfill at worker start), never per voice.
    """
    has_row = exists().where(
        VoiceEmbedding.voice_profile_id == VoiceProfile.id, VoiceEmbedding.encoder == encoder
    )
    return list(db.scalars(select(VoiceProfile).where(~has_row)))


def nearest_voices(
    db: Session, embedding: np.ndarray, encoder: str, limit: int, exclude_id: uuid.UUID
) -> list[Match]:
    """ix_voice_embeddings_embedding (vchordrq): the closest other voices by cosine distance."""
    distance = VoiceEmbedding.embedding.cosine_distance(embedding)
    rows = db.execute(
        select(VoiceEmbedding.voice_profile_id, VoiceProfile.name, distance.label("distance"))
        .join(VoiceProfile, VoiceProfile.id == VoiceEmbedding.voice_profile_id)
        .where(VoiceEmbedding.encoder == encoder, VoiceEmbedding.voice_profile_id != exclude_id)
        .order_by(distance)
        .limit(limit)
    )
    return [Match(voice_id, name, 1.0 - float(d)) for voice_id, name, d in rows]
