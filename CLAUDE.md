# OpenSpeakers

Unified TTS and voice cloning app: 11 open-source models with GPU hot-swap, async job queue, real-time
streaming, SvelteKit UI. Plan: `docs/PLAN.md`; competitor analysis: `docs/MARKET_RESEARCH.md`; model inventory, licences, VibeVoice history and where weights live: `docs/MODELS.md`.
Stack: SvelteKit 2 + Svelte 5 + Tailwind (5200), FastAPI + SQLAlchemy 2 + Alembic (8080), Celery + Redis,
PostgreSQL. Swagger at <http://localhost:8080/docs>. Postgres and Redis publish on 127.0.0.1 only.
Public user docs are the Docusaurus site in `docs-site/`; change them with the behaviour they describe.

## Design decisions

- `configs/models.yaml` is the one model registry (class, queue, tier, VRAM, voices, params, aliases,
  `requires`), read by the API and the workers through `backend/app/core/registry.py`. Routing is
  `queue_for()`; a model is listed only if enabled, allowed by `ENABLED_MODELS`, and its `requires`
  globs are in the store (checked once per process). The UI draws its controls from `/api/models`.
- `ModelManager` (`backend/app/models/manager.py`) is one per worker process and holds one model. A
  per-GPU Redis lease (`backend/app/gpu/lease.py`) covers load and generate, shared by the workers on that
  card; the holder asks the others to evict. A standby model that is kept loaded (Kokoro) skips the lease.
  Idle models unload after `MODEL_IDLE_TIMEOUT` or the request's `keep_alive`; kept ones stay. Stored
  per-model settings (`services/model_settings.py`: GPU, enabled, keep loaded, timeout, cap) are read
  before every load. A session over `MAX_GENERATION_SECONDS` kills the worker.
- Only Celery workers load models; the backend uses NVML for statistics and never touches CUDA.
  State for the UI is published to Redis (`gpu/state.py`).
- One container and queue per model group: `worker-kokoro` `tts.kokoro`, `worker` `tts` (VibeVoice),
  `worker-fish`, `-qwen3`, `-orpheus`, `-dia`, `-f5` (also Chatterbox, CosyVoice, Parler), `-asr`; each has
  `backend/Dockerfile.worker[-name]` (kokoro shares the main one). All GPU images start from
  `backend/Dockerfile.base-gpu` (no flash-attn; models use sdpa). Their Python environments are locked
  (`scripts/lock-worker-requirements.sh`).
- `worker-asr` is CPU-only by default (`WHISPER_MODEL=small`); a commented block in
  `docker-compose.gpu.yml` moves it to the GPU. Voice creation dispatches `transcribe_reference`, or
  `align_reference` when a transcript was typed.
- Weights: `MODEL_STORE_DIR` mounted read-only at `/models` with `HF_HUB_OFFLINE=1`;
  `scripts/download-models.sh` is the only downloader (the similarity scorer's first run excepted).
- `/v1` is in `api/endpoints/openai_compat.py` (aliases come from the registry, token from `API_TOKEN`);
  `docs/API.md` is its guide. `/api/tts/script` takes up to 4 speakers, `/api/tts/batch` up to 100 lines.
- Job WebSocket messages `/ws/jobs/{id}` by `type`: `status`, `progress` (`step` is `model_loading` or
  `generating`), `audio_chunk`, `complete`, `error` (`api/websockets.py`). Cancel (`DELETE /api/tts/jobs/{id}`) marks the job and revokes the Celery task.
- PostgreSQL 18 from `docker/postgres` (pgvector + VectorChord, runs as uid 999). Voiceprints and job
  scores are rows (`voice_embeddings`, `job_embeddings`, `app/db/embeddings.py`), never files;
  `/api/voices/{id}/similar` is a vector query. `scripts/db/upgrade-postgres-18.sh` moves a 17 volume.
- `middleware/origin_guard.py` refuses cross-site writes and WebSockets, and any request naming a
  public host not in `ALLOWED_HOSTS`; LAN names (no dot, `.local`, `.lan`...) and IPs always pass.
- Runtime images hold only what runs; tests and lint tools are in `backend/Dockerfile`'s `dev` stage
  (the overlay builds it). `scripts/release/check_image_contents.sh` checks built images.

## Adding a model

1. `backend/app/models/<name>.py` implementing `TTSModelBase` (`backend/app/models/base.py`; copy
   `kokoro.py` for the shape). Import ML libraries inside `load()`.
2. Add the entry to `configs/models.yaml` (its header documents every key), with a `requires` glob
   for its weights as `download-models.sh` stores them: a model is listed only once they are there.
3. Add its id to `scripts/download-models.sh`, and to `CLONING_MODELS` in `scripts/test_all_models.py`
   if it clones.
4. New dependencies: the worker's `requirements-worker-*.txt`, then re-lock. A new worker also needs a
   Dockerfile, a compose service with its queue, and entries in the prod, offline, gpu, multigpu and
   override compose files.

## Commands

- `docker compose up -d` (`COMPOSE_FILE` in `.env` picks the files); without a GPU:
  `docker compose up postgres redis backend frontend`.
- Tests need the development overlay (`docker-compose.override.yml` in `COMPOSE_FILE`; it builds the
  `dev` image and mounts the checkout), as does `./openspeakers.sh test`:
  `docker compose exec backend pytest tests/ -v`. Smoke: `python3 scripts/test_all_models.py`.
  Cloning scores: `scripts/cloning_eval/run.sh`.
- Migrations apply on backend startup; new one:
  `docker compose exec backend alembic revision --autogenerate -m "description"`.
- Frontend check: `docker compose exec frontend npm run check`, or on the host after
  `npm ci --prefix frontend` (the pre-push hook does this).
- One worker: `docker compose up -d --build worker-orpheus`, `docker compose logs -f worker-orpheus`.
- Hooks: `.venv/bin/pre-commit run --all-files`, and again with `--hook-stage pre-push`.
- Release: `scripts/test/round.sh --expect-head <sha>` (every tier, image gate, fresh install; never tags),
  then tag, `scripts/docker_push.sh X.Y.Z`, GitHub release last (`docs-site/docs/developer-guide/releasing.md`).

## Environment

Non-obvious settings only; the rest is in `.env.example` and compose.

- `GPU_DEVICE_ID` is the default card; `ALLOWED_GPUS` bounds what the stack may use (more than one needs
  `docker-compose.multigpu.yml`). `GPU_DEVICE_ID_<GROUP>` places a worker's automatic models.
- `HF_TOKEN` is read by `download-models.sh` from the shell, for gated models (Orpheus).
- `F5_TTS_AUTO_TRANSCRIBE=false` makes F5-TTS raise instead of using its built-in Whisper.
- `WHISPER_COMPUTE_TYPE`: `int8` on CPU, `int8_float16` on GPU.

## Known limitations

- Qwen3 streaming is forced to `non_streaming_mode=True`: its `False` mode only simulates streaming
  text input, not true PCM streaming.
