# OpenSpeakers

Unified TTS and voice cloning app: 11 open-source models with GPU hot-swap, async job queue, real-time
streaming, SvelteKit UI. Plan: `docs/PLAN.md`; competitor analysis: `docs/MARKET_RESEARCH.md`; model inventory, licences, VibeVoice history and where weights live: `docs/MODELS.md`.
Stack: SvelteKit 2 + Svelte 5 + Tailwind (5200), FastAPI + SQLAlchemy 2 + Alembic (8080), Celery + Redis,
PostgreSQL. Swagger at http://localhost:8080/docs. Postgres and Redis publish on 127.0.0.1 only.

## Design decisions

- `ModelManager` (`backend/app/models/manager.py`) is a singleton that holds one model in VRAM:
  `load_model(id)` unloads the current model + `torch.cuda.empty_cache()`, GPU access is serialized by a
  `threading.Lock` (Celery concurrency=1), a 60 s idle timer unloads non-standby models, and `standby: true`
  models (Kokoro) stay loaded. Only Celery workers load models; the FastAPI backend never touches the GPU.
- One container and one Celery queue per model group (`worker-kokoro` is `tts.kokoro`, `worker` is `tts`
  for VibeVoice, `worker-fish`, `-qwen3`, `-orpheus`, `-dia`, `-f5`, `-asr`; each has
  `backend/Dockerfile.worker[-name]`). `QUEUE_MAP` in `backend/app/api/endpoints/tts.py` is the single
  source of truth for model-to-queue routing.
- `worker-asr` is CPU-only by default (`WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE_TYPE=int8`,
  `WHISPER_MODEL=small`); a commented block in `docker-compose.gpu.yml` opts it into GPU. Task
  `asr.transcribe_reference` is dispatched from the voices POST whenever a profile has no manual transcript.
- Secondary workers inherit `backend/Dockerfile.base-gpu` (torch 2.10.0+cu128). flash-attn is not in it
  (needs nvcc at build time, absent from python:3.12-slim); the main worker uses a separate base with
  flash-attn pre-built, secondary workers fall back to sdpa.
- OpenAI compat: `POST /v1/audio/speech` maps `tts-1` to Kokoro and `tts-1-hd` to Orpheus 3B.
- Job WebSocket events `/ws/jobs/{id}`: `queued`, `loading`, `generating`, `audio_chunk`, `complete`,
  `failed`. Cancel (`DELETE /api/tts/jobs/{id}`) revokes via `celery_app.control.revoke` using
  `TTSJob.celery_task_id`. `POST /api/tts/batch` takes up to 100 lines.
- Voice-cloning internals, reference-audio defaults and the voice-id gotchas:
  `.claude/rules/voice-cloning.md` (loads when touching models, tasks or eval).

## Adding a model

1. `backend/app/models/<name>.py` implementing `TTSModelBase` (`backend/app/models/base.py`; copy a
   small existing model such as `kokoro.py` for the shape).
2. Register it in `ModelManager._register_defaults()` and add an entry to `configs/models.yaml`.
3. If it needs its own worker: `backend/Dockerfile.worker-<name>`, a compose service with its queue, and
   a `QUEUE_MAP` entry.

## Commands

- `docker compose up -d` (`COMPOSE_FILE` in `.env` auto-loads gpu + override); lightweight:
  `docker compose up postgres redis backend frontend`.
- Tests: `docker compose exec backend pytest tests/ -v`. Smoke all models: `python3 scripts/test_all_models.py`.
- Migrations apply on backend startup; new one:
  `docker compose exec backend alembic revision --autogenerate -m "description"`.
- Frontend type check must run in the container (rollup native binding): `docker compose exec frontend npm run check`.
- One worker: `docker compose up -d --build worker-orpheus`, `docker compose logs -f worker-orpheus`.

## Environment

Non-obvious settings only; the rest is in `.env.example` and compose.
- `GPU_DEVICE_ID` (default 0) applies to all workers; `HF_TOKEN` is required for gated models (Orpheus 3B).
- `AUTO_TRANSCRIBE_REFERENCES` (true) is the master switch for reference auto-transcription;
  `F5_TTS_AUTO_TRANSCRIBE=false` makes F5-TTS raise instead of using its built-in Whisper.
- `WHISPER_COMPUTE_TYPE`: `int8` on CPU, `int8_float16` on GPU.

## Known limitations

- Qwen3 streaming is forced to `non_streaming_mode=True`: its `False` mode only simulates streaming
  text input, not true PCM streaming.
