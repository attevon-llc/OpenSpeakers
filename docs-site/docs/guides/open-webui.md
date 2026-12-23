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
AUDIO_TTS_OPENAI_API_KEY=<API_TOKEN from OpenSpeakers' .env>
AUDIO_TTS_MODEL=tts-1
AUDIO_TTS_VOICE=alloy
```

For speech to text:

```text
AUDIO_STT_ENGINE=openai
AUDIO_STT_OPENAI_API_BASE_URL=http://<openspeakers-host>:8080/v1
AUDIO_STT_OPENAI_API_KEY=<API_TOKEN from OpenSpeakers' .env>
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

While `API_TOKEN` is set in OpenSpeakers, `/v1` requires `Authorization: Bearer <token>`, so Open
WebUI needs it as its API key. The [setup script](../getting-started/install.md) and the
[offline installer](../operations/offline-install.md) generate one; read it from the install folder:

```bash
grep '^API_TOKEN=' .env
```

In a build from source it is empty until you set it, and any text then works as the key. It does not
protect the web UI or `/api`: see [Security](../operations/security.md).

Open WebUI reads these [environment variables](https://docs.openwebui.com/reference/env-configuration)
as `ConfigVar` settings: once it has stored a value of its own, change the key in its admin audio
settings instead.

The **Settings** page of OpenSpeakers has a **Connect an app** card with a base URL, the Open WebUI
environment and a test command. It builds them from the web UI's address, which forwards `/v1` to
the API, so they use port 5200; port 8080 reaches the API directly.
