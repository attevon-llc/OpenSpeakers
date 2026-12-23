---
description: What OpenSpeakers is, what it does and where to start.
---

# Introduction

OpenSpeakers is a self-hosted text to speech and voice cloning application. It runs open speech
models on your own NVIDIA GPU and gives you a web UI, an async job queue and an
OpenAI-compatible API that other applications can use.

<Screenshot name="tts.png" alt="The speech page: model picker, voice picker, text box and audio player" caption="The speech page (version 0.2; the current interface differs)" />

## What it does

| Page in the web UI | What it is for |
| --- | --- |
| [Speech](../guides/speech.md) | Text to speech, short text or a script with up to 4 speakers |
| [Batch](../guides/batch.md) | Up to 100 lines at once, downloaded as a ZIP |
| [Compare](../guides/compare.md) | One text through several models |
| [Change voice](../guides/change-voice.md) | Say a recording in a saved voice, or replace words in it |
| [Transcribe](../guides/transcribe.md) | Audio file or recording to text |
| [Voices](../guides/voice-cloning.md) | Clone and manage saved voices |
| [Models](../guides/models-page.md) | Load, unload and configure models |

Other applications use the [OpenAI-compatible API](../api-reference/openai-compatible.md), for
example [Open WebUI](../guides/open-webui.md).

## Models

The registry holds 11 default models and their optional variants. See [Models](../models/overview.md)
for memory needs, languages and licences. Several models are licensed for non-commercial use only.

## Where to start

1. Check the [requirements](requirements.md).
2. Install [from source](build-from-source.md) or [from published images](install.md).
3. [Download models](download-models.md), starting with the smallest set.
4. Make your [first speech](first-speech.md) and your [first cloned voice](first-cloned-voice.md).

:::warning

The web UI and the `/api` routes have no authentication. Run OpenSpeakers on a trusted network only.
See [Security](../operations/security.md).

:::

Only clone voices you have permission to use.
