"""Saved voice profiles."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.db.models import VoiceProfile


def as_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def find_profile(db: Session, voice: str) -> VoiceProfile | None:
    """A profile by id, or by name (the newest of equal names)."""
    profile_id = as_uuid(voice)
    if profile_id:
        return db.get(VoiceProfile, profile_id)
    return (
        db.query(VoiceProfile)
        .filter(VoiceProfile.name == voice)
        .order_by(VoiceProfile.created_at.desc())
        .first()
    )
