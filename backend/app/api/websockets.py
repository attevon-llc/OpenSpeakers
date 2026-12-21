"""WebSocket endpoints for real-time updates.

Endpoints:
  /ws/jobs/{job_id} — Real-time TTS job progress
  /ws/gpu           — GPU stats push (every 5 seconds)

Job progress architecture:
  1. Client submits POST /api/tts/generate -> gets job_id
  2. Client immediately connects to ws://<host>/ws/jobs/<job_id>
  3. FastAPI WS handler subscribes to Redis pub/sub channel "job:<job_id>"
  4. Celery worker publishes progress events to that channel
  5. WS handler forwards events to the client in real time
  6. On complete/error the WS closes cleanly

Progress event schema (JSON):
  { "type": "progress",  "step": "model_loading", "percent": 45, "eta_seconds": 12 }
  { "type": "progress",  "step": "generating",    "percent": 72, "eta_seconds": 3  }
  { "type": "complete",  "job_id": "...", "audio_url": "/api/tts/jobs/.../audio", "duration": 4.2 }
  { "type": "error",     "message": "..." }
  { "type": "status",    "status": "running", "detail": "Loading VibeVoice 0.5B..." }

GPU stats event schema (JSON):
  { "type": "gpu_stats", "gpu": { ... }, "current_model": "kokoro" }
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.websockets import WebSocketState

from app.api.endpoints.system import gpu_stats
from app.core import database
from app.core.config import settings
from app.db.models import JobStatus, TTSJob
from app.gpu.state import current_model, read_states
from app.services.events import job_channel

logger = logging.getLogger(__name__)

ws_router = APIRouter()

_POLL = 0.2
_RECHECK_SECONDS = 5


def _terminal_event(job_id: uuid.UUID) -> dict | None:
    """The closing event of a job that has ended, or None while it has not."""
    with database.SessionLocal() as db:
        job = db.get(TTSJob, job_id)
        if job is None:
            return {"type": "error", "message": "Job not found"}
        if job.status == JobStatus.COMPLETE:
            return {
                "type": "complete",
                "job_id": str(job_id),
                "audio_url": f"/api/tts/jobs/{job_id}/audio",
                "duration": job.duration_seconds,
            }
        if job.status == JobStatus.FAILED:
            return {"type": "error", "message": job.error_message or "Job failed"}
        if job.status == JobStatus.CANCELLED:
            return {"type": "error", "message": "Job cancelled"}
    return None


@ws_router.websocket("/ws/jobs/{job_id}")
async def job_progress_ws(websocket: WebSocket, job_id: str) -> None:
    """Stream real-time progress updates for a TTS job."""
    await websocket.accept()

    # Validate job_id
    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        await websocket.send_json({"type": "error", "message": "Invalid job ID"})
        await websocket.close(code=1008)
        return

    redis_client = aioredis.from_url(settings.CELERY_BROKER_URL, decode_responses=True)
    pubsub = redis_client.pubsub()
    try:
        # Subscribe before reading the row, or an end published in between is lost.
        try:
            await pubsub.subscribe(job_channel(job_id))
        except aioredis.RedisError as exc:
            logger.warning("No live events for job %s: %s", job_id, exc)
        event = await run_in_threadpool(_terminal_event, job_uuid)
        if event is None:
            await websocket.send_json(
                {"type": "status", "status": "pending", "detail": "Job queued, waiting for worker…"}
            )
        idle = 0.0
        while event is None and websocket.client_state == WebSocketState.CONNECTED:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=_POLL)
            if message is None:
                idle += _POLL
                if idle >= _RECHECK_SECONDS:  # a dead worker publishes nothing
                    idle = 0.0
                    event = await run_in_threadpool(_terminal_event, job_uuid)
                await asyncio.sleep(0)
                continue
            data = json.loads(message["data"])
            if data.get("type") in ("complete", "error"):
                event = data
            else:
                await websocket.send_json(data)
        if event is not None:
            await websocket.send_json(event)
    except WebSocketDisconnect:
        logger.debug("WebSocket disconnected for job %s", job_id)
    except Exception:
        logger.exception("WebSocket error for job %s", job_id)
        with contextlib.suppress(Exception):
            await websocket.send_json({"type": "error", "message": "Internal server error"})
    finally:
        with contextlib.suppress(aioredis.RedisError):
            await pubsub.aclose()
            await redis_client.aclose()
        if websocket.client_state == WebSocketState.CONNECTED:
            await websocket.close()


def _build_gpu_stats_payload() -> dict:
    return {
        "type": "gpu_stats",
        "gpu": gpu_stats(settings.GPU_DEVICE_ID),
        "current_model": current_model(read_states()),
    }


_GPU_PUSH_INTERVAL_SECONDS = 5


@ws_router.websocket("/ws/gpu")
async def gpu_stats_ws(websocket: WebSocket) -> None:
    """Push GPU stats to the client every 5 seconds.

    On connect, sends current stats immediately, then updates periodically.
    The client can close the connection at any time.
    """
    await websocket.accept()
    logger.info("GPU stats WebSocket connected from %s", websocket.client)

    try:
        loop = asyncio.get_running_loop()

        # Send initial stats immediately
        payload = await loop.run_in_executor(None, _build_gpu_stats_payload)
        await websocket.send_json(payload)

        # Periodic updates
        while True:
            await asyncio.sleep(_GPU_PUSH_INTERVAL_SECONDS)

            if websocket.client_state != WebSocketState.CONNECTED:
                break

            payload = await loop.run_in_executor(None, _build_gpu_stats_payload)
            await websocket.send_json(payload)

    except WebSocketDisconnect:
        logger.debug("GPU stats WebSocket disconnected")
    except Exception:
        logger.exception("GPU stats WebSocket error")
    finally:
        if websocket.client_state == WebSocketState.CONNECTED:
            await websocket.close()
        logger.debug("GPU stats WebSocket closed")
