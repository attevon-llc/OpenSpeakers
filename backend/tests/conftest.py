"""Shared pytest fixtures.

These tests run against a live backend + postgres + redis + worker-kokoro stack
(the standard dev compose), so they validate the real HTTP surface rather than
mocking at the FastAPI TestClient level. This matches the project convention of
running tests inside the running container.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.core import registry
from app.core.config import settings
from app.db import model_settings
from app.gpu import inventory, presence
from app.main import app


@pytest.fixture(autouse=True)
def _no_optional_weights(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The registry's optional models depend on the machine's model store."""
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(tmp_path / "store"))


@pytest.fixture(autouse=True)
def _default_model_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """No stored settings and no real GPU unless a test brings its own."""
    monkeypatch.setattr(model_settings, "read_all", lambda _db: {})
    monkeypatch.setattr(inventory, "visible_gpus", lambda *_args: [])


@pytest.fixture(autouse=True)
def _every_worker_online(monkeypatch: pytest.MonkeyPatch) -> None:
    """Which workers happen to run must not decide what a test expects."""
    monkeypatch.setattr(
        presence, "online_queues", lambda: {*registry.queue_names(), registry.ASR_QUEUE}
    )


@pytest.fixture(autouse=True)
def _default_gpu_placement(monkeypatch: pytest.MonkeyPatch) -> None:
    """The stack's own GPU_DEVICE_ID* and ALLOWED_GPUS must not decide what a test expects."""
    for name in [n for n in os.environ if n.startswith("GPU_DEVICE_ID")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(settings, "GPU_DEVICE_ID", 0)
    monkeypatch.setattr(settings, "ALLOWED_GPUS", "")


@pytest.fixture(scope="session")
def client() -> TestClient:
    """FastAPI TestClient bound to the app — shares the same DB + Celery config."""
    return TestClient(app)


@pytest.fixture(scope="session")
def kokoro_available() -> bool:
    """Whether the kokoro worker is expected to be reachable (skip heavy tests if not)."""
    return os.environ.get("SKIP_KOKORO_TESTS", "").lower() not in ("1", "true", "yes")
