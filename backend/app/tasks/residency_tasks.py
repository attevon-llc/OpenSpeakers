"""Load and unload on request. Queued on the model's own queue, so they never cut into a job."""

from __future__ import annotations

from app.core.celery import celery_app
from app.tasks.base import TTSTask


@celery_app.task(bind=True, base=TTSTask, name="app.tasks.residency_tasks.load_model")
def load_model(self: TTSTask, model_id: str, keep_alive: int | None = None) -> dict:
    hostname = self.request.hostname or ""
    # keep_alive=0 on a load request means "no TTL", not "load and unload again".
    with self.manager.session(model_id, hostname=hostname, keep_alive=keep_alive or None):
        pass
    return {"model_id": model_id, "status": "loaded"}


@celery_app.task(bind=True, base=TTSTask, name="app.tasks.residency_tasks.unload_model")
def unload_model(self: TTSTask, model_id: str) -> dict:
    return {"model_id": model_id, "unloaded": self.manager.unload(model_id)}
