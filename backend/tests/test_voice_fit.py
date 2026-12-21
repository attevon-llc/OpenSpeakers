"""A saved voice works with every cloning model it fits, and never turns into a default voice."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.core.config import settings
from app.db.models import TTSJob, VoiceProfile
from app.models import _ref_audio
from app.models.base import GenerateRequest
from app.models.chatterbox import ChatterboxModel
from app.models.qwen3_tts import Qwen3TTSModel
from app.tasks import tts_tasks
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


def _wav(seconds: float, level: float = 0.2) -> bytes:
    t = np.arange(int(16000 * seconds)) / 16000
    buffer = io.BytesIO()
    sf.write(buffer, (level * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 16000, format="WAV")
    return buffer.getvalue()


def _voice(api: SqliteApp, tmp_path: Path, seconds: float = 6.0, **fields) -> str:
    path = tmp_path / f"{uuid.uuid4().hex}.wav"
    path.write_bytes(_wav(seconds))
    values = {
        "name": "Ada",
        "model_id": "chatterbox",
        "reference_audio_path": str(path),
        "reference_text": "This is Ada.",
        "reference_text_status": "manual",
    } | fields
    profile = VoiceProfile(id=uuid.uuid4(), **values)
    with api.sessions() as db:
        db.add(profile)
        db.commit()
        return str(profile.id)


NO_TRANSCRIPT = {"reference_text": None, "reference_text_status": "failed"}


def _generate(api: SqliteApp, model_id: str, voice: str, **body):
    body = {"model_id": model_id, "text": "Hello.", "voice_id": voice, **body}
    return api.client.post("/api/tts/generate", json=body)


def test_a_voice_lists_the_models_it_works_with(api: SqliteApp, tmp_path: Path) -> None:
    voice = api.client.get(f"/api/voices/{_voice(api, tmp_path)}").json()
    assert {"f5-tts", "chatterbox", "dia-1b", "fish-speech-s2", "vibevoice-1.5b"} <= set(
        voice["works_with"]
    )
    assert "kokoro" not in voice["works_with"]
    assert voice["unfit"] == {}


def test_a_voice_without_a_transcript_says_which_models_need_one(
    api: SqliteApp, tmp_path: Path
) -> None:
    voice_id = _voice(api, tmp_path, **NO_TRANSCRIPT)
    voice = api.client.get("/api/voices").json()["voices"][0]
    assert set(voice["unfit"]) == {"dia-1b", "fish-speech-s2"}
    assert "transcript" in voice["unfit"]["dia-1b"]
    assert "f5-tts" in voice["works_with"]
    response = _generate(api, "dia-1b", voice_id)
    assert response.status_code == 400
    assert "transcript" in response.json()["detail"]
    own = _generate(api, "dia-1b", voice_id, extra={"ref_text": "Mine."})
    assert own.status_code == 202, own.text


def test_the_model_filter_means_usable_with(api: SqliteApp, tmp_path: Path) -> None:
    voice_id = _voice(api, tmp_path, **NO_TRANSCRIPT)

    def listed(model_id: str) -> list[str]:
        voices = api.client.get("/api/voices", params={"model_id": model_id}).json()["voices"]
        return [v["id"] for v in voices]

    assert listed("f5-tts") == [voice_id]
    assert listed("dia-1b") == []
    assert listed("kokoro") == []


def test_a_clip_too_short_for_vibevoice_is_unfit(api: SqliteApp, tmp_path: Path) -> None:
    voice_id = _voice(api, tmp_path, seconds=2.0)
    voice = api.client.get(f"/api/voices/{voice_id}").json()
    assert "3 s" in voice["unfit"]["vibevoice-1.5b"]
    assert _generate(api, "vibevoice-1.5b", voice_id).status_code == 400


def test_a_voice_of_another_model_speaks_with_f5(api: SqliteApp, tmp_path: Path) -> None:
    voice_id = _voice(api, tmp_path)
    response = _generate(api, "f5-tts", voice_id)
    assert response.status_code == 202, response.text
    with api.sessions() as db:
        job = db.query(TTSJob).one()
        assert (job.model_id, str(job.voice_profile_id)) == ("f5-tts", voice_id)


def test_another_models_builtin_voice_is_refused(api: SqliteApp) -> None:
    response = _generate(api, "f5-tts", "en-female-1")
    assert response.status_code == 400
    assert "Unknown voice" in response.json()["detail"]


def test_an_alias_that_can_clone_keeps_its_model(
    api: SqliteApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "OPENAI_WAIT_SECONDS", 0.05)
    _voice(api, tmp_path)
    for model in ("tts-1-nano", "tts-1"):
        api.client.post("/v1/audio/speech", json={"model": model, "input": "Hi.", "voice": "Ada"})
    with api.sessions() as db:
        used = [j.model_id for j in db.query(TTSJob).order_by(TTSJob.created_at)]
    # tts-1 is Kokoro, which cannot clone: the voice's own model speaks it.
    assert sorted(used) == ["chatterbox", "f5-tts"]


@pytest.mark.parametrize(
    ("fields", "model_id", "message"),
    [
        ({"reference_audio_path": "/nowhere.wav"}, "f5-tts", "missing"),
        (NO_TRANSCRIPT, "fish-speech-s2", "transcript"),
    ],
)
def test_the_worker_fails_the_job_instead_of_using_a_default_voice(
    api: SqliteApp, tmp_path: Path, fields: dict, model_id: str, message: str
) -> None:
    voice_id = _voice(api, tmp_path, **fields)
    with api.sessions() as db, pytest.raises(ValueError, match=message):
        tts_tasks._voice_inputs(db, model_id, voice_id, uuid.UUID(voice_id), {})


def test_chatterbox_does_not_swap_a_bad_clip_for_its_own_voice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "AUDIO_OUTPUT_DIR", str(tmp_path))
    silent = tmp_path / "silent.wav"
    silent.write_bytes(_wav(3.0, level=0.0))
    with pytest.raises(_ref_audio.ReferenceAudioError):
        ChatterboxModel()._reference(GenerateRequest(text="Hi.", voice_id=str(silent)))


@pytest.mark.parametrize("suffix", [".webm", ".opus", ".aac", ".mp4"])
def test_qwen3_clones_from_every_accepted_upload_type(tmp_path: Path, suffix: str) -> None:
    clip = tmp_path / f"clip{suffix}"
    clip.write_bytes(b"x")
    assert Qwen3TTSModel._is_audio_file(str(clip))
