---
description: Turn an audio file or a recording into text.
---

# Transcribe

The **Transcribe** page (`/transcribe`) turns speech into text with faster-whisper on the
`worker-asr` container.

1. Drop an audio file (up to `MAX_UPLOAD_MB`, 50 MB unless you change it) or record one.
2. Leave the language on **Detect**, or choose it.
3. Read the text and the timed segments.

It needs the `asr` model:

```bash
./scripts/download-models.sh --models asr
docker compose restart
```

The transcriber runs on the CPU by default with the `small` model. See
[Advanced settings](../configuration/advanced.md) to change the size, move it to the GPU or use a
remote transcription service.

## From the API

Use `POST /v1/audio/transcriptions` from other applications (see the
[OpenAI-compatible API](../api-reference/openai-compatible.md)); the web UI uses
`POST /api/transcriptions`.

At most eight requests wait for a worker at once, over both routes and the voice similarity test.
Further ones are answered `503` with a `Retry-After` header: send them again after that many
seconds.
