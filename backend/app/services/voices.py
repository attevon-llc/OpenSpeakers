"""Saved voice profiles."""

from __future__ import annotations

import uuid
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.registry import ModelSpec, get_registry
from app.db.models import VoiceProfile
from app.models import _ref_audio


@lru_cache(maxsize=1024)
def _too_short(path: str, _mtime: float, minimum: float) -> str | None:
    """Why the clip is below ``minimum``, measured as the worker will prepare it."""
    try:
        _ref_audio.prepare_reference(path, 24000, min_seconds=minimum)
    except _ref_audio.ReferenceAudioError as exc:
        return str(exc)
    return None


def short_reference(path: str, minimum: float) -> str | None:
    file = Path(path)
    return _too_short(path, file.stat().st_mtime if file.is_file() else 0.0, minimum)


def speech_seconds(path: str) -> float:
    """Seconds of speech in the clip after the preparation the models get (24 kHz, silence trimmed)."""
    audio, sample_rate = _ref_audio.prepare_reference(path, 24000, min_seconds=0)
    return len(audio) / sample_rate


def measure_speech(profile: VoiceProfile) -> None:
    """Store the clip's speech length on a new voice; an undecodable clip leaves it unmeasured."""
    try:
        profile.reference_speech_seconds = speech_seconds(profile.reference_audio_path)
    except _ref_audio.ReferenceAudioError:
        profile.reference_speech_seconds = None


def _too_little_speech(profile: VoiceProfile, minimum: float) -> bool:
    """The stored length when it was measured; else the clip is decoded once (cached), never stored."""
    if profile.reference_speech_seconds is not None:
        return profile.reference_speech_seconds < minimum
    return short_reference(profile.reference_audio_path, minimum) is not None


def unfit_reason(spec: ModelSpec, profile: VoiceProfile, ref_text: str | None = None) -> str | None:
    """Why the model cannot speak in this saved voice; None when it can.

    A voice belongs to no model: its clip and transcript serve every cloning model. A transcript
    still being detected counts, because the worker waits for it.
    """
    if not spec.supports_cloning:
        return "cannot use a cloned voice"
    pending = profile.reference_text_status == "pending" and settings.AUTO_TRANSCRIBE_REFERENCES
    if spec.load_class().requires_transcript and not (
        ref_text or profile.reference_text or pending
    ):
        return "needs a transcript of the reference clip"
    minimum = spec.reference_min_seconds
    if minimum is not None and _too_little_speech(profile, minimum):
        return f"needs at least {minimum:g} s of speech in the reference clip"
    return None


def model_fit(profile: VoiceProfile) -> tuple[list[str], dict[str, str]]:
    """(cloning models that can use the voice, why each other cloning model cannot)."""
    reasons = {
        spec.id: unfit_reason(spec, profile)
        for spec in get_registry().values()
        if spec.supports_cloning
    }
    works = [model for model, reason in reasons.items() if reason is None]
    return works, {model: reason for model, reason in reasons.items() if reason}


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
