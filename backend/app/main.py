"""OpenSpeakers FastAPI application entry point.

Production-quality setup:
  - Request ID tracking (X-Request-ID header)
  - Structured error responses
  - CORS with explicit origin list
  - Health check at /health (Docker-compatible)
  - Alembic migrations on startup
  - Graceful shutdown
  - WebSocket endpoint for real-time job progress
"""

from __future__ import annotations

import logging
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.endpoints.openai_compat import router as openai_compat_router
from app.api.endpoints.system import router as system_router
from app.api.router import api_router
from app.api.websockets import ws_router
from app.core.config import settings
from app.middleware.request_id import RequestIDMiddleware

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting OpenSpeakers backend (env=%s)", settings.ENVIRONMENT)

    # Run DB migrations. A failure here means the DB is unreachable or the schema
    # is broken — continuing would just produce cryptic ORM errors on the first
    # query. Fail fast so the container restart loop surfaces the problem.
    try:
        from app.db.migrations import run_migrations

        run_migrations()
    except Exception:
        logger.exception("Migration failed — refusing to start with an inconsistent DB")
        raise

    # Ensure audio output directory exists
    from pathlib import Path

    Path(settings.AUDIO_OUTPUT_DIR).mkdir(parents=True, exist_ok=True)

    # Surface models that will silently route to the default "tts" queue because
    # they lack a QUEUE_MAP entry. Not fatal — the default queue is valid — but a
    # missing entry usually means a new model was added and the routing wasn't
    # updated to match the worker that actually has its deps installed.
    from app.api.endpoints.tts import QUEUE_MAP
    from app.models.manager import ModelManager

    registered = set(ModelManager.get_instance().registered_ids)
    unrouted = sorted(m for m in registered if m not in QUEUE_MAP)
    if unrouted:
        logger.warning(
            "Models without explicit QUEUE_MAP entry (falling back to 'tts' queue): %s",
            ", ".join(unrouted),
        )
    stale = sorted(set(QUEUE_MAP) - registered)
    if stale:
        logger.warning(
            "QUEUE_MAP has entries for unregistered models: %s",
            ", ".join(stale),
        )

    logger.info("OpenSpeakers backend ready")
    yield
    logger.info("OpenSpeakers backend shutting down")


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="OpenSpeakers",
    description="Unified TTS and voice cloning API — VibeVoice, Fish Speech, Qwen3, Kokoro",
    version=__version__,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

# ── Middleware ─────────────────────────────────────────────────────────────────

app.add_middleware(RequestIDMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


# ── Exception handlers ────────────────────────────────────────────────────────


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.detail,
            "status_code": exc.status_code,
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
    logger.warning("ValueError in %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=422,
        content={
            "error": str(exc),
            "status_code": 422,
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception(
        "Unhandled exception [request_id=%s] %s %s",
        request_id,
        request.method,
        request.url.path,
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "status_code": 500,
            "request_id": request_id,
        },
    )


# ── Request timing middleware (simple) ───────────────────────────────────────


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    t = time.monotonic()
    response = await call_next(request)
    elapsed_ms = int((time.monotonic() - t) * 1000)
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    return response


# ── Routes ────────────────────────────────────────────────────────────────────

# System routes at root (health check for Docker)
app.include_router(system_router)

# REST API under /api
app.include_router(api_router)

# WebSocket routes (no /api prefix — proxied separately in nginx)
app.include_router(ws_router)

# OpenAI-compatible API (mounted at root so /v1/audio/speech works)
app.include_router(openai_compat_router)
