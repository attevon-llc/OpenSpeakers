---
description: Where the model weights live on disk.
---

# Model store

All weights live in one folder, `MODEL_STORE_DIR` (default `./model_store`), mounted read-only at
`/models` in the containers, which run with `HF_HUB_OFFLINE=1`.
`scripts/download-models.sh` fills it. The **Settings** page shows the folder in use.

```text
model_store/
  open_speakers/
    huggingface/     # Hugging Face cache: most models
    torch/
    dac/             # Dia's audio codec weights
  fish-speech/
    s2-pro/
  vibevoice/
    VibeVoice-Realtime-0.5B/
    VibeVoice-1.5B/
    VibeVoice-Large/        # optional: vibevoice-7b
  tts-candidates/           # optional: chatterbox-turbo, qwen3-tts-0.6b, qwen3-voice-design
```

The folder can be anywhere with enough space. Point `MODEL_STORE_DIR` at it and download into it:

```bash
./scripts/download-models.sh --store-dir /path/to/store --models kokoro,asr,scoring
```

`--store-dir` applies to that run only; set `MODEL_STORE_DIR` in `.env` so the containers mount the
same folder.

A model is listed only when the files its registry entry `requires` are present. Each process checks
once, so restart after adding weights: `docker compose restart`.

The VibeVoice code (not on PyPI) is cloned next to the store, into `VIBEVOICE_REPO_PATH`.
