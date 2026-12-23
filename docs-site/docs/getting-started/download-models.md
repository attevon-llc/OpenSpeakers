---
description: Fetch model weights into the model store.
---

# Download models

`scripts/download-models.sh` is the only downloader. It fills one folder, the
[model store](../configuration/model-store.md), which the containers mount read-only. The containers
do not download models at run time (the speaker-similarity scorer's first run is the exception).

## The smallest set first

```bash
./scripts/download-models.sh --models kokoro,asr,scoring
```

| Id | What it gives you |
| --- | --- |
| `kokoro` | Fast speech with built-in voices |
| `asr` | faster-whisper, which transcribes voice references and powers [Transcribe](../guides/transcribe.md) |
| `scoring` | The speaker-similarity score shown on cloned results |

To clone voices, add a cloning model, for example `f5-tts`.

## More models

```bash
./scripts/download-models.sh --models f5-tts,chatterbox
./scripts/download-models.sh                        # all default models, about 100 GB
./scripts/download-models.sh --store-dir /path/to/store
./scripts/download-models.sh --dry-run              # print the commands only
./scripts/download-models.sh --help                 # list every id
```

Default ids: `kokoro`, `vibevoice`, `vibevoice-1.5b`, `fish-speech-s2`, `qwen3-tts`, `f5-tts`,
`chatterbox`, `cosyvoice-2`, `parler-tts`, `orpheus-3b`, `dia-1b`, `asr`, `scoring`.

Optional ids, downloaded only when named: `chatterbox-turbo`, `chatterbox-multilingual`,
`qwen3-tts-0.6b`, `qwen3-voice-design`, `vibevoice-7b`, `f5-tts-fr`, `f5-tts-de`, `f5-tts-es`,
`f5-tts-it`, `f5-tts-ru`, `f5-tts-ja`, `orpheus-3b-fr`, `orpheus-3b-de`, `orpheus-3b-es-it`,
`orpheus-3b-zh`, `orpheus-3b-ko`, `orpheus-3b-hi`.

Without `--store-dir` the script uses `MODEL_STORE_DIR` from the environment, then from `.env`, then
`./model_store`. It also creates the audio output folder and, for the VibeVoice models, clones the
VibeVoice code into `VIBEVOICE_REPO_PATH`.

## Gated models

Orpheus is gated. Accept the licence on its
[model page](https://huggingface.co/canopylabs/orpheus-3b-0.1-ft) (and on the page of any Orpheus
language checkpoint you want), then pass your Hugging Face token in the shell. The script does not
read it from `.env`.

```bash
HF_TOKEN=your-token ./scripts/download-models.sh --models orpheus-3b
```

## After downloading

The app lists a model only when its files are present, and checks once per process. Restart so that
newly downloaded models appear:

```bash
docker compose restart
```

Then make sure the model's worker is running; a model whose worker is not running is shown as
offline. The [model table](../models/overview.md) names the worker for each model.
