"""A worker loads its kept standby models when it starts, not on the first request."""

from __future__ import annotations

import logging
import types

import pytest
from sqlalchemy.exc import OperationalError

from app.core.celery import celery_app
from app.db.model_settings import Override
from app.gpu import preload, presence

LOAD = "app.tasks.residency_tasks.load_model"


class App:
    def __init__(self) -> None:
        self.sent: list[tuple[str, list, str]] = []

    def send_task(self, name: str, args: list, queue: str) -> None:
        self.sent.append((name, args, queue))


def _preload(
    monkeypatch: pytest.MonkeyPatch, queues: list[str], rows: dict[str, Override] | None = None
) -> list[tuple[str, list, str]]:
    monkeypatch.setattr(preload, "read_overrides", lambda: rows or {})
    app = App()
    preload.preload_kept(app, queues)
    return app.sent


def test_the_kept_standby_model_of_this_queue_is_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _preload(monkeypatch, ["tts.kokoro"])

    assert sent == [(LOAD, ["kokoro", None], "tts.kokoro")]
    assert LOAD in celery_app.tasks


@pytest.mark.parametrize(
    "override", [Override(keep_loaded=False), Override(enabled=False)], ids=["not-kept", "disabled"]
)
def test_stored_settings_are_respected(monkeypatch: pytest.MonkeyPatch, override: Override) -> None:
    assert _preload(monkeypatch, ["tts.kokoro"], {"kokoro": override}) == []


def test_a_kept_model_that_is_not_standby_waits_for_its_first_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It would take the GPU lease at start and unload other workers' models."""
    assert _preload(monkeypatch, ["tts"], {"vibevoice": Override(keep_loaded=True)}) == []


def test_a_database_that_is_down_is_logged_and_skipped(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def down() -> dict:
        raise OperationalError("SELECT 1", {}, ConnectionRefusedError())

    monkeypatch.setattr(preload, "read_overrides", down)
    app = App()

    with caplog.at_level(logging.WARNING):
        preload.preload_kept(app, ["tts.kokoro"])

    assert app.sent == []
    assert "preload" in caplog.text


def test_worker_ready_announces_the_queues_then_preloads(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.celery import announce_queues

    calls: list[tuple] = []
    monkeypatch.setattr(presence, "start_heartbeat", lambda q: calls.append(("beat", list(q))))
    monkeypatch.setattr(preload, "preload_kept", lambda _app, q: calls.append(("load", list(q))))
    app = types.SimpleNamespace(
        amqp=types.SimpleNamespace(queues=types.SimpleNamespace(consume_from={"tts.kokoro": None})),
        send_task=lambda *_args, **_kwargs: None,
    )

    announce_queues(sender=types.SimpleNamespace(app=app))

    assert calls == [("beat", ["tts.kokoro"]), ("load", ["tts.kokoro"])]
