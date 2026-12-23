"""Saving a voice stores its speech length and asks the scoring worker for its voiceprint; deleting
it takes the voiceprint along."""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.registry import SCORING_QUEUE
from app.db import embeddings
from app.db.models import VoiceEmbedding, VoiceProfile
from app.eval.similarity import ENCODER
from tests.sqlite_app import SqliteApp
from tests.test_voice_extras import _finished_job, _save
from tests.test_voice_library import _clone


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


def _profile(api: SqliteApp, voice_id: str) -> VoiceProfile:
    with api.sessions() as db:
        profile = db.get(VoiceProfile, uuid.UUID(voice_id))
        assert profile is not None
        db.expunge(profile)
        return profile


def test_an_upload_stores_its_speech_length_and_asks_for_a_voiceprint(api: SqliteApp) -> None:
    voice = _clone(api, seconds=4.0)
    assert ("embed_voice", [voice["id"]], SCORING_QUEUE) in api.sent
    assert _profile(api, voice["id"]).reference_speech_seconds == pytest.approx(4.0, abs=0.1)


def test_a_saved_result_stores_its_speech_length_and_asks_for_a_voiceprint(
    api: SqliteApp,
) -> None:
    response = _save(api, _finished_job(api))
    assert response.status_code == 201, response.text
    voice_id = response.json()["id"]
    assert ("embed_voice", [voice_id], SCORING_QUEUE) in api.sent
    assert _profile(api, voice_id).reference_speech_seconds == pytest.approx(2.0, abs=0.1)


def test_deleting_a_voice_deletes_its_voiceprint(api: SqliteApp) -> None:
    voice = _clone(api)
    with api.sessions() as db:
        embeddings.put_voice(db, uuid.UUID(voice["id"]), ENCODER, np.full(192, 1 / np.sqrt(192)))
        db.commit()
    assert api.client.delete(f"/api/voices/{voice['id']}").status_code == 204
    with api.sessions() as db:
        assert db.scalar(select(func.count()).select_from(VoiceEmbedding)) == 0
