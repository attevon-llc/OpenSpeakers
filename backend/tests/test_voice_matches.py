"""GET /api/voices/{id}/similar over the SQLite app; nearest_voices is faked (no <=> in SQLite).

The query itself, ordering included, is tested on PostgreSQL in test_voiceprint_repository.py and
its plan in test_query_plans.py.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import pytest

from app.db import embeddings
from app.db.embeddings import Match
from app.db.models import VoiceProfile
from app.eval.similarity import ENCODER
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


def _voice(api: SqliteApp, name: str, voiceprint: bool = True) -> uuid.UUID:
    voice_id = uuid.uuid4()
    with api.sessions() as db:
        db.add(VoiceProfile(id=voice_id, name=name, model_id="f5-tts", reference_audio_path="/x"))
        db.commit()
        if voiceprint:
            embeddings.put_voice(db, voice_id, ENCODER, np.full(192, 1 / np.sqrt(192)))
            db.commit()
    return voice_id


def test_matches_come_back_most_similar_first_without_the_voice_itself(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    me, near, far = _voice(api, "me"), _voice(api, "near"), _voice(api, "far")
    asked: dict = {}

    def nearest(
        _db: object, embedding: np.ndarray, encoder: str, limit: int, exclude_id: uuid.UUID
    ) -> list[Match]:
        asked.update(encoder=encoder, limit=limit, exclude_id=exclude_id, dim=len(embedding))
        return [Match(near, "near", 0.91), Match(far, "far", 0.12)]

    monkeypatch.setattr(embeddings, "nearest_voices", nearest)
    response = api.client.get(f"/api/voices/{me}/similar", params={"limit": 3})
    assert response.status_code == 200, response.text
    assert response.json() == [
        {"voice_id": str(near), "name": "near", "similarity": 0.91},
        {"voice_id": str(far), "name": "far", "similarity": 0.12},
    ]
    assert asked == {"encoder": ENCODER, "limit": 3, "exclude_id": me, "dim": 192}


def test_an_unknown_voice_is_404(api: SqliteApp) -> None:
    assert api.client.get(f"/api/voices/{uuid.uuid4()}/similar").status_code == 404


def test_a_voice_without_a_voiceprint_is_409(api: SqliteApp) -> None:
    response = api.client.get(f"/api/voices/{_voice(api, 'new', voiceprint=False)}/similar")
    assert response.status_code == 409
    assert "not scored yet" in response.json()["detail"]


@pytest.mark.parametrize("limit", [0, 21])
def test_the_limit_is_bounded(api: SqliteApp, limit: int) -> None:
    response = api.client.get(f"/api/voices/{_voice(api, 'me')}/similar", params={"limit": limit})
    assert response.status_code == 422


def test_the_voice_list_is_unchanged(api: SqliteApp) -> None:
    _voice(api, "me")
    voices = api.client.get("/api/voices").json()["voices"]
    assert [v["name"] for v in voices] == ["me"]
    assert "similar" not in voices[0]
