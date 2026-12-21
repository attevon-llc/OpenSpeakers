"""Add further reference clips to voice_profiles.

Revision ID: 006_extra_references
Revises: 005_reference_segments
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "006_extra_references"
down_revision: str | None = "005_reference_segments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("voice_profiles", sa.Column("extra_references", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("voice_profiles", "extra_references")
