"""Eviction reaches every other worker through a registered remote control command."""

from __future__ import annotations

import pytest
from celery.worker.control import Panel

from app.core.celery import celery_app
from app.gpu import control
from app.models.manager import ModelManager


def test_command_and_tasks_are_registered_in_a_worker() -> None:
    celery_app.loader.import_default_modules()
    assert "evict_models" in Panel.data
    assert "app.tasks.residency_tasks.load_model" in celery_app.tasks


def test_asks_only_the_other_workers_and_waits_for_each(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict = {}
    pong = [{"a@h": {"ok": "pong"}}, {"b@h": {"ok": "pong"}}, {"c@h": {"ok": "pong"}}]
    monkeypatch.setattr(celery_app.control, "ping", lambda **_k: pong)
    monkeypatch.setattr(
        celery_app.control,
        "broadcast",
        lambda command, **kwargs: sent.update(command=command, **kwargs) or [{}, {}],
    )

    control.evict_other_workers("a@h")

    assert sent["command"] == "evict_models"
    assert sent["destination"] == ["b@h", "c@h"]
    assert (sent["reply"], sent["limit"]) == (True, 2)


def test_command_evicts_this_workers_model(monkeypatch: pytest.MonkeyPatch) -> None:
    class Manager:
        def evict(self, **_kwargs) -> str:
            return "f5-tts"

    monkeypatch.setattr(ModelManager, "existing", lambda: Manager())
    assert control.evict_models(None) == {"evicted": "f5-tts"}
    monkeypatch.setattr(ModelManager, "existing", lambda: None)
    assert control.evict_models(None) == {"evicted": None}
