---
description: The settings most installs change.
---

# Basic settings

Settings live in `.env` in the install folder. Start from `.env.example`: nothing in it is required,
the settings below are its **common** block, and [Advanced settings](advanced.md) covers the rest.
After a change, run `docker compose up -d` to recreate the containers that use it.

| Setting | Default | What it does |
| --- | --- | --- |
| `COMPOSE_FILE` | `docker-compose.yml:docker-compose.gpu.yml` | Which [compose files](compose-files.md) make up the stack |
| `VERSION` | `latest` | Docker Hub image tag; used only with `docker-compose.prod.yml` |
| `GPU_DEVICE_ID` | `0` | Default GPU, numbered as `nvidia-smi` shows it |
| `ALLOWED_GPUS` | empty | Every GPU the stack may use, for example `0,2`; empty means `GPU_DEVICE_ID`. See [GPUs](gpus.md) |
| `MODEL_STORE_DIR` | `./model_store` | Folder with the model weights. See [Model store](model-store.md) |
| `AUDIO_OUTPUT_DIR` | `./audio_output` | Generated audio and saved voices; written by uid 1000 |
| `API_BIND_ADDRESS` | `0.0.0.0` | Address the API port is published on; `127.0.0.1` limits it to this machine |
| `BACKEND_PORT` | `8080` | API port |
| `FRONTEND_PORT` | `5200` | Web UI port |
| `API_TOKEN` | empty | When set, `/v1` requires `Authorization: Bearer <token>` |
| `POSTGRES_PASSWORD` | `openspeakers` | Database password. Set it before the first start |

:::warning

`/api` and the web UI have no authentication, and the web UI port forwards to the API on all
interfaces. Read [Security](../operations/security.md) before changing where the ports are reachable.

:::

A Hugging Face token for gated models does not go in `.env`: give it to
[the downloader](../getting-started/download-models.md#gated-models) on its command line.

The database password is stored in the database volume when it is first created. Changing
`POSTGRES_PASSWORD` later does not change it there.
