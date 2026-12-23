"""Which saved voices sound like a given one, by their stored voiceprints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.db import embeddings
from app.db.models import VoiceProfile
from app.eval.similarity import ENCODER
from app.schemas.voices import VoiceMatch

router = APIRouter(prefix="/voices", tags=["voices"])


@router.get("/{voice_id}/similar", response_model=list[VoiceMatch])
def similar_voices(
    voice_id: uuid.UUID,
    limit: int = Query(5, ge=1, le=20),
    db: Session = Depends(get_db),
) -> list[VoiceMatch]:
    """The closest other voices, most similar first; 409 until the voice has a voiceprint."""
    if db.get(VoiceProfile, voice_id) is None:
        raise HTTPException(status_code=404, detail="Voice profile not found")
    voiceprint = embeddings.get_voice(db, voice_id, ENCODER)
    if voiceprint is None:
        raise HTTPException(status_code=409, detail="This voice is not scored yet; try again soon")
    return [
        VoiceMatch(voice_id=m.voice_id, name=m.name, similarity=m.similarity)
        for m in embeddings.nearest_voices(db, voiceprint, ENCODER, limit, voice_id)
    ]
