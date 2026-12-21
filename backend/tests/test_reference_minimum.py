"""Models that need a longest-enough reference say so when the voice is saved and used."""

from __future__ import annotations

import io
import sys
import types
import uuid
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.core import registry
from app.core.config import settings
from app.db.models import VoiceProfile
from app.models.chatterbox_variants import ChatterboxTurboModel
from tests.sqlite_app import SqliteApp

TURBO = "chatterbox-turbo"


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    for pattern in registry._all_specs()[TURBO].requires:
        weights = tmp_path / "store" / pattern
        weights.parent.mkdir(parents=True, exist_ok=True)
        weights.touch()
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(tmp_path / "store"))
    return SqliteApp(tmp_path, monkeypatch)


def _wav(seconds: float) -> bytes:
    t = np.arange(int(16000 * seconds)) / 16000
    buffer = io.BytesIO()
    sf.write(buffer, (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 16000, format="WAV")
    return buffer.getvalue()


def _save(api: SqliteApp, model_id: str, seconds: float):
    return api.client.post(
        "/api/voices",
        files={"reference_audio": ("ref.wav", _wav(seconds), "audio/wav")},
        data={"name": f"v-{uuid.uuid4().hex[:8]}", "model_id": model_id},
    )


def test_the_model_list_names_the_minimum(api: SqliteApp) -> None:
    models = {m["id"]: m for m in api.client.get("/api/models").json()}
    assert models[TURBO]["reference_min_seconds"] == 5.5
    assert models["chatterbox"]["reference_min_seconds"] is None


def test_a_short_clip_is_refused_when_saved(api: SqliteApp) -> None:
    response = _save(api, TURBO, 4.6)
    assert response.status_code == 400
    assert "5.5" in response.json()["detail"]
    assert "4.6" in response.json()["detail"]
    assert not list(Path(settings.AUDIO_OUTPUT_DIR).rglob("*.wav"))


def test_a_long_enough_clip_is_saved_and_used(api: SqliteApp) -> None:
    saved = _save(api, TURBO, 6.0)
    assert saved.status_code == 201, saved.text
    job = api.client.post(
        "/api/tts/generate",
        json={"model_id": TURBO, "text": "Hello.", "voice_id": saved.json()["id"]},
    )
    assert job.status_code == 202, job.text


def test_a_short_voice_saved_for_another_model_is_refused_at_submit(api: SqliteApp) -> None:
    saved = _save(api, "chatterbox", 4.6)
    assert saved.status_code == 201, saved.text
    job = api.client.post(
        "/api/tts/generate",
        json={"model_id": TURBO, "text": "Hello.", "voice_id": saved.json()["id"]},
    )
    assert job.status_code == 400
    assert "5.5" in job.json()["detail"]
    with api.sessions() as db:
        assert db.query(VoiceProfile).count() == 1


def test_turbo_hands_upstream_a_float32_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    # chatterbox 0.1.6 scales by a NumPy float64 gain, which widens the audio to float64.
    engine = types.SimpleNamespace(
        conds=None, norm_loudness=lambda wav, _sr, _lufs=-27: wav * np.float64(0.5)
    )
    loader = types.SimpleNamespace(from_local=lambda *_a, **_k: engine)
    monkeypatch.setitem(sys.modules, "chatterbox", types.ModuleType("chatterbox"))
    module = types.ModuleType("chatterbox.tts_turbo")
    module.ChatterboxTurboTTS = loader
    monkeypatch.setitem(sys.modules, "chatterbox.tts_turbo", module)

    ChatterboxTurboModel().load(device="cpu")

    out = engine.norm_loudness(np.ones(4, dtype=np.float32), 24000)
    assert out.dtype == np.float32
    assert out[0] == 0.5
