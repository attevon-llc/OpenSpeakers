from __future__ import annotations

import logging

from celery import Celery
from celery.signals import celeryd_after_setup, worker_ready
from kombu import Queue

from app.core.config import settings
from app.core.registry import ASR_QUEUE, SCORING_QUEUE, queue_names
from app.gpu import preload, presence

logger = logging.getLogger(__name__)

celery_app = Celery(
    "open_speakers",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.tts_tasks",
        "app.tasks.residency_tasks",
        "app.tasks.eval_tasks",
        "app.tasks.asr_tasks",
        "app.gpu.control",  # registers the eviction remote control command
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # Keep results for 24 hours
    result_expires=86400,
    # Worker settings
    worker_prefetch_multiplier=1,  # Don't prefetch — one task at a time (GPU)
    task_acks_late=True,  # Ack after completion for reliability
    task_reject_on_worker_lost=True,
    # An unacknowledged task is redelivered after this, so it must outlast the longest script.
    # https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html#visibility-timeout
    broker_transport_options={"visibility_timeout": 6 * 3600},
    # One queue per worker image (configs/models.yaml) plus transcription.
    task_queues=[Queue(name) for name in [*queue_names(), ASR_QUEUE]],
    # Default routes (overridden at dispatch time for model-specific routing)
    task_routes={
        "app.tasks.tts_tasks.generate_tts": {"queue": "tts"},
        "app.tasks.tts_tasks.clone_voice": {"queue": "tts"},
        "eval.compute_similarity": {"queue": SCORING_QUEUE},
        "eval.reference_similarity": {"queue": SCORING_QUEUE},
        # Reference-audio auto-transcription runs on the dedicated worker-asr
        # container (CPU by default; flip to GPU via WHISPER_DEVICE).
        "asr.transcribe_reference": {"queue": "tts.asr"},
        "asr.align_reference": {"queue": "tts.asr"},
        "asr.transcribe_upload": {"queue": "tts.asr"},
        "asr.transcribe_clip": {"queue": "tts.asr"},
    },
    task_queues_max_priority=10,
    task_default_queue="tts",
    task_default_priority=5,
)


@celeryd_after_setup.connect
def fail_orphaned_jobs_of(instance, **_kwargs) -> None:
    """One worker serves each queue, so a job still running on ours at start has no owner.
    https://docs.celeryq.dev/en/stable/userguide/signals.html#celeryd-after-setup
    """
    # Imported here: the task modules import this one.
    from app.core.database import SessionLocal
    from app.services.jobs import fail_orphaned_jobs

    with SessionLocal() as db:
        fail_orphaned_jobs(db, set(instance.app.amqp.queues.consume_from))


@worker_ready.connect
def announce_queues(sender, **_kwargs) -> None:
    """Tell the API these queues have a worker, then load the models it keeps.
    ``sender`` is the worker's consumer. Only workers send this signal, never the API.
    https://docs.celeryq.dev/en/stable/userguide/signals.html#worker-ready
    """
    queues = sender.app.amqp.queues.consume_from
    presence.start_heartbeat(queues)
    preload.preload_kept(sender.app, queues)
    if SCORING_QUEUE in queues:  # voiceprints for voices that have none (eval_tasks, by name)
        sender.app.send_task("eval.backfill_voiceprints", queue=SCORING_QUEUE)
