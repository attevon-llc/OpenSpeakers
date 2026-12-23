---
description: Which compose files to combine for each kind of install.
---

# Compose files

`COMPOSE_FILE` in `.env` lists the files that make up the stack, separated by `:`. With it set,
`docker compose` needs no `-f` flags.

| Use | `COMPOSE_FILE` |
| --- | --- |
| Build from the checkout (default) | `docker-compose.yml:docker-compose.gpu.yml` |
| Development: source mounts, API reload, Vite | `docker-compose.yml:docker-compose.override.yml:docker-compose.gpu.yml` |
| Docker Hub images (set `VERSION`) | `docker-compose.yml:docker-compose.prod.yml:docker-compose.gpu.yml` |
| Offline | `docker-compose.yml:docker-compose.offline.yml:docker-compose.gpu.yml` |
| Several GPUs | append `:docker-compose.multigpu.yml` after `docker-compose.gpu.yml` |
| Shared network with Open WebUI | append `:docker-compose.openwebui.yml` |

| File | What it adds |
| --- | --- |
| `docker-compose.yml` | The base stack, built from the checkout |
| `docker-compose.gpu.yml` | The NVIDIA runtime for the GPU workers; the backend gets read-only GPU statistics |
| `docker-compose.override.yml` | Development: mounts the source and tests, reloads the API, serves the UI with Vite |
| `docker-compose.prod.yml` | Published `davidamacey/openspeakers-*` images instead of a build |
| `docker-compose.offline.yml` | Loaded images only; nothing is built or pulled |
| `docker-compose.multigpu.yml` | More than one GPU per container |
| `docker-compose.openwebui.yml` | Joins an existing Docker network as `openspeakers-api` |

## Without a GPU

The GPU overlay needs the NVIDIA runtime. To start only the database, queue, API and UI:

```bash
docker compose -f docker-compose.yml up -d postgres redis backend frontend
```

Nothing can be generated that way.
