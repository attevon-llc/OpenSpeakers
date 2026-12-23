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
with a random database password and that release's image tag, pulls the images from Docker Hub and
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
- To change settings, edit `.env` and run `docker compose up -d`. See
  [Configuration](../configuration/basic.md).

An install made this way has no `openspeakers.sh`; use `docker compose` directly.
