"""POST /v1/audio/transcriptions, /api/transcriptions and what /v1 says about each model."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from app.core.config import settings
from app.db.models import TTSJob
from app.tasks import asr_tasks, tts_tasks
from tests.sqlite_app import SqliteApp
from tests.test_openai_api import Worker, _speak

RESULT = {
    "text": "Hello there.",
    "language": "en",
    "duration": 1.5,
    "segments": [
        {
            "start": 0.0,
            "end": 1.5,
            "text": " Hello there.",
            "words": [{"start": 0.0, "end": 0.6, "word": " Hello"}],
        }
    ],
}


class _Pending:
    def __init__(self, args: list) -> None:
        self.args = args

    def get(self, timeout: float) -> dict:
        assert timeout > 0
        assert Path(self.args[0]).read_bytes() == b"RIFFfake"
        return RESULT


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    app = SqliteApp(tmp_path, monkeypatch)
    app.asr_calls = []

    def dispatch(args: list, queue: str, **_options) -> _Pending:
        app.asr_calls.append((args, queue))
        return _Pending(args)

    monkeypatch.setattr(asr_tasks.transcribe_upload, "apply_async", dispatch)
    return app


def _upload(api: SqliteApp, path: str = "/v1/audio/transcriptions", **data):
    return api.client.post(
        path, data=data, files={"file": ("a.wav", io.BytesIO(b"RIFFfake"), "audio/wav")}
    )


def test_json_is_just_the_text_and_the_upload_is_removed(api: SqliteApp) -> None:
    response = _upload(api, model="whisper-1", language="en", prompt="names")
    assert response.status_code == 200
    assert response.json() == {"text": "Hello there."}
    [(args, queue)] = api.asr_calls
    assert queue == "tts.asr"
    assert args[1:] == ["en", "names"]
    assert not Path(args[0]).exists()


def test_verbose_json_has_timestamps(api: SqliteApp) -> None:
    body = _upload(api, model="whisper-1", response_format="verbose_json").json()
    assert body["duration"] == 1.5
    assert body["segments"][0]["end"] == 1.5
    assert body["words"] == [{"start": 0.0, "end": 0.6, "word": " Hello"}]


def test_text_format_is_plain(api: SqliteApp) -> None:
    response = _upload(api, model="whisper-1", response_format="text")
    assert response.text == "Hello there."
    assert response.headers["content-type"].startswith("text/plain")


def test_unknown_model_is_404_and_nothing_is_queued(api: SqliteApp) -> None:
    assert _upload(api, model="kokoro").status_code == 404
    assert api.asr_calls == []


def test_too_large_upload_is_refused(api: SqliteApp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 0)
    assert _upload(api, model="whisper-1").status_code == 413
    assert api.asr_calls == []


def test_the_ui_route_answers_with_words(api: SqliteApp) -> None:
    body = _upload(api, "/api/transcriptions").json()
    assert body["text"] == "Hello there."
    assert body["words"][0]["word"] == " Hello"


def test_models_say_what_they_are(api: SqliteApp) -> None:
    listed = {m["id"]: m for m in api.client.get("/v1/models").json()["data"]}
    assert listed["kokoro"]["kind"] == "speech"
    assert listed["tts-1"]["best_for"] == listed["kokoro"]["best_for"] != ""
    assert "multi_speaker" in listed["vibevoice-1.5b"]["capabilities"]
    assert "voice_cloning" in listed["f5-tts"]["capabilities"]
    assert listed["whisper-1"]["kind"] == "transcription"
    assert "word_timestamps" in listed["whisper-1"]["capabilities"]
    # Open WebUI offers this list as speech models.
    speech = api.client.get("/v1/audio/models").json()["models"]
    assert "whisper-1" not in {m["id"] for m in speech}


def test_speech_reports_the_audio_length(api: SqliteApp, monkeypatch: pytest.MonkeyPatch) -> None:
    finish = Worker(api)

    def worker(args: list, queue: str) -> None:
        finish(args, queue)
        with api.sessions() as db:
            db.get(TTSJob, finish.jobs[-1][0].id).duration_seconds = 1.25
            db.commit()

    monkeypatch.setattr(tts_tasks.generate_tts, "apply_async", worker)
    response = _speak(api, model="kokoro", input="Hi.", response_format="wav")
    assert response.status_code == 200
    assert response.headers["x-audio-seconds"] == "1.250"
