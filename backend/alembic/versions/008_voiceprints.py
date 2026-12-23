"""Add voice_embeddings and job_embeddings: ECAPA voiceprints in the database, not .npy files.

Needs the openspeakers PostgreSQL image (docker/postgres): pgvector for the column type and
VectorChord, preloaded, for the vchordrq index.

Revision ID: 008_voiceprints
Revises: 007_model_settings
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "008_voiceprints"
down_revision: str | None = "007_model_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen here: a revision never imports the models (app.db.models.VOICEPRINT_DIM).
DIM = 192


class Vector(sa.types.UserDefinedType):
    """pgvector's ``vector(n)``, local to this revision (the pattern of OpenAudio's baseline)."""

    cache_ok = True

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def get_col_spec(self, **_kw: object) -> str:
        return f"vector({self.dim})"


def _voiceprint_table(name: str, owner: str, owner_table: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column(owner, sa.UUID(), nullable=False),
        sa.Column("encoder", sa.String(64), nullable=False),
        sa.Column("embedding", Vector(DIM), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"{name}_pkey")),
        sa.ForeignKeyConstraint(
            [owner], [f"{owner_table}.id"], name=op.f(f"{name}_{owner}_fkey"), ondelete="CASCADE"
        ),
        # The lookup and upsert by (owner, encoder); its leading column also serves the foreign key.
        sa.UniqueConstraint(owner, "encoder", name=op.f(f"{name}_{owner}_encoder_key")),
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS vchord")
    _voiceprint_table("voice_embeddings", "voice_profile_id", "voice_profiles")
    _voiceprint_table("job_embeddings", "job_id", "tts_jobs")
    # embeddings.nearest_voices ("Sounds like"): ORDER BY embedding <=> :q LIMIT :k. Default vchordrq
    # options (one list), the documented choice under 100,000 rows.
    op.create_index(
        op.f("ix_voice_embeddings_embedding"),
        "voice_embeddings",
        ["embedding"],
        postgresql_using="vchordrq",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    # The extensions stay: other databases on the server, or a later upgrade, may use them.
    op.drop_table("job_embeddings")
    op.drop_table("voice_embeddings")
