"""The OpenAI-compatible surface Open WebUI talks to."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.core.config import settings
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.tasks import tts_tasks
from tests.sqlite_app import SqliteApp


class Worker:
    """Finishes each queued job at once, as a worker would."""

    def __init__(self, api: SqliteApp, outcome: JobStatus = JobStatus.COMPLETE) -> None:
        self.api, self.outcome = api, outcome
        self.jobs: list[tuple[TTSJob, str]] = []

    def __call__(self, args: list, queue: str) -> None:
        with self.api.sessions() as db:
            job = db.get(TTSJob, uuid.UUID(args[0]))
            job.status = self.outcome
            if self.outcome is JobStatus.COMPLETE:
                path = Path(settings.AUDIO_OUTPUT_DIR) / f"{job.id}.wav"
                path.parent.mkdir(parents=True, exist_ok=True)
                tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(44100) / 44100)
                sf.write(path, tone.astype(np.float32), 44100)
                job.output_path = str(path)
            db.commit()
            db.refresh(job)
            db.expunge(job)
        self.jobs.append((job, queue))


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


@pytest.fixture
def worker(api: SqliteApp, monkeypatch: pytest.MonkeyPatch) -> Worker:
    fake = Worker(api)
    monkeypatch.setattr(tts_tasks.generate_tts, "apply_async", fake)
    return fake


def _profile(api: SqliteApp, name: str, model_id: str = "f5-tts") -> str:
    profile = VoiceProfile(
        id=uuid.uuid4(), name=name, model_id=model_id, reference_audio_path="/nowhere.wav"
    )
    with api.sessions() as db:
        db.add(profile)
        db.commit()
        return str(profile.id)


def _speak(api: SqliteApp, headers: dict | None = None, **body):
    body = {"model": "tts-1", "input": "Hello.", "voice": "alloy", **body}
    return api.client.post("/v1/audio/speech", json=body, headers=headers)


@pytest.mark.parametrize(
    ("model", "voice", "model_id", "voice_id", "queue"),
    [
        ("tts-1", "alloy", "kokoro", "en-female-1", "tts.kokoro"),
        ("kokoro", "af_heart", "kokoro", "af_heart", "tts.kokoro"),
        ("tts-1-hd", "alloy", "orpheus-3b", "zoe", "tts.orpheus"),
        ("dia-1b", "alloy", "dia-1b", None, "tts.dia"),
        ("qwen3-tts", "Vivian", "qwen3-tts", "Vivian", "tts.qwen3"),
        ("parler-tts", "a calm voice", "parler-tts", "a calm voice", "tts.f5-tts"),
    ],
)
def test_model_and_voice_resolution(
    api: SqliteApp, worker: Worker, model, voice, model_id, voice_id, queue
) -> None:
    assert _speak(api, model=model, voice=voice).status_code == 200
    job, sent_to = worker.jobs[0]
    assert (job.model_id, job.voice_id, sent_to) == (model_id, voice_id, queue)


@pytest.mark.parametrize("model", ["tts-1", "chatterbox"])
@pytest.mark.parametrize("by", ["name", "id"])
def test_cloned_voice_by_name_or_id(api: SqliteApp, worker: Worker, model: str, by: str) -> None:
    profile_id = _profile(api, "Ada")
    response = _speak(api, model=model, voice="Ada" if by == "name" else profile_id)
    assert response.status_code == 200, response.text
    job, _queue = worker.jobs[0]
    assert str(job.voice_profile_id) == profile_id
    # A tier name takes the voice's own model; an explicit model id is honoured.
    assert job.model_id == ("f5-tts" if model == "tts-1" else "chatterbox")


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"model": "no-such-model"}, 404),
        ({"response_format": "ogg"}, 400),
        ({"voice": "nobody"}, 400),
        ({"model": "cosyvoice-2"}, 400),
        ({"model": "kokoro", "voice": "Ada"}, 400),
    ],
)
def test_bad_requests_queue_nothing(
    api: SqliteApp, worker: Worker, body: dict, status: int
) -> None:
    _profile(api, "Ada")
    assert _speak(api, **body).status_code == status
    assert worker.jobs == []


@pytest.mark.parametrize(
    ("fmt", "media_type", "magic"),
    [
        (None, "audio/mpeg", (b"ID3", b"\xff\xfb", b"\xff\xf3")),
        ("wav", "audio/wav", (b"RIFF",)),
        ("opus", "audio/ogg", (b"OggS",)),
        ("aac", "audio/aac", (b"\xff\xf1", b"\xff\xf9")),
        ("flac", "audio/flac", (b"fLaC",)),
    ],
)
@pytest.mark.usefixtures("worker")
def test_formats(api: SqliteApp, fmt, media_type, magic) -> None:
    response = _speak(api, **({"response_format": fmt} if fmt else {}))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == media_type
    assert response.content.startswith(magic)


@pytest.mark.usefixtures("worker")
def test_pcm_is_raw_24khz_16_bit_mono(api: SqliteApp) -> None:
    response = _speak(api, response_format="pcm")
    assert response.headers["content-type"] == "audio/pcm"
    assert len(response.content) == 24000 * 2  # one second
    samples = np.frombuffer(response.content, dtype="<i2")
    assert abs(int(samples.max()) - int(0.3 * 32767)) < 500
    with pytest.raises(sf.LibsndfileError):
        sf.read(io.BytesIO(response.content))


def test_failed_job_is_500(api: SqliteApp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tts_tasks.generate_tts, "apply_async", Worker(api, JobStatus.FAILED))
    assert _speak(api).status_code == 500


def test_wait_is_bounded_and_the_job_cancelled(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "OPENAI_WAIT_SECONDS", 0.1)
    assert _speak(api).status_code == 504
    with api.sessions() as db:
        assert db.query(TTSJob).one().status is JobStatus.CANCELLED


@pytest.mark.parametrize(
    ("header", "status"),
    [(None, 401), ("Bearer wrong", 401), ("Basic s3cret", 401), ("Bearer s3cret", 200)],
)
@pytest.mark.usefixtures("worker")
def test_token_guards_v1_only(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch, header, status
) -> None:
    monkeypatch.setattr(settings, "API_TOKEN", "s3cret")
    headers = {"Authorization": header} if header else {}
    assert _speak(api, headers=headers).status_code == status
    assert api.client.get("/v1/audio/voices", headers=headers).status_code == status
    assert api.client.get("/api/voices").status_code == 200


def test_voice_and_model_lists(api: SqliteApp) -> None:
    profile_id = _profile(api, "Ada")
    voices = api.client.get("/v1/audio/voices").json()["voices"]
    assert {"id": profile_id, "name": "Ada"} in voices
    assert {"alloy", "en-female-1", "Ryan", "zoe"} <= {v["id"] for v in voices}
    wanted = {"tts-1", "tts-1-hd", "kokoro", "dia-1b", "vibevoice-1.5b"}
    models = api.client.get("/v1/audio/models").json()["models"]
    assert wanted <= {m["id"] for m in models}
    listed = api.client.get("/v1/models").json()
    assert listed["object"] == "list"
    assert wanted <= {m["id"] for m in listed["data"]}
