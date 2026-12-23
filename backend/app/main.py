"""OpenSpeakers FastAPI application entry point.

Production-quality setup:
  - Request ID tracking (X-Request-ID header)
  - Structured error responses
  - CORS with explicit origin list, and refusal of other websites' requests
  - Health check at /health (Docker-compatible)
  - Alembic migrations on startup
  - Graceful shutdown
  - WebSocket endpoint for real-time job progress
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.endpoints.openai_compat import router as openai_compat_router
from app.api.endpoints.system import router as system_router
from app.api.router import api_router
from app.api.websockets import ws_router
from app.core.config import settings
from app.core.database import POOL_TIMEOUT_SECONDS
from app.core.registry import get_registry
from app.middleware.origin_guard import OriginGuardMiddleware
from app.middleware.request_id import RequestIDMiddleware
from app.middleware.upload_limit import UploadLimitMiddleware
from app.services.model_admin import SettingsError
from app.services.speech import SpeechError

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
    logger.info("Starting OpenSpeakers backend")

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

    # A missing or invalid model registry must stop the start, not the first request.
    logger.info("Enabled models: %s", ", ".join(get_registry()))

    # Off the request path, so the first voice upload does not wait for librosa's compile.
    from app.models import _ref_audio

    threading.Thread(target=_ref_audio.warm_up, daemon=True, name="reference-warm-up").start()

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


def _error(request: Request, status: int, message, headers=None) -> JSONResponse:
    """OpenAI's error shape under /v1; FastAPI's ``detail`` (plus context) elsewhere."""
    if request.url.path.startswith("/v1/"):
        kind = "invalid_request_error" if status < 500 else "server_error"
        content: dict = {"error": {"message": message, "type": kind, "code": None, "param": None}}
    else:
        content = {
            "detail": message,
            "error": message,
            "status_code": status,
            "request_id": getattr(request.state, "request_id", None),
        }
    return JSONResponse(status_code=status, content=content, headers=headers)


# The last one added runs first: CORS wraps the refusals of those added before it.
app.add_middleware(UploadLimitMiddleware, refuse=_error)
app.add_middleware(OriginGuardMiddleware, refuse=_error)
app.add_middleware(RequestIDMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Audio-Seconds"],
)


# ── Exception handlers ────────────────────────────────────────────────────────


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return _error(request, exc.status_code, exc.detail, exc.headers)


@app.exception_handler(SpeechError)
@app.exception_handler(SettingsError)
async def service_error_handler(request: Request, exc: SpeechError | SettingsError) -> JSONResponse:
    return _error(request, exc.status_code, exc.detail)


@app.exception_handler(PoolTimeoutError)
async def pool_timeout_handler(request: Request, _exc: PoolTimeoutError) -> JSONResponse:
    """Every database connection is busy: a short wait, then a retry, not a 500."""
    logger.warning("Database pool exhausted: %s %s", request.method, request.url.path)
    headers = {"Retry-After": str(POOL_TIMEOUT_SECONDS)}
    return _error(request, 503, "The server is busy; try again shortly", headers)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> Response:
    if not request.url.path.startswith("/v1/"):
        return await request_validation_exception_handler(request, exc)
    message = "; ".join(
        f"{'.'.join(str(part) for part in e['loc'][1:])}: {e['msg']}" for e in exc.errors()
    )
    return _error(request, 400, message)


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception(
        "Unhandled exception [request_id=%s] %s %s",
        request_id,
        request.method,
        request.url.path,
    )
    return _error(request, 500, "Internal server error")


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
