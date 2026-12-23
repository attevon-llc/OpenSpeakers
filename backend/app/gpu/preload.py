"""Load the kept standby models when their worker starts, not on their first request."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from celery import Celery
from kombu.exceptions import OperationalError as BrokerError
from sqlalchemy.exc import SQLAlchemyError

from app.core.registry import get_registry
from app.services.model_settings import read_overrides, resolve

logger = logging.getLogger(__name__)

# By name: the task's module imports core.celery, which imports this one.
_LOAD_TASK = "app.tasks.residency_tasks.load_model"


def preload_kept(app: Celery, queues: Iterable[str]) -> None:
    """Queue a load of each standby model of ``queues`` that is enabled and kept loaded.

    Only standby models: loading any other takes the GPU lease and unloads other workers'
    models. The load is the usual task, so the stored settings and the lease rules apply, and
    it passes no keep_alive: the setting keeps the model, and turning it off still works.
    """
    served = set(queues)
    standby = [s for s in get_registry().values() if s.standby and s.queue in served]
    if not standby:
        return
    try:
        rows = read_overrides()
        for spec in standby:
            wanted = resolve(spec, rows)
            if wanted.enabled and wanted.keep_loaded:
                app.send_task(_LOAD_TASK, args=[spec.id, None], queue=spec.queue)
    except (SQLAlchemyError, BrokerError):
        logger.warning("Could not preload the kept models; they load on first use", exc_info=True)
