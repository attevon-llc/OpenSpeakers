"""The API reports what workers publish and only asks them to load or unload."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.gpu import state as state_module
from app.main import app
from app.models.manager import ModelManager
from app.tasks import residency_tasks
from tests.fakes import FakeRedis


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> FakeRedis:
    fake = FakeRedis()
    monkeypatch.setattr(state_module, "_store", state_module.ModelStateStore(fake))

    def _no_manager() -> None:
        raise AssertionError("the API must not touch a ModelManager")

    monkeypatch.setattr(ModelManager, "get_instance", _no_manager)
    return fake


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    calls: list[tuple] = []
    for task in (residency_tasks.load_model, residency_tasks.unload_model):
        monkeypatch.setattr(
            task,
            "apply_async",
            lambda args, queue, name=task.name: calls.append((name.rsplit(".")[-1], args, queue)),
        )
    return calls


def _publish(redis: FakeRedis, model_id: str, state: str) -> None:
    payload = {"state": state, "vram_used_gb": 2.5, "last_used_at": "2026-12-20T00:00:00+00:00"}
    redis.set(f"openspeakers:model-state:{model_id}", json.dumps(payload))


def test_status_lists_every_model_with_published_state(redis: FakeRedis) -> None:
    _publish(redis, "f5-tts", "loaded")
    body = TestClient(app).get("/api/models/status").json()
    assert set(body) == {"gpu", "idle_unload_seconds", "models"}
    assert set(body["gpu"]) == {"index", "vram_used_gb", "vram_total_gb"}
    assert body["idle_unload_seconds"] == 300
    models = {m["id"]: m for m in body["models"]}
    assert models["f5-tts"] == {
        "id": "f5-tts",
        "state": "loaded",
        "vram_used_gb": 2.5,
        "last_used_at": "2026-12-20T00:00:00+00:00",
    }
    assert models["dia-1b"]["state"] == "idle"
    assert len(models) == 11


def test_model_list_reflects_state(redis: FakeRedis) -> None:
    _publish(redis, "f5-tts", "loading")
    _publish(redis, "kokoro", "loaded")
    body = {m["id"]: m for m in TestClient(app).get("/api/models").json()}
    assert body["f5-tts"]["status"] == "loading"
    assert body["kokoro"]["is_loaded"] is True
    assert body["dia-1b"]["status"] == "available"


@pytest.mark.usefixtures("redis")
def test_load_and_unload_are_queued_for_the_worker(sent: list) -> None:
    client = TestClient(app)
    loaded = client.post("/api/models/dia-1b/load", json={"keep_alive": -1})
    assert loaded.status_code == 202
    assert loaded.json()["id"] == "dia-1b"
    assert client.delete("/api/models/dia-1b/load").status_code == 202
    assert sent == [
        ("load_model", ["dia-1b", -1], "tts.dia"),
        ("unload_model", ["dia-1b"], "tts.dia"),
    ]


@pytest.mark.usefixtures("redis")
def test_load_unknown_model_is_404(sent: list) -> None:
    assert TestClient(app).post("/api/models/nope/load").status_code == 404
    assert sent == []
