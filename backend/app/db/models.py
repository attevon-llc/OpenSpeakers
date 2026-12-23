"""SQLAlchemy ORM models for OpenSpeakers."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

# ECAPA-TDNN voiceprints (app.eval.similarity). Another encoder with another size needs its own column.
VOICEPRINT_DIM = 192


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TTSJob(Base):
    """A single TTS generation request."""

    __tablename__ = "tts_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Indexed for the voice list's similarity aggregate and the unlink on voice delete.
    voice_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("voice_profiles.id"), nullable=True, index=True
    )
    # Voice ID string (built-in voice slug or None)
    voice_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    parameters: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[JobStatus] = mapped_column(
        Enum(
            JobStatus,
            name="jobstatus",
            create_constraint=True,
            create_type=False,
            values_callable=lambda obj: [e.value for e in obj],
        ),
        default=JobStatus.PENDING,
        nullable=False,
        index=True,
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    processing_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Cosine similarity in [-1, 1] between the cloned voice's reference audio
    # and the generated output. Populated asynchronously after generation by
    # the eval task; NULL for non-cloning jobs and legacy rows.
    speaker_similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    voice_profile: Mapped[VoiceProfile | None] = relationship(
        "VoiceProfile", back_populates="jobs", lazy="select"
    )

    # The job history, newest first (GET /api/tts/jobs).
    __table_args__ = (Index("ix_tts_jobs_created_at_id", created_at.desc(), id.desc()),)


class VoiceProfile(Base):
    """A saved cloned voice that can be reused across TTS jobs."""

    __tablename__ = "voice_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    reference_audio_path: Mapped[str] = mapped_column(String(512), nullable=False)
    embedding_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Model-specific extra info (embedding file paths, etc.)
    extra_info: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False, server_default="[]")
    # Reference transcript pipeline: ``reference_text`` is auto-populated by
    # faster-whisper on upload (or supplied by the user as a manual override).
    # ``reference_text_status`` surfaces ASR state to the UI:
    # ``pending`` (queued/running), ``ready`` (auto-detected), ``failed``
    # (ASR errored — UI prompts manual entry), ``manual`` (user typed/edited).
    reference_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    reference_text_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    reference_language: Mapped[str | None] = mapped_column(String(8), nullable=True)
    # Timestamped transcript of the reference clip (see app.asr.whisper.Transcript).
    reference_segments: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Further clips of the same voice: [{"id", "path", "reference_text"}].
    extra_references: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Speech in the reference clip after the 24 kHz preparation (services.voices.speech_seconds), so a
    # model's minimum is checked without decoding the clip; NULL until measured.
    reference_speech_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    jobs: Mapped[list[TTSJob]] = relationship(
        "TTSJob", back_populates="voice_profile", lazy="select"
    )


class ModelSetting(Base):
    """What the UI changed for one model, or for all of them (``model_id`` "*")."""

    __tablename__ = "model_settings"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), Identity(always=True), primary_key=True
    )
    model_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    gpu: Mapped[int | None] = mapped_column(Integer, nullable=True)  # host index
    enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    keep_loaded: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    idle_unload_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_cap_gb: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class VoiceEmbedding(Base):
    """A saved voice's voiceprint, one per encoder; the library is searched by it ("Sounds like")."""

    __tablename__ = "voice_embeddings"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), Identity(always=True), primary_key=True
    )
    voice_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("voice_profiles.id", ondelete="CASCADE"), nullable=False
    )
    # Which model made the vector (app.eval.similarity.ENCODER).
    encoder: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(VOICEPRINT_DIM), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        # embeddings.get_voice and the upsert; also serves the foreign key.
        UniqueConstraint("voice_profile_id", "encoder"),
        # embeddings.nearest_voices: ORDER BY embedding <=> :q LIMIT :k. Default vchordrq options
        # (one list), the documented choice under 100,000 rows.
        Index(
            "ix_voice_embeddings_embedding",
            "embedding",
            postgresql_using="vchordrq",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class JobEmbedding(Base):
    """The voiceprint of a cloned job's output, kept with its score."""

    __tablename__ = "job_embeddings"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), Identity(always=True), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tts_jobs.id", ondelete="CASCADE"), nullable=False
    )
    encoder: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(VOICEPRINT_DIM), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # embeddings.put_job's upsert; also serves the foreign key. No vector index: no query needs one.
    __table_args__ = (UniqueConstraint("job_id", "encoder"),)
