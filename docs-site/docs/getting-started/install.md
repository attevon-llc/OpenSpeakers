---
description: Install OpenSpeakers with the setup script and Docker Hub images.
---

# Install from published images

:::caution No published release matches these docs yet

The latest published release is 0.2.0, whose files are older than the setup script: the script
stops without installing it. Until a newer release is published,
[build from source](build-from-source.md).

:::

The setup script checks Docker and the GPU, downloads the compose files of a release, writes `.env`
with a random database password, a random `API_TOKEN` and that release's image tag, pulls the images from Docker Hub and
starts the stack.

```bash
curl -fsSL https://raw.githubusercontent.com/attevon-llc/OpenSpeakers/main/setup-openspeakers.sh | bash
cd openspeakers
./scripts/download-models.sh --models kokoro,asr,scoring
```

To read the script before running it, download it with `curl -fsSLO` and run it with `bash`.

Without an NVIDIA GPU and Docker's NVIDIA runtime, it leaves `docker-compose.gpu.yml` out and
starts only the database, queue, API and UI.

The script may use `sudo` to start the Docker service and to enable it at boot. It stops if Docker
or the Compose plugin is missing.

## Options

| Environment variable | Default | What it does |
| --- | --- | --- |
| `OPENSPEAKERS_DIR` | `openspeakers` | Install folder, created under the current one |
| `OPENSPEAKERS_VERSION` | latest release | Release to install, for example `0.3.0` |
| `OPENSPEAKERS_BRANCH` | unset | Take the files from a branch; the images are still the latest release and may not match |
| `OPENSPEAKERS_UNATTENDED` | unset | Set to any value to skip the confirmation prompts |

## After the script

- Web UI: `http://localhost:5200`
- API: `http://localhost:8080`, with Swagger at `http://localhost:8080/docs`
- A model is listed only once its weights are downloaded. After downloading, restart so the app
  sees them: `docker compose restart`.
- `/v1` requires the `API_TOKEN` in `.env`. [Open WebUI](../guides/open-webui.md) and other OpenAI
  clients take it as their API key.
- To change settings, edit `.env` and run `docker compose up -d`. See
  [Configuration](../configuration/basic.md).

An install made this way has no `openspeakers.sh`; use `docker compose` directly.

## Upgrading from 0.2.0

[Back up](../operations/backup-restore.md) first. Then run the setup script again from the folder
above your install folder. It keeps your `.env`, including `POSTGRES_PASSWORD`, and changes four
things:

- `VERSION` is set to the release it installs.
- The database moves to PostgreSQL 18 in a new volume before the stack starts; the old volume is
  kept. See [Upgrading](../operations/upgrading.md#coming-from-020).
- An empty or missing `API_TOKEN` gets a random one, so `/v1` then requires it: give it to the apps
  that use `/v1`. A token already set stays.
- 0.2.0 left a development value in `COMPOSE_FILE`. The script shows the new line and asks before
  writing it. Unattended, it prints the line and stops: set it yourself and run the script again.

If you run compose yourself, add `--remove-orphans` once, to remove containers of services that no
longer exist:

```bash
docker compose up -d --remove-orphans
```

### Model weights

`MODEL_CACHE_DIR` is gone. Weights now come from `MODEL_STORE_DIR` (default `./model_store`),
mounted read-only, and are no longer downloaded on first use. To keep what you have, move the two
cache folders, make them readable by uid 1000, and run the downloader for the models you use:

```bash
mkdir -p model_store/open_speakers
mv model_cache/huggingface model_cache/torch model_store/open_speakers/
./scripts/download-models.sh --models kokoro,asr,scoring
docker compose restart
```

### Other keys in `.env`

| Key from 0.2.0 | Now |
| --- | --- |
| `MODEL_CACHE_DIR` | Not read. Use `MODEL_STORE_DIR` |
| `ENVIRONMENT`, `SECRET_KEY`, `QWEN3_TTS_MODEL_PATH`, `KOKORO_MODEL_PATH` | Not read; delete them |
| `VIBEVOICE_MODEL_PATH`, `FISH_SPEECH_MODEL_PATH`, `POSTGRES_HOST`, `REDIS_HOST`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Set by the compose files; your values are ignored |
| `HF_TOKEN` | Delete it from `.env` and give it on the command line of `download-models.sh` |
