---
description: Use OpenSpeakers for speech in Open WebUI through the OpenAI-compatible API.
---

# Using with Open WebUI

[Open WebUI](https://docs.openwebui.com/) can use OpenSpeakers for text to speech and speech to
text through the [`/v1` API](../api-reference/openai-compatible.md).

## Settings

In Open WebUI's audio settings, or as its environment:

```text
AUDIO_TTS_ENGINE=openai
AUDIO_TTS_OPENAI_API_BASE_URL=http://<openspeakers-host>:8080/v1
AUDIO_TTS_OPENAI_API_KEY=<API_TOKEN, or any text if none is set>
AUDIO_TTS_MODEL=tts-1
AUDIO_TTS_VOICE=alloy
```

For speech to text:

```text
AUDIO_STT_ENGINE=openai
AUDIO_STT_OPENAI_API_BASE_URL=http://<openspeakers-host>:8080/v1
AUDIO_STT_OPENAI_API_KEY=<API_TOKEN, or any text if none is set>
AUDIO_STT_MODEL=whisper-1
```

Speech needs `kokoro` downloaded and `worker-kokoro` running (`tts-1` is an alias for Kokoro).
Transcription needs `asr` and `worker-asr`.

`AUDIO_TTS_VOICE` can also be a built-in voice or a saved voice's name.

## A shared Docker network

If both run on the same Docker host, they can talk over a network without going through the host
port.

1. Find Open WebUI's network with `docker network ls`.
2. In `.env` set `OPENWEBUI_NETWORK` to its name and append `docker-compose.openwebui.yml` to
   `COMPOSE_FILE`, for example
   `COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml:docker-compose.openwebui.yml`.
3. Run `docker compose up -d`.

The base URL is then `http://openspeakers-api:8080/v1`.

## Host names

Open WebUI calls the API from its server, so it can use any address that reaches OpenSpeakers. A
**browser** is stricter: to open the web UI or the API by a host name, list the name in
`ALLOWED_HOSTS` (see [Browser access](../api-reference/overview.md#browser-access)).

## Token

Set `API_TOKEN` in OpenSpeakers to require `Authorization: Bearer <token>` on `/v1`. It does not
protect the web UI or `/api`: see [Security](../operations/security.md).

The **Settings** page of OpenSpeakers has a **Connect an app** card with a base URL, the Open WebUI
environment and a test command. It builds them from the web UI's address, which forwards `/v1` to
the API, so they use port 5200; port 8080 reaches the API directly.
