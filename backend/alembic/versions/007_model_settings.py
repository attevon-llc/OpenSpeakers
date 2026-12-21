"""Add model_settings: the settings changed in the UI.

Revision ID: 007_model_settings
Revises: 006_extra_references
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "007_model_settings"
down_revision: str | None = "006_extra_references"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_settings",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        # The unique index serves the lookup by model id.
        sa.Column("model_id", sa.String(64), nullable=False, unique=True),
        sa.Column("gpu", sa.Integer(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=True),
        sa.Column("keep_loaded", sa.Boolean(), nullable=True),
        sa.Column("idle_unload_seconds", sa.Integer(), nullable=True),
        sa.Column("memory_cap_gb", sa.Float(), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("model_settings")
