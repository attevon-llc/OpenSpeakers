"""Which queues have a running worker.

Each worker keeps one Redis key per queue alive; the API reads them all with one MGET, never with
Celery's ping or inspect, which block a request for their whole timeout. A missing key means no
worker is running. A Redis error means unknown, which counts as online: the broker is the same
Redis, so queueing then fails with its own error, and a Redis fault must not show every model as
stopped.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable

import redis

from app.core.config import settings
from app.core.registry import ASR_QUEUE, queue_names

logger = logging.getLogger(__name__)

PREFIX = "openspeakers:queue-online:"
TTL_SECONDS = 30
REFRESH_SECONDS = 10
_TIMEOUT_SECONDS = 1  # request handlers wait for this read


class PresenceStore:
    def __init__(self, client, ttl: int = TTL_SECONDS) -> None:
        self._client = client
        self.ttl = ttl

    def announce(self, queues: Iterable[str]) -> None:
        try:
            for queue in queues:
                self._client.set(PREFIX + queue, "1", ex=self.ttl)
        except redis.RedisError as exc:
            logger.warning("Could not announce this worker's queues: %s", exc)

    def online(self, queues: list[str]) -> set[str]:
        try:
            values = self._client.mget([PREFIX + queue for queue in queues])
        except redis.RedisError as exc:
            logger.warning("Could not read which workers are running: %s", exc)
            return set(queues)
        return {queue for queue, value in zip(queues, values, strict=True) if value}


_store: PresenceStore | None = None


def get_presence_store() -> PresenceStore:
    global _store
    if _store is None:
        # from_url connections do not retry, so the timeouts bound the whole call.
        # https://redis.readthedocs.io/en/stable/retry.html
        client = redis.Redis.from_url(
            settings.CELERY_BROKER_URL,
            socket_timeout=_TIMEOUT_SECONDS,
            socket_connect_timeout=_TIMEOUT_SECONDS,
            decode_responses=True,
        )
        _store = PresenceStore(client)
    return _store


def online_queues() -> set[str]:
    return get_presence_store().online([*queue_names(), ASR_QUEUE])


def start_heartbeat(
    queues: Iterable[str], *, stop: threading.Event | None = None
) -> threading.Thread:
    """Keep ``queues`` online for as long as this process lives (or until ``stop``)."""
    names, stopped, store = list(queues), stop or threading.Event(), get_presence_store()

    def beat() -> None:
        while True:
            store.announce(names)
            if stopped.wait(REFRESH_SECONDS):
                return

    thread = threading.Thread(target=beat, daemon=True, name="queue-presence")
    thread.start()
    return thread
