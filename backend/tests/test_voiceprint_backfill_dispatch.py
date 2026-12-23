"""The worker that consumes the scoring queue sends the voiceprint backfill once, at start."""

from __future__ import annotations

import types

import pytest

from app.core.registry import ASR_QUEUE, SCORING_QUEUE
from app.gpu import preload, presence


def _start_worker(monkeypatch: pytest.MonkeyPatch, queues: list[str]) -> list[tuple]:
    from app.core.celery import announce_queues

    monkeypatch.setattr(presence, "start_heartbeat", lambda _q: None)
    monkeypatch.setattr(preload, "preload_kept", lambda _app, _q: None)
    sent: list[tuple] = []
    app = types.SimpleNamespace(
        amqp=types.SimpleNamespace(
            queues=types.SimpleNamespace(consume_from=dict.fromkeys(queues))
        ),
        send_task=lambda name, **kwargs: sent.append((name, kwargs)),
    )
    announce_queues(sender=types.SimpleNamespace(app=app))
    return sent


def test_the_scoring_worker_sends_the_backfill(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _start_worker(monkeypatch, [SCORING_QUEUE])
    assert sent == [("eval.backfill_voiceprints", {"queue": SCORING_QUEUE})]


def test_other_workers_do_not(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _start_worker(monkeypatch, ["tts", ASR_QUEUE]) == []


def test_the_name_sent_is_the_tasks_name() -> None:
    from app.tasks.eval_tasks import backfill_voiceprints

    assert backfill_voiceprints.name == "eval.backfill_voiceprints"
