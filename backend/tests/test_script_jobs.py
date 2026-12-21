"""Script requests become one job; the worker generates it in parts and joins them."""

from __future__ import annotations

import contextlib
import io
import uuid
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.core.config import settings
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.models.base import GenerateResult
from app.services.script import MAX_TEXT_CHARS
from app.tasks import tts_tasks
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    monkeypatch.setattr(tts_tasks, "_pub", lambda *_a: None)
    return SqliteApp(tmp_path, monkeypatch)


class Model:
    """Records each call; answers with one second of tone."""

    supports_streaming = False
    dialogue_format = ""

    def __init__(self, during=lambda: None) -> None:
        self.during = during
        self.requests: list = []
        self.dialogues: list = []
        self.alive = 0

    def _result(self) -> GenerateResult:
        self.during()
        buffer = io.BytesIO()
        sf.write(buffer, np.full(24000, 0.1, np.float32), 24000, format="WAV")
        return GenerateResult(buffer.getvalue(), 24000, 1.0)

    def generate(self, request):
        self.requests.append(request)
        return self._result()

    def generate_dialogue(self, turns, voices, request):
        self.dialogues.append((turns, voices, request))
        return self._result()


class Manager:
    def __init__(self, model: Model) -> None:
        self.model = model

    @contextlib.contextmanager
    def session(self, _model_id, **_kwargs):
        yield self.model

    def still_working(self) -> None:
        self.model.alive += 1


def _profile(api: SqliteApp, tmp_path: Path, name: str) -> str:
    path = tmp_path / f"{name}.wav"
    sf.write(path, np.full(4 * 8000, 0.1, np.float32), 8000)  # longer than every minimum
    profile = VoiceProfile(
        id=uuid.uuid4(),
        name=name,
        model_id="f5-tts",
        reference_audio_path=str(path),
        reference_text=f"This is {name}.",
        reference_text_status="manual",
    )
    with api.sessions() as db:
        db.add(profile)
        db.commit()
        return str(profile.id)


def _post(api: SqliteApp, model_id: str, voices: list, turns: list, **body):
    return api.client.post(
        "/api/tts/script",
        json={
            "model_id": model_id,
            "speakers": [{"voice_id": v} for v in voices],
            "turns": [{"speaker": s, "text": t} for s, t in turns],
            **body,
        },
    )


def _run(monkeypatch: pytest.MonkeyPatch, model: Model, job_id: str) -> None:
    monkeypatch.setattr(tts_tasks.generate_tts, "_manager", Manager(model))
    tts_tasks.generate_tts.run(job_id)


def _job(api: SqliteApp, job_id: str) -> TTSJob:
    with api.sessions() as db:
        return db.get(TTSJob, uuid.UUID(job_id))


def test_each_turn_is_spoken_in_its_speakers_voice(
    api: SqliteApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ada, bob = _profile(api, tmp_path, "Ada"), _profile(api, tmp_path, "Bob")
    response = _post(api, "f5-tts", [ada, "Bob"], [(0, "One."), (1, "Two."), (0, "Three.")])
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert api.sent == [("generate_tts", [job_id], "tts.f5-tts")]
    job = _job(api, job_id)
    assert job.text == "Speaker 1: One.\nSpeaker 2: Two.\nSpeaker 1: Three."
    assert job.parameters["script"]["speakers"] == [ada, bob]

    model = Model()
    _run(monkeypatch, model, job_id)
    spoken = {r.text: (Path(r.voice_id).stem, r.extra["ref_text"]) for r in model.requests}
    assert spoken == {
        "One.": ("Ada", "This is Ada."),
        "Two.": ("Bob", "This is Bob."),
        "Three.": ("Ada", "This is Ada."),
    }
    assert model.alive == 3
    done = _job(api, job_id)
    assert done.status is JobStatus.COMPLETE
    assert done.duration_seconds > 3.0
    info = sf.info(done.output_path)
    assert info.duration == pytest.approx(done.duration_seconds, abs=0.01)


@pytest.mark.parametrize(
    ("model_id", "voices"), [("vibevoice-1.5b", ["Ada", "Bob"]), ("fish-speech-s2", ["Ada", "Bob"])]
)
def test_native_models_get_the_turns_with_one_reference_per_speaker(
    api: SqliteApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model_id: str, voices: list
) -> None:
    for name in voices:
        _profile(api, tmp_path, name)
    # Speaker 2 opens: voices follow the order of first appearance.
    job_id = _post(api, model_id, voices, [(1, "Hi."), (0, "Yo.")]).json()["job_id"]
    model = Model()
    _run(monkeypatch, model, job_id)
    assert model.requests == []
    [(turns, refs, _request)] = model.dialogues
    assert turns == [(0, "Hi."), (1, "Yo.")]
    assert [Path(r.voice_id).stem for r in refs] == ["Bob", "Ada"]
    assert [r.ref_text for r in refs] == ["This is Bob.", "This is Ada."]


def test_dia_without_voices_is_native_and_seeded(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    turns = [(0, "A sentence here. " * 10), (1, "Another one here. " * 10)]
    job_id = _post(api, "dia-1b", [None, None], turns).json()["job_id"]
    model = Model()
    _run(monkeypatch, model, job_id)
    assert len(model.dialogues) > 1
    assert all(refs == [] for _turns, refs, _r in model.dialogues)
    assert len({r.extra["seed"] for _t, _v, r in model.dialogues}) == 1


def test_long_plain_text_is_generated_in_parts(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = "This is a sentence. " * 40
    response = api.client.post(
        "/api/tts/generate", json={"model_id": "orpheus-3b", "text": text, "voice_id": "zoe"}
    )
    model = Model()
    _run(monkeypatch, model, response.json()["job_id"])
    assert len(model.requests) > 1
    assert all(len(r.text) <= 200 and r.voice_id == "zoe" for r in model.requests)


def test_streaming_parts_arrive_in_script_order_with_one_chunk_count(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list = []
    monkeypatch.setattr(tts_tasks, "_pub", lambda _id, event: events.append(event))

    class Streaming(Model):
        supports_streaming = True

        def stream_generate(self, request):
            self.requests.append(request)
            yield np.full(2400, 1000, np.int16).tobytes()

    job_id = _post(api, "orpheus-3b", ["zoe", "zac"], [(0, "A."), (1, "B."), (0, "C.")]).json()[
        "job_id"
    ]
    model = Streaming()
    _run(monkeypatch, model, job_id)
    assert [r.text for r in model.requests] == ["A.", "B.", "C."]
    chunks = [e["chunk_index"] for e in events if e["type"] == "audio_chunk"]
    assert chunks == list(range(len(chunks))) and len(chunks) == 5  # 3 parts, 2 pauses
    parts = [e["detail"] for e in events if e.get("step") == "generating" and "Part" in e["detail"]]
    assert parts == ["Part 1 of 3", "Part 2 of 3", "Part 3 of 3"]


def test_cancel_stops_between_parts(api: SqliteApp, monkeypatch: pytest.MonkeyPatch) -> None:
    job_id = _post(api, "kokoro", [None, None], [(0, "A."), (1, "B."), (0, "C.")]).json()["job_id"]
    model = Model(lambda: api.client.delete(f"/api/tts/jobs/{job_id}"))
    _run(monkeypatch, model, job_id)
    assert len(model.requests) == 1
    assert _job(api, job_id).status is JobStatus.CANCELLED
    assert not list(Path(settings.AUDIO_OUTPUT_DIR).glob(f"{job_id}.*"))


@pytest.mark.parametrize(
    ("model_id", "voices", "turns", "status", "message"),
    [
        ("nope", [None], [(0, "Hi.")], 404, "Unknown model"),
        ("kokoro", [None], [(1, "Hi.")], 400, "speaker 2"),
        ("kokoro", [None], [(0, "  ")], 400, "no text"),
        ("kokoro", [None], [(0, "a" * MAX_TEXT_CHARS), (0, "b")], 400, "limit is 20,000"),
        ("f5-tts", ["nobody"], [(0, "Hi.")], 400, "Unknown voice"),
        ("dia-1b", [None] * 3, [(0, "A."), (1, "B."), (2, "C.")], 400, "2 speakers"),
        ("kokoro", [None] * 5, [(0, "Hi.")], 422, "at most 4"),
    ],
)
def test_bad_scripts_queue_nothing(
    api: SqliteApp, model_id, voices, turns, status, message
) -> None:
    response = _post(api, model_id, voices, turns)
    assert response.status_code == status, response.text
    assert message in response.text
    assert api.sent == []


def test_a_deleted_voice_fails_the_job(
    api: SqliteApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ada = _profile(api, tmp_path, "Ada")
    job_id = _post(api, "f5-tts", [ada], [(0, "Hi.")]).json()["job_id"]
    with api.sessions() as db:
        db.delete(db.get(VoiceProfile, uuid.UUID(ada)))
        db.commit()
    with pytest.raises(ValueError, match="no longer exists"):
        _run(monkeypatch, Model(), job_id)
    assert _job(api, job_id).status is JobStatus.FAILED


def test_models_report_their_script_limits(api: SqliteApp) -> None:
    models = {m["id"]: m for m in api.client.get("/api/models").json()}
    assert models["kokoro"]["max_speakers"] == 4
    assert models["kokoro"]["max_text_chars"] == MAX_TEXT_CHARS
    assert "2 invented" in models["dia-1b"]["speaker_note"]
    assert models["cosyvoice-2"]["requires_voice"] is True


def test_openai_speech_accepts_long_input_up_to_the_same_limit(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "OPENAI_WAIT_SECONDS", 0.05)
    body = {"model": "tts-1", "voice": "alloy", "input": "Hi. " * 2000}
    assert api.client.post("/v1/audio/speech", json=body).status_code == 504  # queued
    body["input"] = "a" * (MAX_TEXT_CHARS + 1)
    response = api.client.post("/v1/audio/speech", json=body)
    assert response.status_code == 400 and "20000" in response.text
