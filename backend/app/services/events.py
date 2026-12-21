"""Job progress over Redis pub/sub, read by the job WebSocket."""

from __future__ import annotations

import json
import logging
from functools import lru_cache

import redis

from app.core.config import settings

logger = logging.getLogger(__name__)


def job_channel(job_id: str) -> str:
    return f"job:{job_id}"


@lru_cache
def _client() -> redis.Redis:
    return redis.Redis.from_url(settings.CELERY_BROKER_URL)


def publish_progress(job_id: str, event: dict) -> None:
    """Fire and forget: the job row is the truth, so a lost event never fails a job."""
    try:
        _client().publish(job_channel(job_id), json.dumps(event))
    except redis.RedisError as exc:
        logger.warning("Could not publish progress of job %s: %s", job_id, exc)
