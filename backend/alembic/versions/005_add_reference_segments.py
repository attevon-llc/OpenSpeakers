"""Add timestamped transcript segments to voice_profiles.

Revision ID: 005_reference_segments
Revises: 004_job_similarity
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "005_reference_segments"
down_revision: str | None = "004_job_similarity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("voice_profiles", sa.Column("reference_segments", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("voice_profiles", "reference_segments")
