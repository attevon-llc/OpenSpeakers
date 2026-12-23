---
description: Common problems and what to check.
---

# Troubleshooting

Start with `docker compose ps` and the logs of the service involved:
`docker compose logs -f backend worker-kokoro`.

## Models

### A model is not listed

A model is listed only when all the files it needs are in the model store.

1. Check the model folder on the **Settings** page is the one you downloaded into.
2. Run `./scripts/download-models.sh --models <id>`.
3. **Restart** the backend and workers: `docker compose restart`. Each process checks the store once,
   so newly downloaded weights do not appear until then.
4. Check `ENABLED_MODELS` in `.env` is empty or contains the id.

### A model is offline, or a request answers 503 "worker is not running"

Start the model's worker, for example `docker compose up -d worker-f5`. In a source checkout add
`--build` if the image does not exist yet. A worker that stops is noticed within 30 seconds.

### The image open_speakers-worker:latest is missing

`worker-kokoro` uses the image that the `worker` service builds. Run `docker compose build worker`.

## GPU memory

### "Needs N GB; ..." or out of memory

The message says whether the card is too small, the model's memory cap is too low, or other
processes hold the memory.

- Check `nvidia-smi` for other programs using the card.
- Give the model another card on the [Models page](../guides/models-page.md), or raise its cap.
- Unload models you have set to **Keep loaded**.
- Use a smaller model.

### A job waits a long time

Models on one card take turns. A long script holds the card until it finishes.

### "Generation took too long"

The load and generation exceeded `MAX_GENERATION_SECONDS`. The worker restarts itself. Raise the
value for very long scripts.

## Start-up

### The containers do not start with several GPUs

Add `docker-compose.multigpu.yml` to `COMPOSE_FILE`. See [GPUs](../configuration/gpus.md).

### Docker reports an unknown runtime "nvidia"

Install the NVIDIA Container Toolkit, or start without the GPU overlay:
`docker compose -f docker-compose.yml up -d postgres redis backend frontend`.

### "Permission denied" writing audio

The containers run as uid 1000: `sudo chown -R 1000:1000 audio_output`.

## Downloads

### Orpheus fails to download

It is gated. Accept the licence on its Hugging Face page and set `HF_TOKEN` in the shell when running
the downloader.

### "Install the Hugging Face CLI"

Install it with `pipx install huggingface_hub`, or install `uv`.

## Voices

### A reference is not transcribed

Check `worker-asr` is running and the `asr` model is downloaded.

### No Voice match score

The score needs the `scoring` model and `worker-kokoro`. Restart after downloading.

### The record button does not work

Browsers allow recording only over HTTPS or on `localhost`. Upload a file instead.

## API

| Answer | Meaning |
| --- | --- |
| 401 from `/v1` | `API_TOKEN` is set and the request has no matching `Bearer` token |
| 400 naming a voice | The saved voice does not fit that model; the message says why |
| 503 | The model's worker is not running |
| 504 from `/v1/audio/speech` | Loading and generating took longer than `OPENAI_WAIT_SECONDS` |

## Still stuck

Open an [issue](https://github.com/attevon-llc/OpenSpeakers/issues) with your OS, GPU, Docker
version, steps to reproduce and logs. Remove secrets and personal data from logs first.
