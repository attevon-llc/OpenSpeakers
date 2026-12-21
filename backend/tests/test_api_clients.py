"""What another app or agent sees: error bodies, the schema, cloning and generation."""

from __future__ import annotations

import sys
import types
import uuid
from pathlib import Path

import pytest

from app.api.endpoints import system
from app.core.config import settings
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.tasks import eval_tasks
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


def test_api_errors_carry_detail(api: SqliteApp) -> None:
    response = api.client.post("/api/tts/generate", json={"model_id": "nope", "text": "x"})
    assert response.status_code == 404
    assert "nope" in response.json()["detail"]


@pytest.mark.parametrize(
    ("body", "status", "needle"),
    [
        ({"model": "nope", "input": "x"}, 404, "nope"),
        ({"model": "tts-1"}, 400, "input"),
        ({"input": "x", "speed": 9}, 400, "speed"),
        ({"input": "x", "keep_alive": "soon"}, 400, "keep_alive"),
        ({"input": "x", "stream_format": "sse"}, 400, "stream_format"),
    ],
)
def test_v1_errors_are_openai_shaped(api: SqliteApp, body: dict, status: int, needle: str) -> None:
    response = api.client.post("/v1/audio/speech", json=body)
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert needle in error["message"]
    assert error["type"] == "invalid_request_error"
    assert api.sent == []


def test_401_keeps_the_challenge_header(api: SqliteApp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "API_TOKEN", "s3cret")
    response = api.client.get("/v1/models")
    assert response.headers["www-authenticate"] == "Bearer"


def test_retrieve_one_model(api: SqliteApp) -> None:
    assert api.client.get("/v1/models/tts-1").json()["id"] == "tts-1"
    assert api.client.get("/v1/models/nope").status_code == 404


def test_schema_states_auth_audio_and_formats(api: SqliteApp) -> None:
    schema = api.client.get("/openapi.json").json()
    speech = schema["paths"]["/v1/audio/speech"]["post"]
    assert speech["security"] == [{"HTTPBearer": []}]
    assert "audio/mpeg" in speech["responses"]["200"]["content"]
    assert "application/json" not in speech["responses"]["200"]["content"]
    fields = schema["components"]["schemas"]["OpenAISpeechRequest"]["properties"]
    assert set(fields["response_format"]["enum"]) == {"mp3", "wav", "opus", "aac", "flac", "pcm"}


def _upload(api: SqliteApp, content_type="audio/wav", name="Ada", model_id="f5-tts"):
    return api.client.post(
        "/api/voices",
        data={"name": name, "model_id": model_id},
        files={"reference_audio": ("ref.webm", b"abc", content_type)},
    )


@pytest.mark.parametrize("content_type", ["audio/webm", "application/octet-stream"])
def test_clone_accepts_recordings_and_untyped_uploads(api: SqliteApp, content_type: str) -> None:
    assert _upload(api, content_type).status_code == 201


@pytest.mark.parametrize(
    ("kwargs", "status"), [({"model_id": "kokoro"}, 400), ({"name": "x" * 129}, 422)]
)
def test_clone_refuses_what_could_never_work(api: SqliteApp, kwargs: dict, status: int) -> None:
    assert _upload(api, **kwargs).status_code == status
    assert api.sent == []


def test_generate_needs_a_voice_for_clone_only_models(api: SqliteApp) -> None:
    body = {"model_id": "cosyvoice-2", "text": "x"}
    assert api.client.post("/api/tts/generate", json=body).status_code == 400
    assert api.sent == []


def test_job_socket_of_a_cancelled_job_ends_at_once(api: SqliteApp) -> None:
    job = TTSJob(id=uuid.uuid4(), model_id="kokoro", text="x", status=JobStatus.CANCELLED)
    with api.sessions() as db:
        db.add(job)
        db.commit()
        job_id = str(job.id)
    with api.client.websocket_connect(f"/ws/jobs/{job_id}") as socket:
        assert socket.receive_json() == {"type": "error", "message": "Job cancelled"}


def test_similarity_is_scored_by_the_worker(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = VoiceProfile(
        id=uuid.uuid4(), name="Ada", model_id="f5-tts", reference_audio_path="/a.wav"
    )
    with api.sessions() as db:
        db.add(profile)
        db.commit()
        profile_id = str(profile.id)
    sent: dict = {}

    class Result:
        def get(self, **_kwargs):
            assert Path(sent["args"][1]).read_bytes() == b"abc"  # on the shared volume
            return 0.75

    def apply_async(args, queue):
        sent.update(args=args, queue=queue)
        return Result()

    monkeypatch.setattr(eval_tasks.reference_similarity, "apply_async", apply_async)
    response = api.client.post(
        f"/api/voices/{profile_id}/test", files={"audio": ("t.wav", b"abc", "audio/wav")}
    )
    assert response.json() == {"similarity": 0.75}
    assert sent["queue"] == "tts.kokoro"
    assert not Path(sent["args"][1]).exists()


def test_gpu_stats_when_the_container_sees_only_its_own_gpu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handle(index):
        if index:
            raise ValueError("Invalid argument")
        return "gpu"

    memory = types.SimpleNamespace(total=48e9, used=1e9)
    fake = types.SimpleNamespace(
        NVMLError=ValueError,
        NVML_TEMPERATURE_GPU=0,
        nvmlInit=lambda: None,
        nvmlDeviceGetCount=lambda: 1,
        nvmlDeviceGetHandleByIndex=handle,
        nvmlDeviceGetName=lambda _h: "A6000",
        nvmlDeviceGetMemoryInfo=lambda _h: memory,
        nvmlDeviceGetUtilizationRates=lambda _h: types.SimpleNamespace(gpu=0),
        nvmlDeviceGetTemperature=lambda *_a: 30,
        nvmlDeviceGetPowerUsage=lambda _h: 1000,
        nvmlDeviceGetPowerManagementLimit=lambda _h: 1000,
        nvmlDeviceGetFanSpeed=lambda _h: 0,
    )
    monkeypatch.setattr(settings, "ALLOWED_GPUS", "2")
    monkeypatch.setitem(sys.modules, "pynvml", fake)
    assert system.gpu_stats(2)["vram_total_gb"] == 48.0
