---
description: Clone the repository and build the images yourself.
---

# Build from source

## 1. Clone and configure

```bash
git clone https://github.com/attevon-llc/OpenSpeakers.git
cd OpenSpeakers
cp .env.example .env
sed -i "s/^API_TOKEN=.*/API_TOKEN=$(openssl rand -hex 32)/" .env
```

The second line sets `API_TOKEN`, the key apps that use `/v1` (Open WebUI) must send; without it
`/v1` is open to anyone who reaches the port.

The defaults suit a machine with one NVIDIA GPU. Set `GPU_DEVICE_ID` and `MODEL_STORE_DIR` in
`.env` if they do not, and change `POSTGRES_PASSWORD` before the first start. See
[Basic settings](../configuration/basic.md).

## 2. Download models

```bash
./scripts/download-models.sh --models kokoro,asr,scoring
```

This is the smallest useful set: Kokoro, the reference transcriber and the similarity scorer. See
[Download models](download-models.md). It also creates the data folders (`MODEL_STORE_DIR`,
`AUDIO_OUTPUT_DIR`), which compose requires: started without them it stops with "bind source path
does not exist" rather than letting Docker create them owned by root.

## 3. Build and start

```bash
docker compose build postgres worker backend frontend worker-asr
docker compose up -d postgres redis backend frontend worker-kokoro worker-asr
```

`worker-kokoro` runs the image that the `worker` service builds, so build `worker` even though you
do not start it. The first build takes a while.

To build and start every worker instead:

```bash
docker compose up -d --build
```

## 4. Check it

```bash
docker compose ps
curl http://localhost:8080/health
```

Database migrations run when the backend starts. Open the web UI at `http://localhost:5200`.

The containers run as uid 1000 and write to `AUDIO_OUTPUT_DIR`. If your user has another uid and
jobs fail with a permission error, run `sudo chown -R 1000:1000 audio_output`.

## Adding a model later

Download it, start its worker and restart, so the app sees the new files:

```bash
./scripts/download-models.sh --models f5-tts
docker compose up -d --build worker-f5
docker compose restart
```

[Which worker runs which model](../models/overview.md).

## Without a GPU

Leave `docker-compose.gpu.yml`, which needs the NVIDIA runtime, out of `.env`:

```bash
COMPOSE_FILE=docker-compose.yml
```

Then start the core services. The API and UI run, but no model can.

```bash
mkdir -p model_store audio_output
docker compose up -d --build postgres redis backend frontend
```
