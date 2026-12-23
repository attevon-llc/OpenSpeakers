"""Store the reference clip's speech length; index the job history order and the job-to-voice link.

Plain CREATE INDEX: the tables are small and the backend, the only writer, is stopped while it
migrates.

Revision ID: 009_speech_length_job_indexes
Revises: 008_voiceprints
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "009_speech_length_job_indexes"
down_revision: str | None = "008_voiceprints"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Filled at create and by the eval.backfill_voiceprints task; NULL means not measured yet.
    op.add_column(
        "voice_profiles", sa.Column("reference_speech_seconds", sa.Float(), nullable=True)
    )
    # GET /api/tts/jobs: ORDER BY created_at DESC, newest page first.
    op.create_index(
        op.f("ix_tts_jobs_created_at_id"),
        "tts_jobs",
        [sa.text("created_at DESC"), sa.text("id DESC")],
    )
    # The voice list's similarity aggregate (WHERE voice_profile_id IN ...) and the unlink of a
    # deleted voice's jobs (UPDATE ... WHERE voice_profile_id = :id).
    op.create_index(op.f("ix_tts_jobs_voice_profile_id"), "tts_jobs", ["voice_profile_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_tts_jobs_voice_profile_id"), table_name="tts_jobs")
    op.drop_index(op.f("ix_tts_jobs_created_at_id"), table_name="tts_jobs")
    op.drop_column("voice_profiles", "reference_speech_seconds")
