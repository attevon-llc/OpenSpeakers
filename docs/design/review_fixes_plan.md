# Review fixes plan (2026-12-22)

A whole-repo review on 2026-12-22 (main at `ac1bd5a`, 105 commits ahead of `origin/main`, not
pushed) found the gaps below. This plan fixes all of them in one session. Nothing is pushed until
the owner says so.

## 0. What the review found green (no work)

- All work merged to `main`; no stray branches, worktrees or uncommitted changes.
- `pre-commit run --all-files`: 35 commit-stage and 10 push-stage hooks pass.
- gitleaks over all 162 commits: no leaks. No `.env`, LAN addresses or host names tracked.
- Backend 369 passed, 2 skipped; frontend vitest 48 passed; `npm run build` passes.
- Ten containers healthy and built from current code; a Kokoro job ends to end; every UI page
  renders in headless Chromium without console errors.
- Guard scripts differ from the kit only by line length (and one stricter `zip(strict=True)`).

## 1. Findings and fixes

| # | Finding | Fix | Lane |
| --- | --- | --- | --- |
| F1 | The UI offers Fish S2 and Dia with "Load now" while `worker-fish` and `worker-dia` are stopped; a job for them waits forever. Nothing tells the API whether a queue has a consumer. | Worker presence (section 3). | A |
| F2 | Orpheus 3B lists `vram_gb: 7` but did not load under an 8 GB cap (vLLM KV cache). | Set the measured need in `configs/models.yaml` (section 3). | A |
| F3 | Dead code: `backend/app/core/exceptions.py` (whole file, nothing imports it), `registry.gpu_for` (replaced by `model_settings.choose_gpu`; only `tests/test_gpu_placement.py` calls it), `ModelManager.registered_ids` (test-only), `orpheus.ORPHEUS_EMOTION_TAGS`, `ParlerTTSModel.get_example_voices`. | Remove; rewrite the tests that exercised them against the live code path (`choose_gpu`). | B |
| F4 | No Python type check (standard: format, lint and type checks are commit gates). | mypy from the project venv, kit block `31-python-mypy.yaml` (section 4). | B |
| F5 | Alembic metadata has no `naming_convention`; `tests/db/test_migrations.py` (bootstrap template) is run by nothing. | Adopt a convention that matches PostgreSQL's default names, move the test into `backend/tests/`, run it on an empty database (section 4). | B |
| F6 | The backend suite writes into the live history ("Hello from the test suite." jobs). | Fixture that deletes the jobs a test created. | B |
| F7 | `scripts/guards/tiers.toml` is the unedited template. | Split into real tiers with the commands that run them. | B |
| F8 | Frontend has no Prettier, ESLint or knip (`rules/svelte.md`); Prettier defaults would rewrite all 45 `.ts`/`.css` files. | Kit blocks 41, 42, 44 with a config that matches the current style (section 5). | C |
| F9 | CI runs only the hooks; neither test suite nor the frontend build runs there. | CI jobs (section 6). | coordinator |
| F10 | New users: README, `setup-openspeakers.sh` and docs point at `davidamacey/OpenSpeakers`; the repo is `attevon-llc/OpenSpeakers`. | Canonical URLs everywhere (section 7). | D |
| F11 | New users: `setup-openspeakers.sh` downloads compose files from `main` but pulls Docker Hub images last published 2026-04-29 (0.2.0). Pushing `main` would pair new compose files with old images. | Download files from the tag that matches the image version (section 7). | D |
| F12 | New users: `.env.example` defaults to the development overlay (Vite dev server, source mounts, `--reload`). | Default to the built images; the overlay is for contributors (section 7). | D |
| F13 | Clutter: `example_text.md` tracked at the root, used by nothing; `.tmp/` holds old bootstrap logs. | Remove both. | D |
| F14 | Live data: test voices `zz-verify` and `zz-ui-clone` left by the 2026-12-21 verification. | Delete through the API. | coordinator |
| F15 | The data disk at 85 %; Docker holds about 277 GB of reclaimable build cache. | Owner decision; listed in the final report. | owner |

## 2. Lanes

All lanes branch from `main` at `ac1bd5a`, in `.claude/worktrees/<name>`, sharing the main
checkout's `.venv` and `frontend/node_modules` (lane C is the one lane that changes
`frontend/package-lock.json`). Lanes run light checks only.

| Lane | Branch | Model | Owns |
| --- | --- | --- | --- |
| A | `fix/worker-presence` | Sonnet, high | `backend/app/gpu/`, `backend/app/models/manager.py`, `backend/app/api/endpoints/models.py`, `services/speech.py` admission, schemas, `configs/models.yaml` (Orpheus only), frontend model status display |
| B | `chore/python-gates` | Sonnet, high | dead code, mypy, alembic convention, migration test, test cleanup fixture, `tiers.toml` |
| C | `chore/frontend-gates` | Sonnet, medium | Prettier, ESLint, knip configs, `package.json`, the format commit, lint fixes |
| D | `docs/new-user-install` | coordinator | README, `setup-openspeakers.sh`, `.env.example`, docs URLs, clutter |

Overlaps: A and C both touch frontend files. C's format commit rewrites whole files, so merge C
first, then merge A and resolve each conflicted frontend file by taking A's version and running
`prettier --write` on it. A and B both touch `backend/app/models/manager.py` (B removes
`registered_ids`); B takes only that property's lines. `.pre-commit-config.yaml` gets new blocks
from B (mypy) and C (prettier, eslint, knip) in different places.

## 3. Lane A: worker presence and Orpheus memory

Pattern: the workers already publish model state to Redis with a TTL from the residency tick
(`ModelManager._tick` → `publish_heartbeat`, `gpu/state.py`, `TTL_SECONDS = 30`). Presence reuses
that pattern: no Celery broadcast in a request handler (a `ping`/`inspect` blocks for its timeout).

1. `backend/app/gpu/state.py`: a presence key per queue, `openspeakers:queue-online:<queue>`,
   written with the same TTL. Written once when the worker is ready (`celeryd_after_setup` or
   `worker_ready`, read the Celery signals page) and refreshed by the residency tick, which must run
   from worker start, not from the first model load (check `ModelManager` creation and fix if it
   is lazy). Read with one `MGET` for all queues.
2. `/api/models` and `/api/models/{id}`: a model whose queue has no live worker gets
   `status: "offline"` (add the value to the schema's status set; keep `enabled` as it is).
3. Admission (`services/speech.py` and the load endpoint, `/v1/audio/speech`): a request for an
   offline model fails at once with 503 and "The <name> worker is not running", instead of
   queueing. A job already queued keeps its current behaviour.
4. Frontend: an offline model shows an "Offline" chip, its Load button is disabled, and the
   Speech page's model picker marks it and blocks Generate with the same message. Read the chip
   and label code in `frontend/src/lib/models.ts` (`STATE_LABEL`, `STATE_CHIP`) and reuse it.
5. Orpheus: read `backend/app/models/orpheus.py` for how vLLM's `gpu_memory_utilization` is
   derived from the cap; set `vram_gb` in `configs/models.yaml` to the measured need (did not load
   at 8 GB, loaded at 12 GB; KV cache needs 0.88 GiB at 8192 tokens) and make admission refuse a cap
   below it, with a unit test.
6. Tests (red first): presence written and expiring (fake Redis or the store's client injected),
   status offline when the key is missing, 503 on generate and load for an offline model, Orpheus
   cap refusal. Frontend: a vitest for the offline label helper if one is added.

Done when: the new unit tests pass, `pytest` on the touched test files passes in the lane (no live
stack), `npm run check` passes, hooks pass on touched files.

## 4. Lane B: Python gates and test hygiene

1. Dead code (F3). Remove, then `rg -w` each name across `backend scripts tests docs` to prove no
   reference remains. Move `test_gpu_placement.py`'s cases onto `choose_gpu` (same expectations:
   `GPU_DEVICE_ID_<GROUP>` wins, else the default) so the behaviour stays covered.
2. mypy (F4). Install `mypy` and `backend/requirements.txt` into the shared `.venv` (CI does the
   same). Config in the root `pyproject.toml` `[tool.mypy]`: `files = ["backend/app"]`,
   `python_version = "3.12"`, `mypy_path = "backend"`, `explicit_package_bases`, per-module
   `ignore_missing_imports` only for the ML engines that live in worker images (torch,
   transformers, vllm, and the like), named one by one. Measure first. Fix real errors; where a
   module (an ML engine wrapper) cannot be typed without its worker image, exclude that module
   by name with a reason in the config. Add the kit hook block at `stages: [pre-push]`.
3. Alembic (F5). Read the `migration-safety` skill and the SQLAlchemy "Configuring Constraint
   Naming Conventions" page. Set `MetaData(naming_convention=...)` on the declarative base with the
   values that equal PostgreSQL's own default names (`pk: %(table_name)s_pkey`,
   `fk: %(table_name)s_%(column_0_name)s_fkey`, `uq: %(table_name)s_%(column_0_name)s_key`,
   `ix: ix_%(column_0_label)s` as the existing indexes are named; read them from the live schema
   with `\d` in the wave, not by guess). Then `alembic check` must report no change. Move
   `tests/db/test_migrations.py` to `backend/tests/test_migrations.py`; it creates and drops its
   own database `openspeakers_migration_test` on the stack's server (upgrade head, downgrade base,
   upgrade head) and is marked `integration`. Remove the root `tests/db/` folder; keep
   `tests/parity/` where the guards expect it.
4. Test hygiene (F6). A fixture that records the job ids a test creates (wrap the client or read
   them from responses) and deletes them through `POST /api/tts/jobs/delete` at teardown.
5. Tiers (F7). `scripts/guards/tiers.toml`: `unit` (no stack: the tests that use
   `sqlite_app.py` or fakes), `integration` (live stack: `docker compose exec backend pytest tests/
   -m integration`), `frontend` (`npm test --prefix frontend`). Mark tests with `pytest.mark`
   accordingly and register the markers in pytest config.

Done when: `rg` proves the dead names gone, mypy passes from `.venv`, unit tests pass in the lane,
hooks pass on touched files. Migration test and cleanup fixture: pending wave run.

## 5. Lane C: frontend gates

1. Read the Prettier, `prettier-plugin-svelte`, ESLint flat config with `eslint-plugin-svelte` and
   `typescript-eslint`, and knip SvelteKit plugin pages; `npx sv add` documents the standard
   SvelteKit setup. Pin exact versions in `devDependencies`.
2. `.prettierrc` matching the current code (2 spaces, single quotes; measure print width and
   trailing commas so the format commit is as small as possible), `.prettierignore`.
3. `eslint.config.js` (recommended + svelte + typescript). Fix what it finds; a rule turned off
   needs a reason in the config, and no blanket disables.
4. `knip.json` with the SvelteKit entry points so routes and `+page.ts` count. Remove what it then
   finds unused, after an `rg` check of each.
5. One `style(ui)` commit that is only `prettier --write`, separate from config and lint commits.
6. `package.json` scripts `format`, `lint`, `knip`; kit hook blocks 41, 42, 44 in
   `.pre-commit-config.yaml` with `entry` paths under `frontend/` and `files: ^frontend/`.

Done when: `prettier --check`, `eslint`, `knip`, `npm run check`, `npm test`, `npm run build` all
pass in the lane.

## 6. CI (coordinator, after the merges)

`.github/workflows/ci.yml` gets two jobs besides `hooks`:

- `frontend`: `npm ci`, `npm run check`, `npm test`, `npm run build`.
- `backend`: service containers `postgres:17` and `redis:7` (pin digests like the Dockerfiles),
  `pip install -r backend/requirements.txt`, `pytest -m "not integration"` from `backend/` with
  `SKIP_KOKORO_TESTS=1`. Integration tests need GPU workers and stay a local wave step.

What each adds: the hooks job proves style, lint and types; `frontend` proves the tests and the
production build; `backend` proves the unit tier on a clean database. No step builds a Docker image.
Verified locally by running the same commands in a clean `python:3.12-slim` container against a
throwaway Postgres and Redis.

## 7. New-user install (lane D)

1. URLs: `davidamacey/OpenSpeakers` → `attevon-llc/OpenSpeakers` in README, setup script, docs,
   `package.json`, `pyproject.toml`. Docker Hub stays `davidamacey/openspeakers-*` (that is
   where images are published).
2. `setup-openspeakers.sh`: download compose and config files from the tag `v${VERSION}` (default:
   the latest release tag, overridable with `OPENSPEAKERS_VERSION`), and set the same `VERSION`
   in the generated `.env`, so files and images always match. `OPENSPEAKERS_BRANCH` stays for
   testing a branch. Check every file it downloads exists in the repo.
3. `.env.example`: `COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml` (built images,
   production frontend); the README's Development section says to add the override.
4. README quick start: verified verbatim on a fresh clone (section 8). Say what needs a GPU, the
   disk each model set needs, and how to reach the UI.
5. Remove `example_text.md` and `.tmp/`.

## 8. Wave (coordinator, on the merged `main`)

1. `pre-commit run --all-files` at both stages.
2. Rebuild and restart the stack from merged `main`; backend full suite in the container
   (unit + integration), migration test, frontend check, test and build.
3. Book a GPU over relay, start `worker-fish` and `worker-dia`, see both models online, generate
   one clip with each; stop one worker and see its models go offline and a request fail with 503.
4. Delete `zz-verify` and `zz-ui-clone` (F14).
5. Fresh install: `git clone` the merged repo into `.claude/tmp/fresh`, follow the README quick
   start word for word with its own model store (`--models kokoro,asr,scoring`). The live stack is
   stopped during this test (fixed container names), then restored. Generate with Kokoro, open the
   UI, then `docker compose down -v` the fresh project and remove the folder.
6. Headless Chromium over every page; the Models page shows the offline chip when a worker is
   stopped.
7. An independent Opus review of the whole diff and of the CI and hook pipeline for duplicate
   runs.
8. Update `CHANGELOG.md` Unreleased, `CLAUDE.md` where commands changed. No push, no tag, no image
   publish: those wait for the owner, through the `release-round` skill (0.3.0 images must be
   published before `main` is pushed, or F11 applies).

## 9. Corrections from the plan review (supersede sections 2 to 8 where they differ)

An independent review of this plan against the code, before any lane started:

Lane A:

- Presence cannot ride on the residency tick: `ModelManager` is created on the first task
  (`backend/app/tasks/base.py`, `ModelManager.get_instance`) and `worker-asr` never creates one.
  Start a small presence thread from the `worker_ready` signal (all workers run `--pool=threads`),
  take the queues from `instance.app.amqp.queues.consume_from` as `fail_orphaned_jobs_of` does, and
  refresh `openspeakers:queue-online:<queue>` with a TTL.
- `ModelInfo.status` is a plain `str`. The UI replaces state from the polled `/api/models/status`
  (`frontend/src/lib/models.ts`), so `ModelState` and that endpoint must report `offline` too, and
  the `/v1/status` feed (`FeedModel.available` and `reason`) must say the worker is not running.
- Admission: `speech.submit` covers `/api/tts`, `/v1` and convert. Voice cloning
  (`api/endpoints/voices.py`) and transcription (`services/transcription.py`, queue `tts.asr`)
  dispatch separately: an explicit transcription request for an offline `tts.asr` fails with 503;
  voice creation saves the voice and records that transcription was skipped because the worker is
  not running (no hang).
- Orpheus: the cap refusal already exists (`model_settings.fit_error`). Lane A changes only
  `orpheus.py`: with no cap, the vLLM memory fraction is the model's `vram_gb` over the card size,
  not a fixed 0.5. The `vram_gb` values belong to lane E.
- Add an autouse "every queue online" fixture in `backend/tests/conftest.py`;
  `test_model_api.py` and `test_model_feed.py` expect available models.

Lane B:

- `backend/alembic/env.py` overwrites `sqlalchemy.url` with `settings.DATABASE_URL`: the migration
  test would downgrade the live database. env.py must keep a URL the caller set (the test passes
  its own database URL), and the test fixture creates and drops `openspeakers_migration_test`.
- `Base` is in `backend/app/core/database.py`. Wrap the bare constraint names in released
  migrations (`001_initial_schema.py`, `002_*`) in `op.f()` (same names, no schema change) so the
  template's `op.f()` test holds.
- `registered_ids` is also used in `backend/tests/test_generation.py`. The `choose_gpu` test sets
  `ALLOWED_GPUS="0,1"`.
- The tier guard is path based: split tiers by file glob; every registered marker (`slow`, `unit`,
  `integration`) appears in a tier.
- `test_version.py` must pass in the built backend image (commit `c939db7` put the version files
  there), not only with the development overlay's mounts.
- Run mypy again after lane A merges.

Lane C: the Svelte config lives in `frontend/vite.config.ts` (no `svelte.config.js`); ESLint and
knip must resolve the `#lib/*` subpath imports in `package.json`.

Lane E (new, Sonnet): `configs/models.yaml` only, plus the README model table. Give every model a
`requires` glob for its weights in the store (read the paths from `scripts/download-models.sh`),
so a fresh install lists only the models it downloaded; set Orpheus `vram_gb` (all Orpheus
entries, and `orpheus.py`'s docstring figure) to the measured need; registry tests for both.

CI: no `npm run check` in the frontend job (the hooks job's pre-push `ts-typecheck` runs it); the
hooks job installs mypy and `backend/requirements.txt` for the pre-push mypy hook.

New-user path (lane D, coordinator):

- `docker compose up -d --build` builds every GPU image even for three models. The README quick
  start starts only the services for the models downloaded
  (`postgres redis backend frontend worker-kokoro worker-asr`) and maps models to workers.
- A missing `./vibevoice-repo` becomes an empty root-owned folder when compose mounts it:
  `download-models.sh` creates the folders it fills (store, `vibevoice-repo`) as the user.
- Tests need the development overlay (it mounts `backend/tests`); CLAUDE.md says so.
- `.tmp/` is already gone.

Merge order: C, then E, then A (resolve frontend files by taking A's version and running
Prettier), then B (then mypy on the merged tree), then D.

Owner instruction (2026-12-22): the fresh-install test mounts the existing model store read-only
(`MODEL_STORE_DIR` pointing at it) and runs `download-models.sh --dry-run`; it downloads no model.
