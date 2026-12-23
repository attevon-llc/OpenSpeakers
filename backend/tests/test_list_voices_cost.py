"""The voice list reads each clip's stored speech length instead of decoding the clip (DB6)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.db.models import VoiceProfile
from app.models import _ref_audio
from app.services import voices
from tests.sqlite_app import SqliteApp
from tests.test_voice_fit import _wav


class Spy:
    def __init__(self) -> None:
        self.calls = 0
        self.real = _ref_audio.prepare_reference

    def __call__(self, *args: object, **kwargs: object) -> object:
        self.calls += 1
        return self.real(*args, **kwargs)


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> Spy:
    voices._too_short.cache_clear()  # a cold backend
    spy = Spy()
    monkeypatch.setattr(_ref_audio, "prepare_reference", spy)
    return spy


def _voice(api: SqliteApp, tmp_path: Path, clip_seconds: float, stored: float | None) -> str:
    path = tmp_path / f"{uuid.uuid4().hex}.wav"
    path.write_bytes(_wav(clip_seconds))
    voice_id = uuid.uuid4()
    profile = VoiceProfile(
        id=voice_id,
        name="Ada",
        model_id="chatterbox",
        reference_audio_path=str(path),
        reference_text="This is Ada.",
        reference_text_status="manual",
        reference_speech_seconds=stored,
    )
    with api.sessions() as db:
        db.add(profile)
        db.commit()
    return str(voice_id)


def test_a_cold_list_decodes_no_clip_when_every_length_is_stored(
    api: SqliteApp, tmp_path: Path, spy: Spy
) -> None:
    for _ in range(3):
        _voice(api, tmp_path, 6.0, stored=6.0)
    response = api.client.get("/api/voices")
    assert response.status_code == 200 and response.json()["total"] == 3
    assert spy.calls == 0


def test_a_voice_without_a_stored_length_is_still_measured(
    api: SqliteApp, tmp_path: Path, spy: Spy
) -> None:
    voice_id = _voice(api, tmp_path, 2.0, stored=None)
    voice = api.client.get(f"/api/voices/{voice_id}").json()
    assert spy.calls > 0
    assert "3 s" in voice["unfit"]["vibevoice-1.5b"]
    with api.sessions() as db:
        profile = db.get(VoiceProfile, uuid.UUID(voice_id))
        assert profile is not None and profile.reference_speech_seconds is None, (
            "a GET never writes"
        )


@pytest.mark.parametrize(("stored", "fits"), [(3.0, True), (2.99, False)])
def test_the_stored_length_decides_at_the_minimum(
    api: SqliteApp, tmp_path: Path, spy: Spy, stored: float, fits: bool
) -> None:
    """vibevoice-1.5b needs 3 s; exactly 3.0 s passes, as prepare_reference's own check does."""
    voice_id = _voice(api, tmp_path, 6.0, stored=stored)
    voice = api.client.get(f"/api/voices/{voice_id}").json()
    assert ("vibevoice-1.5b" in voice["works_with"]) is fits
    assert spy.calls == 0


def test_speech_seconds_matches_what_the_minimum_check_measures(tmp_path: Path) -> None:
    path = tmp_path / "clip.wav"
    path.write_bytes(_wav(4.0))
    audio, sample_rate = _ref_audio.prepare_reference(str(path), 24000, min_seconds=0)
    assert voices.speech_seconds(str(path)) == len(audio) / sample_rate
