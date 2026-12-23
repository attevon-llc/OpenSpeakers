"""Model state the workers publish to Redis and the API reads.

A missing key means idle. Keys expire, so a dead worker's models do not stay "loaded".
"""

from __future__ import annotations

import json
import logging

import redis

from app.core.config import settings
from app.core.registry import get_registry
from app.gpu import presence

logger = logging.getLogger(__name__)

PREFIX = "openspeakers:model-state:"
TTL_SECONDS = 30


class ModelStateStore:
    def __init__(self, client, ttl: int = TTL_SECONDS) -> None:
        self._client = client
        self.ttl = ttl

    def publish(self, model_id: str, payload: dict) -> None:
        try:
            self._client.set(PREFIX + model_id, json.dumps(payload), ex=self.ttl)
        except redis.RedisError as exc:
            logger.warning("Could not publish the state of %s: %s", model_id, exc)

    def clear(self, model_id: str) -> None:
        try:
            self._client.delete(PREFIX + model_id)
        except redis.RedisError as exc:
            logger.warning("Could not clear the state of %s: %s", model_id, exc)

    def read(self, model_ids: list[str]) -> dict[str, dict]:
        """State payloads of the models that are not idle."""
        try:
            values = self._client.mget([PREFIX + model_id for model_id in model_ids])
        except redis.RedisError as exc:
            logger.warning("Could not read model state: %s", exc)
            return {}
        return {
            model_id: json.loads(value)
            for model_id, value in zip(model_ids, values, strict=True)
            if value
        }


_store: ModelStateStore | None = None


def get_state_store() -> ModelStateStore:
    global _store
    if _store is None:
        client = redis.Redis.from_url(settings.CELERY_BROKER_URL, decode_responses=True)
        _store = ModelStateStore(client)
    return _store


def read_states() -> dict[str, dict]:
    return get_state_store().read(list(get_registry()))


def read_model_states() -> dict[str, dict]:
    """Published states, with every model whose worker is not running as ``offline``."""
    states, online = read_states(), presence.online_queues()
    return states | {
        model_id: {"state": "offline"}
        for model_id, spec in get_registry().items()
        if spec.queue not in online
    }


def current_model(states: dict[str, dict]) -> str | None:
    """The loaded model to show: a swappable one before a standby one."""
    registry = get_registry()
    loaded = [m for m, s in states.items() if s["state"] == "loaded" and m in registry]
    return min(loaded, key=lambda m: registry[m].standby, default=None)
