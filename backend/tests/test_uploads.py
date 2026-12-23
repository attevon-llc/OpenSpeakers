"""What every upload route accepts, and how a saved recording is served back."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


def _wav(seconds: float = 1.0) -> bytes:
    buffer = io.BytesIO()
    tone = 0.3 * np.sin(np.arange(int(seconds * 16_000)) * 2 * np.pi * 220 / 16_000)
    sf.write(buffer, tone.astype(np.float32), 16_000, format="WAV")
    return buffer.getvalue()


def _create(api: SqliteApp, filename: str, content: bytes, content_type: str = "audio/wav"):
    return api.client.post(
        "/api/voices",
        data={"name": "upload", "model_id": "f5-tts"},
        files={"reference_audio": (filename, content, content_type)},
    )


@pytest.mark.parametrize(
    ("filename", "served"),
    [
        ("rec.webm", "audio/webm"),
        ("rec.opus", "audio/ogg"),  # RFC 7845: Opus in an Ogg container
        ("rec.aac", "audio/aac"),
        ("rec.mp4", "audio/mp4"),
        ("rec.wav", "audio/wav"),
    ],
)
def test_a_saved_recording_is_served_as_what_it_is(
    api: SqliteApp, filename: str, served: str
) -> None:
    created = _create(api, filename, _wav())
    assert created.status_code == 201

    response = api.client.get(f"/api/voices/{created.json()['id']}/audio")

    assert response.headers["content-type"] == served
