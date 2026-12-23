"""A model whose queue has no running worker is offline and takes no work."""

from __future__ import annotations

import io
import threading
import uuid
from pathlib import Path

import pytest
import redis
from celery.signals import worker_ready

from app.core.celery import celery_app
from app.core.config import settings
from app.core.registry import ASR_QUEUE, queue_names
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.gpu import presence
from app.tasks import asr_tasks, residency_tasks, tts_tasks
from tests.fakes import FakeRedis
from tests.sqlite_app import SqliteApp

_online_queues = presence.online_queues  # taken before the autouse fixture replaces it
ALL_QUEUES = [*queue_names(), ASR_QUEUE]
ASR_DOWN = "The transcription worker is not running"


class ClockedRedis(FakeRedis):
    """FakeRedis whose keys expire when its clock passes their TTL."""

    def __init__(self) -> None:
        super().__init__()
        self.now = 0.0
        self.expires: dict[str, float] = {}
        self.mgets = 0

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        super().set(key, value, ex)
        self.expires[key] = self.now + ex if ex else float("inf")

    def mget(self, keys: list[str]) -> list[str | None]:
        self.mgets += 1
        return [self.data.get(k) if self.expires.get(k, 0) > self.now else None for k in keys]


class BrokenRedis(FakeRedis):
    def set(self, *_args, **_kwargs) -> None:
        raise redis.ConnectionError("down")

    def mget(self, _keys: list[str]) -> list[str | None]:
        raise redis.ConnectionError("down")


@pytest.fixture
def clocked(monkeypatch: pytest.MonkeyPatch) -> ClockedRedis:
    """The real reader over a fake Redis: nothing is online until announced."""
    fake = ClockedRedis()
    monkeypatch.setattr(presence, "online_queues", _online_queues)
    monkeypatch.setattr(presence, "_store", presence.PresenceStore(fake))
    return fake


def _online(*down: str) -> None:
    """Every worker running but those of ``down``."""
    store = presence.get_presence_store()
    store._client.data.clear()
    store.announce([q for q in ALL_QUEUES if q not in down])


def _detail(response) -> str:
    body = response.json()
    return body["detail"] if "detail" in body else body["error"]["message"]


# -- The keys -----------------------------------------------------------------


def test_announced_queues_are_online_until_the_key_expires(clocked: ClockedRedis) -> None:
    presence.get_presence_store().announce(["tts.kokoro"])
    assert clocked.ttls == {"openspeakers:queue-online:tts.kokoro": presence.TTL_SECONDS}
    assert presence.online_queues() == {"tts.kokoro"}
    assert clocked.mgets == 1
    clocked.now = presence.TTL_SECONDS + 1
    assert presence.online_queues() == set()


def test_heartbeat_refreshes_the_keys_until_stopped(clocked: ClockedRedis) -> None:
    class Ticks:
        """Stands in for the stop event: each wait moves the clock, the fourth stops."""

        def __init__(self) -> None:
            self.seen: list[set[str]] = []

        def wait(self, seconds: float) -> bool:
            clocked.now += seconds
            self.seen.append(presence.online_queues())
            return len(self.seen) == 4

    ticks = Ticks()
    presence.start_heartbeat({"tts.f5-tts": object()}, stop=ticks).join(timeout=5)
    # Four refresh periods are longer than the TTL, so the key was written again.
    assert 4 * presence.REFRESH_SECONDS > presence.TTL_SECONDS
    assert ticks.seen == [{"tts.f5-tts"}] * 4


def test_refresh_period_is_well_inside_the_ttl() -> None:
    assert presence.REFRESH_SECONDS * 2 < presence.TTL_SECONDS


def test_redis_errors_count_as_online(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(presence, "_store", presence.PresenceStore(BrokenRedis()))
    presence.get_presence_store().announce(["tts.kokoro"])  # logged, not raised
    assert _online_queues() == set(ALL_QUEUES)


def test_the_client_cannot_block_a_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(presence, "_store", None)
    connection = presence.get_presence_store()._client.connection_pool.make_connection()
    assert 0 < connection.socket_timeout <= 2
    assert 0 < connection.socket_connect_timeout <= 2


def test_worker_ready_announces_the_queues_the_worker_consumes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[list[str]] = []
    monkeypatch.setattr(presence, "start_heartbeat", lambda queues: started.append(list(queues)))
    monkeypatch.setattr(celery_app.amqp.queues, "_consume_from", None)
    celery_app.amqp.queues.select([ASR_QUEUE])

    class Consumer:  # what Celery sends the signal with
        app = celery_app

    worker_ready.send(sender=Consumer())
    assert started == [[ASR_QUEUE]]


@pytest.mark.usefixtures("clocked")
def test_heartbeat_thread_is_a_daemon() -> None:
    stop = threading.Event()
    thread = presence.start_heartbeat(["tts"], stop=stop)
    assert thread.daemon
    stop.set()
    thread.join(timeout=5)
    assert not thread.is_alive()


# -- The API ------------------------------------------------------------------


@pytest.fixture
def api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> SqliteApp:
    request.getfixturevalue("clocked")
    monkeypatch.setattr(settings, "API_TOKEN", "")
    monkeypatch.setattr(settings, "OPENAI_WAIT_SECONDS", 1)
    monkeypatch.setattr(settings, "AUTO_TRANSCRIBE_REFERENCES", True)
    app = SqliteApp(tmp_path, monkeypatch)
    for task in (residency_tasks.load_model, asr_tasks.transcribe_clip):
        monkeypatch.setattr(task, "apply_async", app._recorder(task.name.rsplit(".")[-1]))

    def _upload_sent(**_kwargs):
        raise AssertionError("transcription queued for a worker that is not running")

    monkeypatch.setattr(asr_tasks.transcribe_upload, "apply_async", _upload_sent)
    return app


def _job_count(api: SqliteApp) -> int:
    with api.sessions() as db:
        return db.query(TTSJob).count()


def _wav() -> bytes:
    import numpy as np
    import soundfile as sf

    buffer = io.BytesIO()
    tone = 0.2 * np.sin(np.linspace(0, 2000, 48000, dtype=np.float32))
    sf.write(buffer, tone, 16000, format="WAV")
    return buffer.getvalue()


def _create_voice(api: SqliteApp, **form: str):
    return api.client.post(
        "/api/voices",
        data={"name": "v", "model_id": "f5-tts", **form},
        files={"reference_audio": ("ref.wav", _wav(), "audio/wav")},
    )


def _asr_sent(api: SqliteApp) -> list[str]:
    return [name for name, _args, queue in api.sent if queue == ASR_QUEUE]


def test_model_endpoints_report_offline(api: SqliteApp) -> None:
    _online("tts.dia")
    listed = {m["id"]: m for m in api.client.get("/api/models").json()}
    assert listed["dia-1b"]["status"] == "offline"
    assert listed["kokoro"]["status"] == "available"
    one = api.client.get("/api/models/dia-1b").json()
    assert (one["status"], one["is_loaded"], one["enabled"]) == ("offline", False, True)
    status = {m["id"]: m for m in api.client.get("/api/models/status").json()["models"]}
    assert status["dia-1b"]["state"] == "offline"
    assert status["kokoro"]["state"] == "idle"


def test_status_feed_says_the_worker_is_not_running(api: SqliteApp) -> None:
    _online("tts.dia")
    models = {m["id"]: m for m in api.client.get("/v1/status").json()["models"]}
    dia = models["dia-1b"]
    assert (dia["state"], dia["available"]) == ("stopped", False)
    assert dia["reason"] == f"The {dia['name']} worker is not running"
    assert (models["kokoro"]["available"], models["kokoro"]["reason"]) == (True, None)


def test_a_dead_workers_published_state_does_not_show(api: SqliteApp) -> None:
    from app.gpu.state import get_state_store

    get_state_store().publish("dia-1b", {"state": "loaded", "gpu": 0, "busy": True})
    _online("tts.dia")
    assert api.client.get("/api/models/dia-1b").json()["is_loaded"] is False
    listed = {m["id"]: m for m in api.client.get("/v1/models").json()["data"]}
    assert listed["dia-1b"]["status"] == {"value": "unloaded"}


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/tts/generate", {"model_id": "dia-1b", "text": "[S1] hi"}),
        ("/api/tts/batch", {"model_id": "dia-1b", "lines": ["[S1] hi"]}),
        ("/v1/audio/speech", {"model": "dia-1b", "input": "[S1] hi"}),
        ("/api/models/dia-1b/load", {}),
    ],
)
def test_work_for_an_offline_model_is_refused(api: SqliteApp, path: str, body: dict) -> None:
    _online("tts.dia")
    response = api.client.post(path, json=body)
    name = api.client.get("/api/models/dia-1b").json()["name"]
    assert response.status_code == 503
    assert _detail(response) == f"The {name} worker is not running"
    assert api.sent == []
    assert _job_count(api) == 0


def test_work_for_an_online_model_is_queued(api: SqliteApp) -> None:
    _online()
    body = {"model_id": "dia-1b", "text": "[S1] hi"}
    assert api.client.post("/api/tts/generate", json=body).status_code == 202
    assert api.client.post("/api/models/dia-1b/load").status_code == 202
    assert [queue for _name, _args, queue in api.sent] == ["tts.dia", "tts.dia"]


def test_cloning_for_an_offline_model_is_refused(api: SqliteApp, tmp_path: Path) -> None:
    _online("tts.f5-tts")
    response = _create_voice(api)
    assert response.status_code == 503
    assert "worker is not running" in response.json()["detail"]
    assert api.sent == []
    assert not list((tmp_path / "audio").rglob("*.wav"))


def test_saving_a_result_as_a_voice_needs_the_cloning_worker(
    api: SqliteApp, tmp_path: Path
) -> None:
    output = tmp_path / "result.wav"
    output.write_bytes(_wav())
    job = TTSJob(
        id=uuid.uuid4(),
        model_id="kokoro",
        text="hello",
        status=JobStatus.COMPLETE,
        output_path=str(output),
        parameters={},
    )
    with api.sessions() as db:
        db.add(job)
        db.commit()
        body = {"job_id": str(job.id), "name": "v", "model_id": "f5-tts"}
    _online("tts.f5-tts")
    assert api.client.post("/api/voices/from-job", json=body).status_code == 503
    with api.sessions() as db:
        assert db.query(VoiceProfile).count() == 0
    _online(ASR_QUEUE)
    assert api.client.post("/api/voices/from-job", json=body).status_code == 201
    assert _asr_sent(api) == []


@pytest.mark.parametrize("path", ["/api/transcriptions", "/v1/audio/transcriptions"])
def test_transcription_requests_are_refused(api: SqliteApp, path: str) -> None:
    _online(ASR_QUEUE)
    response = api.client.post(path, files={"file": ("a.wav", _wav(), "audio/wav")})
    assert (response.status_code, _detail(response)) == (503, ASR_DOWN)


def test_new_voice_records_why_it_has_no_transcript(api: SqliteApp) -> None:
    _online(ASR_QUEUE)
    response = _create_voice(api)
    assert response.status_code == 201
    voice = response.json()
    assert voice["reference_text_status"] == "failed"
    assert voice["extra_info"] == {"transcript_error": ASR_DOWN}
    assert _asr_sent(api) == []
    # The cloning worker records its metadata afterwards and must keep the reason.
    tts_tasks.clone_voice.run(voice["id"])
    stored = api.client.get(f"/api/voices/{voice['id']}").json()
    assert stored["extra_info"]["transcript_error"] == ASR_DOWN
    assert len(stored["extra_info"]) > 1


def test_typed_transcript_is_kept_and_not_aligned(api: SqliteApp) -> None:
    _online(ASR_QUEUE)
    voice = _create_voice(api, reference_text="hello there").json()
    assert (voice["reference_text_status"], voice["reference_text"]) == ("manual", "hello there")
    assert voice["extra_info"] is None
    assert _asr_sent(api) == []


def test_later_transcription_of_a_voice_needs_the_asr_worker(api: SqliteApp) -> None:
    _online()
    voice = _create_voice(api, reference_text="hello there").json()
    api.sent.clear()
    _online(ASR_QUEUE)

    again = api.client.post(f"/api/voices/{voice['id']}/transcribe")
    assert (again.status_code, again.json()["detail"]) == (503, ASR_DOWN)
    kept = api.client.get(f"/api/voices/{voice['id']}").json()
    assert kept["reference_text"] == "hello there"

    cleared = api.client.patch(f"/api/voices/{voice['id']}", json={"reference_text": ""}).json()
    assert cleared["reference_text_status"] == "failed"
    assert cleared["extra_info"]["transcript_error"] == ASR_DOWN

    clip = api.client.post(
        f"/api/voices/{voice['id']}/clips",
        files={"reference_audio": ("b.wav", _wav(), "audio/wav")},
    )
    assert clip.status_code == 201
    assert _asr_sent(api) == []

    _online()
    retried = api.client.post(f"/api/voices/{voice['id']}/transcribe").json()
    assert retried["reference_text_status"] == "pending"
    assert "transcript_error" not in (retried["extra_info"] or {})
    assert _asr_sent(api) == ["transcribe_reference"]
