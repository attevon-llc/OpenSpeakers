---
description: The services, the queues and the path of a request.
---

# Architecture overview

```mermaid
flowchart LR
  browser[Browser] --> ui["frontend<br/>SvelteKit, port 5200"]
  app[Other apps] --> api
  ui --> api["backend<br/>FastAPI, port 8080"]
  api --> db[(PostgreSQL)]
  api --> redis[(Redis)]
  redis --> workers["GPU workers<br/>one per model group"]
  redis --> asr["worker-asr<br/>faster-whisper"]
  workers --> redis
  workers --> db
  workers --> store[/"model store<br/>read-only"/]
  workers --> audio[/audio output/]
  api --> audio
```

| Service | Role |
| --- | --- |
| `frontend` | The web UI, served by nginx, which forwards `/api`, `/v1` and `/ws` to the backend. With the development overlay, Vite |
| `backend` | FastAPI: the REST, `/v1` and WebSocket APIs; runs database migrations at start. Loads no models and never uses CUDA; it reads GPU statistics through NVML |
| `postgres` | Jobs, batches, saved voices, their voiceprints and model settings. PostgreSQL 18 with pgvector and VectorChord, built from `docker/postgres` |
| `redis` | Celery broker and results, job progress events, GPU leases, model state and worker presence |
| `worker*` | One container and queue per model group; only workers load models |

PostgreSQL and Redis are published on `127.0.0.1` only.

## Queues

| Container | Celery queue | Models |
| --- | --- | --- |
| `worker-kokoro` | `tts.kokoro` | Kokoro; also similarity scoring and voiceprints |
| `worker` | `tts` | VibeVoice |
| `worker-fish` | `tts.fish-speech` | Fish Audio |
| `worker-qwen3` | `tts.qwen3` | Qwen3 TTS |
| `worker-orpheus` | `tts.orpheus` | Orpheus |
| `worker-dia` | `tts.dia` | Dia |
| `worker-f5` | `tts.f5-tts` | F5-TTS, Chatterbox, CosyVoice 2, Parler |
| `worker-asr` | `tts.asr` | faster-whisper (CPU by default) |

Each worker runs one task at a time. Every GPU image starts from `backend/Dockerfile.base-gpu`, and
each worker's Python environment is locked.

## A request

```mermaid
sequenceDiagram
  participant C as Client
  participant A as backend
  participant R as Redis
  participant W as worker
  participant D as PostgreSQL
  C->>A: POST /api/tts/generate
  A->>D: create job (pending)
  A->>R: queue task on the model's queue
  A-->>C: 202 job_id
  C->>A: WebSocket /ws/jobs/{job_id}
  W->>R: take task
  W->>D: job running
  W->>R: GPU lease, load model
  W->>R: progress and audio chunks
  R-->>A: events
  A-->>C: events
  W->>D: job complete
  W->>R: complete
  C->>A: GET /api/tts/jobs/{job_id}/audio
```

`/v1/audio/speech` follows the same path, but the backend waits for the job and answers with the
audio.

## Voiceprints

The scoring worker turns a clip into a voiceprint, 192 numbers from the SpeechBrain ECAPA speaker
model, and keeps it in the database: one per saved voice (`voice_embeddings`), made when the voice
is saved, and one per cloned job's output (`job_embeddings`), made when the job is scored. A job's
similarity score is the cosine of the two. "Sounds like" in a voice's drawer
(`GET /api/voices/{id}/similar`) asks PostgreSQL for the nearest voiceprints through a VectorChord
index. At start the scoring worker gives every voice without a voiceprint one, importing the `.npy`
files older releases wrote.

## The model registry

`configs/models.yaml` is the one list of models: class, queue, tier, GPU memory, voices, parameters,
aliases and the weight files each needs. The API and the workers read it through
`backend/app/core/registry.py`, and the web UI draws its controls from `GET /api/models`. A model is
listed only if it is enabled, allowed by `ENABLED_MODELS` and its required files are in the model
store.

See [the model manager](model-manager.md) for loading, GPU sharing and offline workers.
