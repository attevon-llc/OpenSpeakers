---
description: Test tiers and the pre-commit hooks.
---

# Testing and hooks

## Tiers

Every test file belongs to a tier in `scripts/guards/tiers.toml`, and a hook fails a test that has
none.

| Tier | Command | Needs |
| --- | --- | --- |
| unit | `cd backend && pytest -m 'not integration and not db'` | Nothing running, `backend/requirements-dev.txt` |
| db | `cd backend && POSTGRES_HOST=<server> pytest tests -m db` | A server of the openspeakers PostgreSQL image (`docker/postgres`); the tests make and drop a database of their own |
| integration | `docker compose exec backend pytest tests/ -m integration` | The stack with `worker-kokoro`, development overlay |
| frontend | `npm test --prefix frontend` | `frontend/node_modules` |
| cloning-eval | `PYTHONPATH=scripts:scripts/cloning_eval pytest scripts/cloning_eval` | numpy, soundfile |
| smoke | `python3 scripts/test_all_models.py` | A running stack, a GPU and downloaded weights |

With the development environment of [Development setup](setup.md), the unit tier without any server:

```bash
cd backend && POSTGRES_HOST=db.invalid REDIS_HOST=redis.invalid SKIP_KOKORO_TESTS=1 \
    ../.venv/bin/python -m pytest tests -m 'not integration and not db'
```

The db tier needs the stack's PostgreSQL image, never a plain one (migration 008 needs pgvector and
VectorChord). A throwaway server on a port of its own:

```bash
docker build -t openspeakers-postgres:test docker/postgres
docker run -d --name openspeakers-db-test -p 127.0.0.1:55432:5432 -e POSTGRES_USER=openspeakers \
    -e POSTGRES_PASSWORD=openspeakers -e POSTGRES_DB=openspeakers openspeakers-postgres:test
cd backend && POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=55432 REDIS_HOST=redis.invalid \
    ../.venv/bin/python -m pytest tests -m db
docker rm -f openspeakers-db-test
```

The host names that do not resolve keep the run away from a database or Redis listening on your
machine.

All backend tests in the container: `docker compose exec backend pytest tests/ -v`. This needs the
development overlay, which mounts the checkout; a test of a script or compose file takes its path
through `backend/tests/checkout.py`. Frontend type check: `docker compose exec frontend npm run check`.

The smoke script takes `--models`, `--skip`, `--timeout` and `--cloning`. The full cloning
evaluation, scored on the CPU, is `scripts/cloning_eval/run.sh`.

A deleted or renamed test needs a row in the parity ledger under `tests/parity/`.

## Hooks

```bash
.venv/bin/pre-commit run --all-files
.venv/bin/pre-commit run --all-files --hook-stage pre-push
```

The commit stage runs file checks, secret scanning, ruff, shellcheck, shfmt, hadolint, actionlint,
markdownlint, Prettier, ESLint, knip and the repository guards. The push stage adds mypy,
svelte-check, the documentation checks and a secret scan of the whole history. CI runs both stages on
every push and pull request.

Do not skip hooks. If one fails, fix the cause.
