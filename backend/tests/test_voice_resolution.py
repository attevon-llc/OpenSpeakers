"""/api and /v1 find a voice the same way: built-in in any case, saved, or refused."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.core.config import settings
from app.db.models import TTSJob, VoiceProfile
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


def _jobs(api: SqliteApp) -> list[TTSJob]:
    with api.sessions() as db:
        return db.query(TTSJob).all()


def _generate(api: SqliteApp, model_id: str, voice: str):
    body = {"model_id": model_id, "voice_id": voice, "text": "Hi."}
    return api.client.post("/api/tts/generate", json=body)


@pytest.mark.parametrize(
    ("model_id", "voice", "stored"),
    [
        ("orpheus-3b", "TARA", "tara"),
        ("orpheus-3b", "tara", "tara"),
        ("kokoro", "AF_HEART", "af_heart"),
        ("vibevoice", "EN-CARTER", "en-Carter"),
        ("parler-tts", "A Calm Voice", "A Calm Voice"),  # free text is not a voice name
    ],
)
def test_a_builtin_voice_is_queued_as_the_registry_spells_it(
    api: SqliteApp, model_id: str, voice: str, stored: str
) -> None:
    response = _generate(api, model_id, voice)

    assert response.status_code == 202, response.text
    assert [job.voice_id for job in _jobs(api)] == [stored]


def test_an_unknown_voice_is_still_refused(api: SqliteApp) -> None:
    assert _generate(api, "orpheus-3b", "nobody").status_code == 400
    assert _jobs(api) == []


def test_a_script_speaker_is_queued_as_the_registry_spells_it(api: SqliteApp) -> None:
    body = {
        "model_id": "orpheus-3b",
        "speakers": [{"voice_id": "TARA"}],
        "turns": [{"speaker": 0, "text": "Hi."}],
    }

    assert api.client.post("/api/tts/script", json=body).status_code == 202
    assert _jobs(api)[0].parameters["script"]["speakers"] == ["tara"]


def test_a_saved_voice_wins_over_a_builtin_of_another_case(api: SqliteApp) -> None:
    profile = VoiceProfile(
        id=uuid.uuid4(),
        name="TARA",
        model_id="f5-tts",
        reference_audio_path="/nowhere.wav",
        reference_text="words",
    )
    with api.sessions() as db:
        db.add(profile)
        db.commit()
        profile_id = str(profile.id)

    response = _generate(api, "f5-tts", "TARA")

    assert response.status_code == 202, response.text
    assert [job.voice_id for job in _jobs(api)] == [profile_id]


@pytest.fixture
def no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """/v1 waits for audio that no worker will make here."""
    monkeypatch.setattr(settings, "OPENAI_WAIT_SECONDS", 0)


def _speak(api: SqliteApp, model: str, voice: str):
    body = {"model": model, "input": "Hi.", "voice": voice}
    return api.client.post("/v1/audio/speech", json=body)


@pytest.mark.parametrize(
    ("model", "voice", "stored"),
    [
        ("tts-1-hd", "TARA", "tara"),
        ("tts-1", "AF_HEART", "af_heart"),
        ("parler-tts", "alloy", "default-female"),  # an OpenAI name, not free text
    ],
)
@pytest.mark.usefixtures("no_wait")
def test_v1_finds_voices_as_api_does(api: SqliteApp, model: str, voice: str, stored: str) -> None:
    _speak(api, model, voice)

    assert len(api.sent) == 1
    assert [job.voice_id for job in _jobs(api)] == [stored]


@pytest.mark.parametrize("model", ["parler-tts", "tts-1"])
@pytest.mark.usefixtures("no_wait")
def test_v1_a_voice_id_that_no_longer_exists_is_404(api: SqliteApp, model: str) -> None:
    response = _speak(api, model, str(uuid.uuid4()))

    assert response.status_code == 404, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"
    assert api.sent == []
    assert _jobs(api) == []
