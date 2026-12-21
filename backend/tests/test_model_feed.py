"""The status feed and model list another app (a gateway) merges into its own."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import settings
from app.gpu.state import get_state_store
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    monkeypatch.setenv("GPU_DEVICE_ID_F5", "1")
    app = SqliteApp(tmp_path, monkeypatch)
    get_state_store().publish(
        "f5-tts", {"state": "loaded", "gpu": 1, "busy": True, "since": 1766299900}
    )
    return app


def test_status_feed_entries(api: SqliteApp) -> None:
    body = api.client.get("/v1/status").json()
    assert isinstance(body["updated_at"], int)
    models = {m["id"]: m for m in body["models"]}
    assert models["f5-tts"] == {
        "id": "f5-tts",
        "name": models["f5-tts"]["name"],
        "kind": "speech",
        "state": "ready",
        "gpu": 1,
        "vram_mb": 3072,
        "expected_load_s": models["f5-tts"]["expected_load_s"],
        "since": 1766299900,
        "busy": True,
        "available": True,
        "reason": None,
        "source": "openspeakers",
    }
    assert (models["kokoro"]["state"], models["kokoro"]["gpu"]) == ("stopped", 0)


def test_v1_models_carry_llama_swap_status(api: SqliteApp) -> None:
    models = {m["id"]: m for m in api.client.get("/v1/models").json()["data"]}
    assert models["f5-tts"]["status"] == {"value": "loaded"}
    assert models["tts-1"]["status"] == {"value": "unloaded"}


def test_status_feed_has_a_pool_per_gpu(api: SqliteApp) -> None:
    pools = api.client.get("/v1/status").json()["pools"]
    assert [(p["name"], p["gpu"]) for p in pools] == [("gpu0", 0), ("gpu1", 1)]
