---
description: openspeakers.sh, health checks and logs.
---

# Commands, health and logs

In a source checkout, `./openspeakers.sh` wraps the common `docker compose` commands. Run it
without arguments for help. An install made with the setup script does not include it; use the
`docker compose` commands.

## openspeakers.sh

| Command | What it does |
| --- | --- |
| `start` | Start the stack with GPU workers; without a GPU or the NVIDIA runtime, the GPU files are left out of `COMPOSE_FILE` and only the core services start |
| `start build` | Build images, then start |
| `start dev` | Start PostgreSQL, Redis, the backend and the UI with the development overlay, no GPU workers |
| `start offline` | Start with the offline overlay |
| `stop` | Stop all services |
| `restart [service]` | Restart all services, or one |
| `status` | Container status |
| `logs [service]` | Follow logs |
| `health` | Check the backend, PostgreSQL and Redis, and list which workers run; exits 1 if a core service fails |
| `workers status`, `workers logs [w]`, `workers restart [w]`, `workers rebuild <w>` | Work with workers |
| `db backup`, `db restore <file>` | See [Backup and restore](backup-restore.md) |
| `db migrate`, `db revision [msg]` | Apply or create database migrations |
| `build [service]` | Build all images, or rebuild and restart one service. For `worker-kokoro` this builds `worker`, whose image it runs |
| `shell [service]` | A shell in a container; `db` and `redis` open their command line clients |
| `test [models\|backend\|frontend]` | Run tests; see [Testing](../developer-guide/testing.md) |
| `gpu` | `nvidia-smi` |
| `clean` | Remove the stopped containers and dangling images of this Compose project only |
| `purge` | Remove the OpenSpeakers containers, volumes (**including the database**) and images |

The `db reset` subcommand is not reliable at present; do not use it.

## Health

```bash
docker compose ps
curl http://localhost:8080/health      # {"status":"ok"}
curl http://localhost:8080/v1/status   # load state and GPU of every model
```

`/v1/status` needs the token when `API_TOKEN` is set.

## Logs

```bash
docker compose logs -f                        # everything
docker compose logs -f backend worker-kokoro  # some services
docker compose logs --since 10m worker-f5
```

Set `LOG_LEVEL=DEBUG` and run `docker compose up -d` for more detail from the backend and the workers.
