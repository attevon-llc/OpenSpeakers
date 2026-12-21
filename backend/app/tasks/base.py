"""Base class of the tasks that use the GPU."""

from __future__ import annotations

from celery import Task


class TTSTask(Task):
    """Lazily initialises the ModelManager once per worker process."""

    _manager = None

    @property
    def manager(self):
        if self._manager is None:
            from app.models.manager import ModelManager

            self._manager = ModelManager.get_instance()
        return self._manager
