---
description: The REST routes, the job lifecycle and the WebSocket events.
---

# API overview

The backend serves two APIs on port 8080:

- [`/v1`](openai-compatible.md), compatible with OpenAI's audio API. Use it from other applications.
- `/api`, which the web UI uses. It exposes everything, and it has **no authentication**.

The full request and response schemas are in Swagger at `http://localhost:8080/docs`
(also `/redoc` and `/openapi.json`). The web UI port forwards `/api`, `/v1`, `/ws`, `/docs` and
`/health` to the backend.

## Job lifecycle

Generation is asynchronous. A request creates a job, which the worker for that model picks up from
its queue.

```mermaid
stateDiagram-v2
  [*] --> pending: request accepted (202)
  pending --> running: a worker picks it up
  running --> complete
  running --> failed
  pending --> cancelled
  running --> cancelled
  complete --> [*]
  failed --> [*]
  cancelled --> [*]
```

A request for a model whose worker is not running is refused with 503. Jobs left running by a worker
that stopped are marked failed when it starts again.

```bash
curl http://localhost:8080/api/tts/generate \
  -H 'Content-Type: application/json' \
  -d '{"model_id":"kokoro","text":"Hello world"}'
# {"job_id":"...","status":"pending","message":"..."}
curl http://localhost:8080/api/tts/jobs/<job_id>
curl http://localhost:8080/api/tts/jobs/<job_id>/audio -o out.wav
```

## Speech and jobs

| Method and path | What it does |
| --- | --- |
| `POST /api/tts/generate` | Queue speech: `model_id`, `text` (up to 4096 characters), `voice_id`, `speed` (0.5 to 2), `pitch`, `language`, `output_format` (`wav`, `mp3`, `ogg`), `extra`, `keep_alive` |
| `POST /api/tts/script` | Queue a script: `model_id`, `speakers` (1 to 4), `turns` (up to 500, 20,000 characters in all) |
| `POST /api/tts/convert` | Say an uploaded recording in a saved voice (multipart) |
| `POST /api/tts/edit` | Replace a marked part of an uploaded recording (multipart) |
| `GET /api/tts/jobs` | List jobs: `page`, `page_size` (up to 100), `model_id`, `status`, `search` |
| `GET /api/tts/jobs/{job_id}` | One job |
| `GET /api/tts/jobs/{job_id}/audio` | Its audio |
| `DELETE /api/tts/jobs/{job_id}` | Cancel the job |
| `POST /api/tts/jobs/delete` | Delete up to 100 jobs: `{"ids": [...]}` |
| `POST /api/tts/batch` | Queue up to 100 lines |
| `GET /api/tts/batches/{batch_id}` | Batch progress |
| `GET /api/tts/batches/{batch_id}/zip` | Batch audio as a ZIP |
| `POST /api/transcriptions` | Transcribe an upload: `file`, `language`, `prompt` |

## Models and settings

| Method and path | What it does |
| --- | --- |
| `GET /api/models` | The listed models and their abilities |
| `GET /api/models/status` | Load state |
| `GET /api/models/{model_id}` | One model |
| `POST /api/models/{model_id}/load` | Load it (`keep_alive`) |
| `DELETE /api/models/{model_id}/load` | Unload it |
| `GET /api/models/{model_id}/settings`, `PATCH` | Per-model GPU, enabled, keep loaded, idle timeout, memory cap |
| `GET /api/settings/defaults`, `PATCH` | Default idle timeout and memory cap |
| `GET /api/gpus` | The cards the stack may use |
| `GET /api/system/info` | Server and GPU details |
| `GET /health` | `{"status": "ok"}` |

## Voices

| Method and path | What it does |
| --- | --- |
| `GET /api/voices` | Saved voices (`model_id` filters) |
| `POST /api/voices` | Save a voice: `name`, `model_id`, `reference_audio`, `reference_text` |
| `POST /api/voices/from-job` | Save a finished result: `job_id`, `name`, `model_id` |
| `GET /api/voices/builtin/{model_id}` | A model's built-in voices |
| `GET`, `PATCH`, `DELETE /api/voices/{voice_id}` | Read, edit or delete a voice |
| `GET /api/voices/{voice_id}/audio` | Its reference audio |
| `POST /api/voices/{voice_id}/transcribe` | Transcribe the reference again |
| `POST /api/voices/{voice_id}/test` | Score an uploaded clip against the voice (speaker similarity) |
| `POST /api/voices/{voice_id}/clips` | Add a further clip (up to 5, each at most 15 s) |
| `DELETE /api/voices/{voice_id}/clips/{clip_id}` | Remove a clip |

## WebSockets

### `/ws/jobs/{job_id}`

Connect after creating the job. Each message is JSON with a `type`.

| `type` | Fields | When |
| --- | --- | --- |
| `status` | `status` (`pending` or `running`), `detail` | On connect, and when a worker picks the job up |
| `progress` | `step` (`model_loading` or `generating`), `percent`, `detail` | While loading and generating |
| `audio_chunk` | `chunk_data` (base64 16-bit PCM), `chunk_index`, `sample_rate` | Models that stream |
| `complete` | `job_id`, `audio_url`, `duration`, `processing_ms` | The job finished; the socket then closes |
| `error` | `message` | The job failed or was cancelled; the socket then closes |

`processing_ms` is absent if the job had already finished when you connected.

### `/ws/gpu`

Sends a `gpu_stats` message with the default card's statistics and the loaded model, on connect and
every 5 seconds.
