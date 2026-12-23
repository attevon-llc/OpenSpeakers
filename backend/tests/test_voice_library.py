"""Cloned voices persist, carry a timestamped transcript and work by id or name."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import httpx
import numpy as np
import pytest
import soundfile as sf

from app.asr import whisper
from app.core.config import settings
from app.db.models import TTSJob, VoiceProfile
from app.tasks.tts_tasks import _build_request
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


def _wav(seconds: float) -> bytes:
    t = np.arange(int(16000 * seconds)) / 16000
    buffer = io.BytesIO()
    sf.write(buffer, (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 16000, format="WAV")
    return buffer.getvalue()


def _clone(api: SqliteApp, name="Ada", model_id="f5-tts", seconds=2.0, **form) -> dict:
    response = api.client.post(
        "/api/voices",
        data={"name": name, "model_id": model_id, **form},
        files={"reference_audio": ("ref.wav", _wav(seconds), "audio/wav")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _job(api: SqliteApp, job_id: str) -> TTSJob:
    with api.sessions() as db:
        return db.get(TTSJob, uuid.UUID(job_id))


def test_voice_survives_a_restart_and_works_by_id_and_name(api: SqliteApp) -> None:
    voice = _clone(api)
    stored = Path(voice["reference_audio_path"])
    assert stored.is_relative_to(Path(settings.AUDIO_OUTPUT_DIR))
    api.restart()
    assert stored.is_file()
    for wanted in (voice["id"], "Ada"):
        response = api.client.post(
            "/api/tts/generate", json={"model_id": "f5-tts", "text": "hi", "voice_id": wanted}
        )
        assert response.status_code == 202, response.text
        job = _job(api, response.json()["job_id"])
        assert str(job.voice_profile_id) == voice["id"]
        assert api.sent[-1][2] == "tts.f5-tts"


def test_batch_keeps_the_cloned_voice(api: SqliteApp) -> None:
    voice = _clone(api)
    response = api.client.post(
        "/api/tts/batch", json={"model_id": "f5-tts", "lines": ["a", "b"], "voice_id": "Ada"}
    )
    assert response.status_code == 202, response.text
    for job_id in response.json()["job_ids"]:
        assert str(_job(api, job_id).voice_profile_id) == voice["id"]


def test_unknown_profile_id_is_404(api: SqliteApp) -> None:
    response = api.client.post(
        "/api/tts/generate",
        json={"model_id": "f5-tts", "text": "hi", "voice_id": str(uuid.uuid4())},
    )
    assert response.status_code == 404


def test_deleting_a_used_voice_keeps_the_jobs(api: SqliteApp) -> None:
    voice = _clone(api)
    job_id = api.client.post(
        "/api/tts/generate", json={"model_id": "f5-tts", "text": "hi", "voice_id": "Ada"}
    ).json()["job_id"]
    assert api.client.delete(f"/api/voices/{voice['id']}").status_code == 204
    assert _job(api, job_id).voice_profile_id is None


def test_every_upload_gets_timestamps(api: SqliteApp) -> None:
    _clone(api, name="auto")
    assert [s[0] for s in api.sent] == ["clone_voice", "embed_voice", "transcribe_reference"]
    api.sent.clear()
    _clone(api, name="typed", reference_text="Typed by hand.")
    assert [s[0] for s in api.sent] == ["clone_voice", "embed_voice", "align_reference"]


SEGMENTS = [
    {
        "start": 0.0,
        "end": 9.0,
        "text": " One two. Three",
        "words": [
            {"start": 0.0, "end": 4.0, "word": " One"},
            {"start": 4.0, "end": 8.0, "word": " two."},
            {"start": 8.0, "end": 9.0, "word": " Three"},
        ],
    },
    {
        "start": 9.0,
        "end": 18.0,
        "text": " four.",
        "words": [{"start": 9.0, "end": 18.0, "word": " four."}],
    },
]


def _request_for_long_voice(api: SqliteApp, status: str, text: str):
    voice = _clone(api, seconds=18, reference_text="placeholder")
    with api.sessions() as db:
        profile = db.get(VoiceProfile, uuid.UUID(voice["id"]))
        profile.reference_segments = SEGMENTS
        profile.reference_text = text
        profile.reference_text_status = status
        job = TTSJob(
            model_id="f5-tts",  # takes at most 12 s of reference
            text="hi",
            voice_profile_id=profile.id,
            parameters={},
        )
        db.add(job)
        db.commit()
        return _build_request(db, job)


def test_long_reference_is_cut_at_a_sentence_end(api: SqliteApp) -> None:
    request = _request_for_long_voice(api, "ready", "One two. Three four.")
    assert sf.info(request.voice_id).duration == pytest.approx(8.0, abs=0.05)
    assert request.extra["ref_text"] == "One two."


def test_the_cut_keeps_the_users_edited_words(api: SqliteApp) -> None:
    request = _request_for_long_voice(api, "manual", "Won too. Three for.")
    assert request.extra["ref_text"] == "Won too."


def test_local_transcription_stores_word_timestamps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict = {}

    class Word:
        start, end, word = 0.0, 0.5, " Hi."

    class Segment:
        start, end, text, words = 0.0, 0.5, " Hi.", [Word()]

    class Info:
        language = "en"

    class Model:
        def transcribe(self, _path, **kwargs):
            seen.update(kwargs)
            return iter([Segment()]), Info()

    monkeypatch.setattr(whisper, "_get_model", lambda: Model())
    audio = tmp_path / "a.wav"
    audio.write_bytes(_wav(1))
    result = whisper.transcribe(audio)
    assert seen["word_timestamps"] is True
    assert seen["vad_filter"] is True
    assert result.text == "Hi."
    assert result.segments[0]["words"] == [{"start": 0.0, "end": 0.5, "word": " Hi."}]


@pytest.mark.parametrize("status", [200, 500])
def test_remote_asr_is_used_and_falls_back(
    status: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = {
            "language": "english",
            "text": "Remote words.",
            "segments": [{"start": 0.0, "end": 1.0, "text": "Remote words."}],
            "words": [{"start": 0.0, "end": 0.4, "word": "Remote"}],
        }
        return httpx.Response(status, json=body)

    real_client = httpx.Client
    monkeypatch.setattr(
        whisper.httpx,
        "Client",
        lambda **kw: real_client(transport=httpx.MockTransport(handle), **kw),
    )
    monkeypatch.setattr(settings, "ASR_BASE_URL", "http://asr.example/v1")
    monkeypatch.setattr(settings, "ASR_API_KEY", "k")
    monkeypatch.setattr(settings, "ASR_MODEL", "big-whisper")
    monkeypatch.setattr(
        whisper, "_transcribe_local", lambda _p: whisper.Transcript("Local.", "en", [])
    )
    audio = tmp_path / "a.wav"
    audio.write_bytes(_wav(1))

    result = whisper.transcribe(audio)

    assert str(requests[0].url) == "http://asr.example/v1/audio/transcriptions"
    assert requests[0].headers["authorization"] == "Bearer k"
    assert b"big-whisper" in requests[0].content
    assert b"verbose_json" in requests[0].content
    if status == 200:
        assert (result.text, result.language) == ("Remote words.", "en")
        assert result.segments[0]["words"][0]["word"] == "Remote"
    else:
        assert result.text == "Local."
