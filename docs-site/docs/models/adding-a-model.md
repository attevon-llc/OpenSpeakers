---
description: The files to change to add a new TTS model.
---

# Adding a model

1. **Model class.** Add `backend/app/models/<name>.py` implementing `TTSModelBase`
   (`backend/app/models/base.py`); `kokoro.py` shows the shape. Import machine learning libraries
   inside `load()`, not at module level.
2. **Registry entry.** Add the model to `configs/models.yaml`, whose header documents every key.
   Give it a `requires` glob for its weights as the downloader stores them: the model is listed only
   once those files are there.
3. **Downloader.** Add its id to `scripts/download-models.sh`. If it clones voices, also add it to
   `CLONING_MODELS` in `scripts/test_all_models.py`.
4. **Dependencies.** Add them to the worker's `backend/requirements-worker-*.txt` and re-lock with
   `scripts/lock-worker-requirements.sh`.

A new worker also needs a Dockerfile (`backend/Dockerfile.worker-<name>`), a compose service with
its queue, and entries in `docker-compose.prod.yml`, `docker-compose.offline.yml`,
`docker-compose.gpu.yml`, `docker-compose.multigpu.yml` and `docker-compose.override.yml`.

## Registry keys worth knowing

| Key | What it does |
| --- | --- |
| `queue` | Celery queue of the worker image that can run the model |
| `tier` | `live` or `quality` |
| `vram_gb` | GPU memory estimate, used to pick a card |
| `supports_cloning`, `supports_streaming` | What the class implements |
| `voices`, `default_voice`, `openai_voices` | Built-in voices and the OpenAI voice names mapped to them |
| `aliases` | Extra names accepted by `/v1` |
| `params` | Model-specific settings the UI draws and the API checks |
| `reference_max_seconds`, `reference_min_seconds` | Reference clip limits |
| `max_chunk_chars` | Longest text of one call; longer text is split at sentence ends |
| `requires` | Globs under the model store that must all be present |

See [Testing](../developer-guide/testing.md) for how to check the result.
