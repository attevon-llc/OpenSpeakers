"""Eviction across workers, as a Celery remote control command with replies.

https://docs.celeryq.dev/en/stable/userguide/workers.html#writing-your-own-remote-control-commands
"""

from __future__ import annotations

import logging

from celery.worker.control import control_command

from app.core.celery import celery_app

logger = logging.getLogger(__name__)

EVICT_TIMEOUT_SECONDS = 60


@control_command()
def evict_models(_state, gpu: int | None = None) -> dict:
    from app.models.manager import ModelManager

    manager = ModelManager.existing()
    return {"evicted": manager.evict(gpu=gpu) if manager else None}


def evict_other_workers(hostname: str, gpu: int | None = None) -> None:
    """Ask every other worker to unload what it holds on ``gpu``, and wait for their replies."""
    control = celery_app.control
    alive = [name for reply in control.ping(timeout=1.0) for name in reply]
    others = [name for name in alive if name != hostname]
    if not others:
        return
    replies = control.broadcast(
        "evict_models",
        arguments={"gpu": gpu},
        destination=others,
        reply=True,
        limit=len(others),
        timeout=EVICT_TIMEOUT_SECONDS,
    )
    if len(replies or []) < len(others):
        logger.warning("Not every worker answered the eviction request: %s", replies)
