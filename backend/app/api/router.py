from __future__ import annotations

from fastapi import APIRouter

from app.api.endpoints import models, settings, transcriptions, tts, voice_matches, voices

api_router = APIRouter(prefix="/api")

api_router.include_router(tts.router)
api_router.include_router(models.router)
api_router.include_router(settings.router)
api_router.include_router(voices.router)
api_router.include_router(voice_matches.router)
api_router.include_router(transcriptions.router)
