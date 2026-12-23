"""What every upload route accepts, and how a saved recording is served back."""

from __future__ import annotations

import io
import json
from pathlib import Path

import anyio
import numpy as np
import pytest
import soundfile as sf

from app.api.endpoints import transcriptions
from app.core.config import settings
from app.main import app
from app.tasks import eval_tasks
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


# -- One limit, MAX_UPLOAD_MB, on every route ----------------------------------

_MB = 1024 * 1024


def _voice_files() -> list[str]:
    folder = Path(settings.AUDIO_OUTPUT_DIR) / "voices"
    return [p.name for p in folder.glob("*") if p.is_file()]


def test_the_limit_is_served_to_the_ui(api: SqliteApp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 7)

    assert api.client.get("/api/limits").json() == {"max_upload_mb": 7}


def test_voice_creation_follows_max_upload_mb(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 0)

    response = _create(api, "ref.wav", _wav())

    assert response.status_code == 413
    assert response.json()["detail"] == "The file is over 0 MB"
    assert api.sent == []
    assert _voice_files() == []


def test_a_recording_within_the_limit_becomes_a_voice(api: SqliteApp) -> None:
    assert _create(api, "ref.wav", _wav()).status_code == 201
    assert [name for name, _, _ in api.sent] == [
        "clone_voice",
        "embed_voice",
        "transcribe_reference",
    ]


def test_a_file_of_exactly_the_limit_fits_in_the_envelope(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    content = _wav().ljust(_MB, b"\0")

    assert _create(api, "ref.wav", content).status_code == 201


def test_the_similarity_test_refuses_an_oversized_upload(api: SqliteApp) -> None:
    voice = _create(api, "ref.wav", _wav()).json()["id"]
    before = _voice_files()

    response = api.client.post(
        f"/api/voices/{voice}/test",
        files={"audio": ("x.pt", b"\0" * (settings.MAX_UPLOAD_MB * _MB + 1), "audio/wav")},
    )

    assert response.status_code == 413
    assert _voice_files() == before


def test_the_similarity_test_does_not_keep_the_clients_suffix(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    voice = _create(api, "ref.wav", _wav()).json()["id"]
    samples: list[Path] = []

    class Scored:
        def get(self, timeout: float) -> float:
            assert timeout > 0
            return 0.5

    def dispatch(args: list, queue: str) -> Scored:
        assert queue
        samples.append(Path(args[1]))
        return Scored()

    monkeypatch.setattr(eval_tasks.reference_similarity, "apply_async", dispatch)

    response = api.client.post(
        f"/api/voices/{voice}/test", files={"audio": ("x.pt", _wav(), "audio/wav")}
    )

    assert response.json() == {"similarity": 0.5}
    assert [sample.suffix for sample in samples] == [".wav"]


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("/api/transcriptions", lambda body: body["detail"]),
        ("/v1/audio/transcriptions", lambda body: body["error"]["message"]),
    ],
)
def test_a_declared_length_over_the_limit_is_refused_before_the_body_is_read(
    path: str, message, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    sent: list[dict] = []

    async def receive() -> dict:
        raise AssertionError("the body was read")

    async def send(event: dict) -> None:
        sent.append(event)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"localhost"), (b"content-length", str(3 * _MB).encode())],
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 8080),
    }
    anyio.run(app, scope, receive, send)

    assert sent[0]["status"] == 413
    body = json.loads(b"".join(event.get("body", b"") for event in sent[1:]))
    assert message(body) == "The file is over 1 MB"


def test_a_body_without_a_length_is_cut_off_at_the_limit(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    stored: list[str] = []
    monkeypatch.setattr(transcriptions, "transcribe_file", lambda *_args: stored.append("ran"))

    def chunks():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n\r\n'
        for _ in range(3):
            yield b"\0" * _MB
        yield b"\r\n--x--\r\n"

    response = api.client.post(
        "/api/transcriptions",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=x"},
    )

    assert "content-length" not in response.request.headers
    assert response.status_code == 413
    assert stored == []
