# OpenSpeakers

Self-hosted text to speech and voice cloning with open models, on your own NVIDIA GPU: a web UI, an
async job queue, and an OpenAI-compatible API for other apps.

**Documentation:** <https://attevon-llc.github.io/OpenSpeakers/> (source in [docs-site/](docs-site/)).

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)

> Copyright © 2026 [Attevon LLC](https://attevon.com). All rights reserved.
> Released under the [GNU Affero General Public License v3.0](LICENSE). Each model keeps its own
> licence; several are non-commercial (see [Models](#models)). Only clone voices you have permission
> to use.

## Screenshots

These are from version 0.2; the current interface differs.

| | |
| :---: | :---: |
| ![Speech](docs/screenshots/tts.png) | ![Voices](docs/screenshots/clone.png) |
| **Speech** | **Voices** |
| ![Compare](docs/screenshots/compare.png) | ![Batch](docs/screenshots/batch.png) |
| **Compare** | **Batch** |
| ![History](docs/screenshots/history.png) | ![Models](docs/screenshots/models.png) |
| **History** | **Models** |

## Quick start on a fresh machine

You need Linux with Docker Engine and the Compose v2 plugin, an NVIDIA GPU (8 GB is enough for
Kokoro and F5-TTS) with the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html),
`git`, and the Hugging Face CLI (`pipx install huggingface_hub`) or `uv` for the model download.
Without a GPU only the API and the web UI run; see [Without a GPU](#without-a-gpu).

### Install from published images

```bash
curl -fsSL https://raw.githubusercontent.com/attevon-llc/OpenSpeakers/main/setup-openspeakers.sh | bash
cd openspeakers
./scripts/download-models.sh --models kokoro,asr,scoring   # smallest useful set, about 1 GB
docker compose restart                                     # the app then lists them
```

The script checks Docker and the GPU, downloads the compose files of the latest release, writes
`.env` with a random database password, a random `API_TOKEN` (which `/v1` clients must send) and
that release's image tag, pulls the images and starts the stack. `OPENSPEAKERS_VERSION` picks
another release. The script refuses a release older than
these files, 0.2.0 included: until a newer one is published, build from source.

### Build from source

```bash
git clone https://github.com/attevon-llc/OpenSpeakers.git
cd OpenSpeakers
cp .env.example .env              # set GPU_DEVICE_ID and MODEL_STORE_DIR if the defaults do not suit
sed -i "s/^API_TOKEN=.*/API_TOKEN=$(openssl rand -hex 32)/" .env   # the key /v1 clients send
./scripts/download-models.sh --models kokoro,asr,scoring          # also creates the data folders
docker compose build postgres worker backend frontend worker-asr
docker compose up -d postgres redis backend frontend worker-kokoro worker-asr
```

The data folders (`MODEL_STORE_DIR`, `AUDIO_OUTPUT_DIR`) must exist before `up`: Docker would create
them owned by root, so compose refuses to start without them. `download-models.sh` creates them;
`./openspeakers.sh start` does too.

`worker-kokoro` runs the image that the `worker` service builds, so build `worker` even though you
do not start it. In a checkout, `./openspeakers.sh health` checks every service.

The first build takes a while: the GPU worker image is about 10 GB. Build and start only the workers
for the models you download; `docker compose up -d --build` builds all eight. To add a model later,
download it, start its worker and restart, for example
`./scripts/download-models.sh --models f5-tts && docker compose up -d --build worker-f5 && docker compose restart`
(the table under [Development](#development) maps models to workers).

Either way:

- UI: <http://localhost:5200>
- API: <http://localhost:8080> (Swagger at <http://localhost:8080/docs>)
- A model whose weights are not downloaded is not listed; a model whose worker is not running is
  shown as offline. Download more with `./scripts/download-models.sh --models <ids>`, then run
  `docker compose restart`: a running app does not notice new files.

Database migrations run when the backend starts. The containers run as uid 1000 and write to
`AUDIO_OUTPUT_DIR`; if your user has another uid, run `sudo chown -R 1000:1000 audio_output`.

## Compose files

`COMPOSE_FILE` in `.env` picks the set; `docker compose` then needs no `-f` flags.

| Use | `COMPOSE_FILE` |
| ----- | ---------------- |
| Build from the checkout (default) | `docker-compose.yml:docker-compose.gpu.yml` |
| Development: source mounts, API reload, Vite | `docker-compose.yml:docker-compose.override.yml:docker-compose.gpu.yml` |
| Docker Hub images (set `VERSION`) | `docker-compose.yml:docker-compose.prod.yml:docker-compose.gpu.yml` |
| Offline | `docker-compose.yml:docker-compose.offline.yml:docker-compose.gpu.yml` |
| Several GPUs | append `:docker-compose.multigpu.yml` after `docker-compose.gpu.yml` |
| Shared network with Open WebUI | append `:docker-compose.openwebui.yml` |

### Without a GPU

The GPU files need Docker's NVIDIA runtime, so leave them out in `.env`:

```bash
COMPOSE_FILE=docker-compose.yml
```

`mkdir -p model_store audio_output && docker compose up -d postgres redis backend frontend` then
starts the API and UI; no model can run.
With published images the value is `docker-compose.yml:docker-compose.prod.yml`. The setup script
and `./openspeakers.sh start` detect a missing runtime and do this themselves.

## Downloading models

All weights live in one folder, `MODEL_STORE_DIR` (default `./model_store`), mounted read-only at
`/models`. The containers never download models at run time (the speaker-similarity scorer is the
one exception). The Settings page shows the folder in use.

```bash
./scripts/download-models.sh                               # all default models (about 100 GB)
./scripts/download-models.sh --models kokoro,f5-tts,asr,scoring
./scripts/download-models.sh --store-dir /path/to/store
HF_TOKEN=... ./scripts/download-models.sh --models orpheus-3b   # gated: accept its licence first
```

`--help` lists every id. `asr` is the reference transcriber and `scoring` the similarity scorer.
Optional models (Chatterbox Turbo and Multilingual, Qwen3 0.6B and Voice Design, VibeVoice 7B,
F5-TTS and Orpheus language checkpoints) download only when named. The app lists a model only once
its files are present, and checks once per process: run `docker compose restart` after a download.
`HF_TOKEN` is read from your shell, not from `.env`.

## Models

The full registry, including optional variants, is [configs/models.yaml](configs/models.yaml).

| Model | id | VRAM | Cloning | Licence |
| ------- | ---- | ------ | --------- | --------- |
| Kokoro 82M | `kokoro` | 0.5 GB | no | Apache-2.0 |
| VibeVoice Realtime 0.5B | `vibevoice` | 4.5 GB | no | MIT (research-only wording on the card) |
| VibeVoice 1.5B | `vibevoice-1.5b` | 12 GB | yes | MIT (research-only wording on the card) |
| Fish Audio S2-Pro | `fish-speech-s2` | 8 GB | yes | Fish Audio Research (non-commercial) |
| Qwen3 TTS 1.7B | `qwen3-tts` | 10 GB | yes | Apache-2.0 |
| F5-TTS | `f5-tts` | 3 GB | yes | CC-BY-NC-4.0 |
| Chatterbox | `chatterbox` | 5 GB | yes | MIT |
| CosyVoice 2 | `cosyvoice-2` | 5 GB | yes (required) | Apache-2.0 |
| Orpheus 3B | `orpheus-3b` | 10 GB | no | Apache-2.0 |
| Parler TTS Mini | `parler-tts` | 3 GB | no (voice from a description) | Apache-2.0 |
| Dia 1.6B | `dia-1b` | 10 GB | yes | Apache-2.0 |

VRAM figures are the registry's estimates. Per-model verification is in
[docs/MODELS.md](docs/MODELS.md).

## GPUs

Indexes are those `nvidia-smi` shows.

- `GPU_DEVICE_ID` (default 0) is the default card.
- `ALLOWED_GPUS` lists every card the stack may use, for example `0,2`. Containers see only these.
  Empty means just `GPU_DEVICE_ID`.
- With more than one card, also add `docker-compose.multigpu.yml` to `COMPOSE_FILE`; without it the
  containers do not start.
- On the Models page each model can be given a card, or left automatic, and can be disabled, kept
  loaded, or given its own idle timeout and memory cap. Changes apply without a restart. Global
  defaults for timeout and cap are on the Settings page.
- `GPU_DEVICE_ID_<GROUP>` (for example `GPU_DEVICE_ID_F5`, `GPU_DEVICE_ID_MAIN` for queue `tts`)
  places a worker's models when they are automatic.

Each worker holds one model at a time, and a lease per card lets only one model that is not kept
generate on it. Idle models unload after `MODEL_IDLE_TIMEOUT` seconds (default 300); a request's
`keep_alive` overrides that (`-1` keep, `0` unload after). Kokoro stays loaded by default.

## Using the app

| Page | Route | What it does |
| ------ | ------- | -------------- |
| Speech | `/tts` | Text to speech, Short or Script mode |
| Voices | `/clone` | Clone and manage saved voices |
| Batch | `/batch` | Up to 100 lines at once, ZIP download |
| Compare | `/compare` | One text through several models |
| Change voice | `/convert` | Say a recording in a saved voice, or replace words in it |
| Transcribe | `/transcribe` | Audio file or recording to text |
| History | `/history` | Past jobs |
| Models | `/models` | Load, unload and configure models |
| Settings | `/settings` | Server details, defaults, how to connect other apps |

### Script mode

On the Speech page choose **Script** for long text or a conversation: up to 4 speakers, 500 turns and
20,000 characters, produced as one audio file. Add turns by hand or paste a script: lines such as
`Ada: Hello` or `[S2] Hello` keep their speakers, other text becomes one turn per paragraph. Each
speaker picks a voice; the page states the chosen model's rule (some need a saved voice for every
speaker, some can invent only a limited number).

## Voice cloning

1. Open **Voices** (`/clone`) and add a recording of one speaker (WAV, MP3, M4A, FLAC, OGG, up to
   50 MB), or record one. Choose the model.
2. The reference is transcribed by faster-whisper on the `worker-asr` container. Check the transcript
   and fix any wrong words; a typed transcript is never overwritten.
3. On **Speech**, pick a cloning model and the saved voice, then generate.
4. The result shows a **Voice match** score (ECAPA speaker similarity, computed on CPU). About 0.5 and
   above reads as the same speaker; below 0.3 means the clone failed.

Longest reference used per model: VibeVoice 1.5B 60 s, Qwen3, Chatterbox and CosyVoice 30 s, Fish
15 s, F5-TTS 12 s, Dia 10 s. Chatterbox Turbo needs at least 5.5 s. Use clean speech with no music
or reverb. Fish Audio and Dia need the transcript.

Set `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE` to change the transcriber,
`AUTO_TRANSCRIBE_REFERENCES=false` to type transcripts yourself, and `ASR_BASE_URL` to use another
OpenAI-compatible transcription service.

## Using from Open WebUI

In Open WebUI's audio settings, or as its environment:

```text
AUDIO_TTS_ENGINE=openai
AUDIO_TTS_OPENAI_API_BASE_URL=http://<openspeakers-host>:8080/v1
AUDIO_TTS_OPENAI_API_KEY=<API_TOKEN from OpenSpeakers' .env>
AUDIO_TTS_MODEL=tts-1
AUDIO_TTS_VOICE=alloy
```

For speech to text, set `AUDIO_STT_ENGINE=openai`, the matching `AUDIO_STT_OPENAI_API_BASE_URL` and
`AUDIO_STT_OPENAI_API_KEY`, and `AUDIO_STT_MODEL=whisper-1`.

**Same Docker host, shared network (optional).** Find Open WebUI's network with `docker network ls`,
set `OPENWEBUI_NETWORK` to it, append `docker-compose.openwebui.yml` to `COMPOSE_FILE`, and run
`docker compose up -d`. The base URL is then `http://openspeakers-api:8080/v1`.

**Token.** While `API_TOKEN` is set, `/v1` requires `Authorization: Bearer <token>`. The setup script
and the offline installer generate it in `.env`: give that value to Open WebUI as its API key. In a
build from source it is empty until you set it, and then any text works as the key. It does not protect
the web UI or `/api`, which have no authentication: keep the server on a trusted network, or set
`API_BIND_ADDRESS=127.0.0.1` (the UI port still proxies the API on all interfaces).

## API

Other apps and agents should start at [docs/API.md](docs/API.md) (the `/v1` endpoints with curl
examples). The web UI's `/api` routes are listed in Swagger at `/docs`.

## Offline installation

```bash
# on a machine with internet
./scripts/download-models.sh
docker compose build
./scripts/package-offline.sh          # writes dist/openspeakers-offline-<date>/
# copy that folder to the target, then on the target
./install.sh
```

## Development

```bash
docker compose up -d                                  # with the development COMPOSE_FILE above
docker compose up -d --build worker-orpheus           # rebuild one worker
docker compose logs -f worker-dia
docker compose exec backend pytest tests/ -v
docker compose exec frontend npm run check
python3 scripts/test_all_models.py                    # smoke-test models through the API
scripts/cloning_eval/run.sh                           # clone and score every cloning model
```

`./openspeakers.sh` wraps start, stop, logs, health, database backup and restore; run it without
arguments for help.

| Container | Celery queue | Models |
| ----------- | -------------- | -------- |
| `worker-kokoro` | `tts.kokoro` | Kokoro; also similarity scoring. Runs the image `worker` builds |
| `worker` | `tts` | VibeVoice |
| `worker-fish` | `tts.fish-speech` | Fish Audio |
| `worker-qwen3` | `tts.qwen3` | Qwen3 TTS |
| `worker-orpheus` | `tts.orpheus` | Orpheus |
| `worker-dia` | `tts.dia` | Dia |
| `worker-f5` | `tts.f5-tts` | F5-TTS, Chatterbox, CosyVoice 2, Parler |
| `worker-asr` | `tts.asr` | faster-whisper (CPU by default) |

The FastAPI backend loads no models. Stack: SvelteKit and Svelte 5, FastAPI, SQLAlchemy and Alembic,
Celery and Redis, PostgreSQL, PyTorch.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and, for architecture notes and adding a model,
[CLAUDE.md](CLAUDE.md).
