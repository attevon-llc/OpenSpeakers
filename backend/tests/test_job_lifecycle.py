"""Job state transitions in the worker task and at dispatch."""

from __future__ import annotations

import contextlib
import uuid
from pathlib import Path

import pytest

from app.asr import whisper
from app.core.config import settings
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.models.base import GenerateResult
from app.tasks import asr_tasks, tts_tasks
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    monkeypatch.setattr(tts_tasks, "_pub", lambda *_a: None)
    return SqliteApp(tmp_path, monkeypatch)


class Manager:
    def __init__(self, during=lambda: None) -> None:
        self.during, self.requests = during, []

    def still_working(self) -> None:
        pass

    @contextlib.contextmanager
    def session(self, _model_id, **_kwargs):
        yield self

    def generate(self, request):
        self.requests.append(request)
        self.during()
        return GenerateResult(audio_bytes=b"RIFF", sample_rate=24000, duration_seconds=1.0)


def _job(api: SqliteApp, **fields) -> str:
    job = TTSJob(id=uuid.uuid4(), model_id="f5-tts", text="Hi.", parameters={}, **fields)
    with api.sessions() as db:
        db.add(job)
        db.commit()
        return str(job.id)


def _status(api: SqliteApp, job_id: str) -> JobStatus:
    with api.sessions() as db:
        return db.get(TTSJob, uuid.UUID(job_id)).status


def _run(monkeypatch: pytest.MonkeyPatch, manager: Manager, job_id: str) -> None:
    monkeypatch.setattr(tts_tasks.generate_tts, "_manager", manager)
    tts_tasks.generate_tts.run(job_id)


def test_cancel_during_generation_is_not_overwritten(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _job(api)

    def cancel() -> None:
        assert api.client.delete(f"/api/tts/jobs/{job_id}").status_code == 204

    _run(monkeypatch, Manager(cancel), job_id)
    assert _status(api, job_id) is JobStatus.CANCELLED
    assert not list(Path(settings.AUDIO_OUTPUT_DIR).glob(f"{job_id}.*"))


@pytest.mark.parametrize("status", [JobStatus.CANCELLED, JobStatus.FAILED, JobStatus.COMPLETE])
def test_a_finished_job_is_not_run_again(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch, status: JobStatus
) -> None:
    job_id = _job(api, status=status)
    manager = Manager()
    _run(monkeypatch, manager, job_id)
    assert manager.requests == []
    assert _status(api, job_id) is status


def test_a_missing_voice_profile_fails_instead_of_using_the_default_voice(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _job(api, voice_id=str(uuid.uuid4()))
    manager = Manager()
    with pytest.raises(ValueError, match="no longer exists"):
        _run(monkeypatch, manager, job_id)
    assert manager.requests == []
    assert _status(api, job_id) is JobStatus.FAILED


@pytest.mark.usefixtures("api")
def test_the_original_error_survives_a_failing_job_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="badly formed"):
        _run(monkeypatch, Manager(), "not-a-uuid")


def test_dispatch_failure_fails_the_job_and_is_503(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broker_down(**_kwargs):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tts_tasks.generate_tts, "apply_async", broker_down)
    response = api.client.post("/api/tts/generate", json={"model_id": "kokoro", "text": "Hi."})
    assert response.status_code == 503
    with api.sessions() as db:
        assert db.query(TTSJob).one().status is JobStatus.FAILED


def test_a_transcript_typed_during_asr_is_kept(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile_id = uuid.uuid4()
    with api.sessions() as db:
        db.add(
            VoiceProfile(
                id=profile_id, name="Ada", model_id="f5-tts", reference_audio_path="/a.wav"
            )
        )
        db.commit()

    def transcribe_while_user_types(_path):
        with api.sessions() as db:
            profile = db.get(VoiceProfile, profile_id)
            profile.reference_text, profile.reference_text_status = "typed", "manual"
            db.commit()
        return whisper.Transcript("heard", "en", [])

    monkeypatch.setattr(whisper, "transcribe", transcribe_while_user_types)
    asr_tasks.transcribe_reference.run(str(profile_id))
    with api.sessions() as db:
        assert db.get(VoiceProfile, profile_id).reference_text == "typed"
