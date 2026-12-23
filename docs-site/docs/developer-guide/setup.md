---
description: Repository layout and the development overlay.
---

# Development setup

## Layout

| Path | What is there |
| --- | --- |
| `backend/app/` | FastAPI app: `api/`, `services/`, `tasks/` (Celery), `models/` (one per TTS model), `gpu/`, `db/`, `core/` |
| `backend/alembic/` | Database migrations |
| `backend/tests/` | Backend tests |
| `frontend/` | SvelteKit web UI |
| `configs/models.yaml` | The model registry |
| `scripts/` | Downloader, offline packager, smoke tests, `guards/` |
| `docs/` | Plan, model inventory and API notes |
| `docs-site/` | This documentation site |

`CLAUDE.md` at the top of the repository holds the design decisions.

## Development stack

Put the development overlay in `.env`:

```bash
COMPOSE_FILE=docker-compose.yml:docker-compose.override.yml:docker-compose.gpu.yml
```

```bash
docker compose up -d
```

The overlay mounts the backend source and tests, reloads the API on changes and serves the UI with
Vite. Workers mount the source too, but do not reload: restart the one you changed, for example
`docker compose restart worker-kokoro`.

```bash
docker compose up -d --build worker-orpheus   # rebuild one worker
docker compose logs -f worker-dia
docker compose exec backend alembic revision --autogenerate -m "description"
```

Migrations are applied when the backend starts.

## Host tools

The hooks run from a virtual environment in `.venv` and the frontend's own `node_modules`:

```bash
python3 -m venv .venv
.venv/bin/pip install pre-commit -r backend/requirements.txt
npm ci --prefix frontend
.venv/bin/pre-commit install --hook-type pre-commit --hook-type pre-merge-commit --hook-type commit-msg --hook-type pre-push
```

The `hadolint` hook also needs [hadolint](https://github.com/hadolint/hadolint) on your `PATH`.

## This documentation site

```bash
cd docs-site
npm ci
npm start           # live-reloading dev server
npm run typecheck
npm run build       # fails on a broken link or anchor
```
