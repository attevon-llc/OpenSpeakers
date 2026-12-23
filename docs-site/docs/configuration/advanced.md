---
description: Timeouts, limits, transcription and database settings.
---

# Advanced settings

[Basic settings](basic.md) covers what most installs change. These are the **advanced** block of
`.env.example`; leave a setting out to keep its default.

## Models and GPU memory

| Setting | Default | What it does |
| --- | --- | --- |
| `ENABLED_MODELS` | empty | Comma-separated model ids to make available; empty enables all |
| `MODEL_IDLE_TIMEOUT` | `300` | Seconds before an idle model unloads; `0` means never. A starting value: the UI can change it |
| `GPU_MEMORY_LIMIT_GB` | empty | GPU memory cap per worker in GB; empty means no cap. A starting value: the UI can change it |
| `GPU_DEVICE_ID_<GROUP>` | unset | Card for one worker's models. See [GPUs](gpus.md) |
| `MAX_GENERATION_SECONDS` | `900` | A load plus generation running longer than this is treated as hung: the worker exits and restarts |
| `F5_TTS_AUTO_TRANSCRIBE` | `true` | `false` makes F5-TTS fail instead of using its built-in Whisper when a transcript is missing |

## API

| Setting | Default | What it does |
| --- | --- | --- |
| `OPENAI_WAIT_SECONDS` | `300` | How long `/v1` waits for a model to load and generate before answering 504 |
| `MAX_UPLOAD_MB` | `50` | Largest uploaded file, on every route. The web UI and its nginx read the same number |
| `ALLOWED_HOSTS` | empty (the installer writes this machine's names) | Public host names the API answers to, comma-separated, without ports. `localhost`, IP addresses, names without a dot and `.local`, `.lan`, `.home`, `.home.arpa`, `.internal` names always work. See [Browser access](../api-reference/overview.md#browser-access) |
| `CORS_ALLOW_ORIGINS` | local UI addresses | Comma-separated origins, only for browser clients served from elsewhere. `*` does not allow their writes |
| `LOG_LEVEL` | `INFO` | Log level of the backend and the workers: `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |

## Transcription

The `worker-asr` container transcribes voice references and runs
[Transcribe](../guides/transcribe.md).

| Setting | Default | What it does |
| --- | --- | --- |
| `AUTO_TRANSCRIBE_REFERENCES` | `true` | `false` leaves reference transcripts for you to type |
| `WHISPER_MODEL` | `small` | faster-whisper size: `tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo`. Run `download-models.sh --models asr` after changing it |
| `WHISPER_DEVICE` | `cpu` | `cuda` to use the GPU |
| `WHISPER_COMPUTE_TYPE` | `int8` | `int8` on CPU, `int8_float16` on GPU |
| `ASR_BASE_URL` | empty | An OpenAI-compatible transcription service to use instead of the local worker |
| `ASR_API_KEY` | empty | Key for `ASR_BASE_URL` |
| `ASR_MODEL` | `whisper-1` | Model name sent to `ASR_BASE_URL` |

Moving Whisper to the GPU also needs the commented `worker-asr` line in `docker-compose.gpu.yml`,
and the image needs the cuBLAS and cuDNN libraries, which it does not include.

## Database, queue and network

| Setting | Default | What it does |
| --- | --- | --- |
| `POSTGRES_DB` | `openspeakers` | Database name |
| `POSTGRES_USER` | `openspeakers` | Database user |
| `POSTGRES_PORT` | `5432` | Host port of PostgreSQL, on `127.0.0.1` only |
| `REDIS_PORT` | `6379` | Host port of Redis, on `127.0.0.1` only |
| `OPENWEBUI_NETWORK` | unset | Existing Docker network to join, with `docker-compose.openwebui.yml`. See [Open WebUI](../guides/open-webui.md) |
| `VIBEVOICE_REPO_PATH` | `./vibevoice-repo` | The VibeVoice code the `worker` container mounts; the downloader clones it |
