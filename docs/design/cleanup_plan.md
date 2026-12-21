# Cleanup plan: bring OpenSpeakers up to date

Written 2026-12-20 on `chore/cleanup-update`. Goal: it builds again, every model works and hot-swaps,
Hearth / Open WebUI (another app, possibly another host) can use it as its TTS backend, and the UI
matches Cropwright v0.8.0's library gallery. No other new features. Public repo: no LAN addresses,
e-mails or tokens; host paths go behind env variables.

## 0. Ground rules

- Three lanes, run concurrently, one Sonnet agent and one worktree each
  (`.claude/worktrees/<lane>`). No file has two owners. Cross-lane needs are fixed in section 2.
- Lanes run lint, type checks, unit tests and `docker compose config` only. No builds, containers or GPU.
- The standards bootstrap (pre-commit, guards, CI, `pyproject.toml`, `.github/`) is done by the
  coordinator. Land it **before** the lanes branch; each lane fixes its findings in files it owns and
  adds no new suppressions.
- Conventional commits, one concern each, `--no-ff` merges, no push or tag.
- Before a dependency upgrade, read its migration guide (section 5) and cite it in the commit body.
- Rules that apply: `api.md`, `python.md`, `svelte.md`, `docker.md`, `database.md`; checked by hooks,
  unit tests and the section 6 wave. Deferred debt is in section 7.
- Docs (README, CLAUDE.md, CHANGELOG, `docs/MODELS.md`, `docs/HEARTH.md`) are written by the
  coordinator after section 6, from the measured results.

## 1. What is broken or stale

Builds and paths

- `backend/Dockerfile.worker:8` is `FROM vibevoice-timestamps:latest`, a local image that nothing in
  this repo builds and that is not on the dev server. `worker` and `worker-kokoro` (the default model)
  cannot be built.
- The host's weights folder moved (same subpaths). The old paths are gone, but `docker-compose.yml:244,281,317` and
  `docker-compose.override.yml` still mount them. The HF cache defaults to an empty `./model_cache`.
- The override mounts a host-specific VibeVoice checkout by default (`VIBEVOICE_REPO_PATH`).
- `open_speakers-gpu-base` must be built by hand first; base compose has no `build:` for most workers.
  Fish and CosyVoice clone unpinned branches. Most workers run as root; no `.dockerignore`.
- `frontend/Dockerfile.{dev,prod}:4` run `npm install` without the lock file.
- `.env.example:34` suggests GPU 2, which is off limits. Only GPU 0 may be used.

Hot-swap (does not work as described)

- `backend/app/tasks/tts_tasks.py:365,421` unload after **every** job, so each request reloads the
  model. Open WebUI sends one request per sentence; this makes it unusable.
- Each worker container has its own `ModelManager`; nothing evicts across containers. With models kept
  loaded, the sum exceeds 48 GB (Orpheus alone reserves 50% of the card, `models/orpheus.py:67`).
- `models/manager.py:298-304`: a failed load leaves `_loading_model_id` set ("loading" forever).
- The API process never loads models, yet reports their state: `/api/models` is always `available`,
  `current_model` is always null (`system.py:165`, `websockets.py:196`), and
  `POST /api/models/{id}/load` tries to load inside the API container, which has no ML stack.

OpenAI API (`backend/app/api/endpoints/openai_compat.py`)

- `:58` second `QUEUE_MAP` lacks `dia-1b`, `parler-tts`, `vibevoice*`: Dia goes to a worker that
  cannot run it. Unknown model ids are queued and end as 500 instead of 404.
- `:40-55,144` cloned-voice UUIDs never set `voice_profile_id`, so cloning is silently ignored; the
  Kokoro voice id behind `alloy` is handed to non-Kokoro models.
- `:134-136,182` `opus`/`aac`/`flac` return MP3 bytes labelled as the requested type; `pcm` returns WAV.
- No `GET /v1/audio/voices` or `/v1/audio/models`. No auth. Compose publishes the API on all
  interfaces (`docker-compose.yml:56`) with no way to choose.
- `main.py:97` says version 0.1.0 (`VERSION` is 0.2.0). `nginx.conf` and the Vite proxy lack `/v1`.

Frontend: see lane C.

## 1a. Serving architecture (decided 2026-12-20)

**Decision: keep the FastAPI + Celery + per-model-group worker design and fix it. Add no proxy and no
second inference server.** The app already has the OpenAI surface, job history, streaming events and
load states; what is broken is GPU residency (lane A). No existing server covers more than part of the
11 models.

| Option | Models covered | Code we delete / own | Load status for UI | Jobs and history | Risk |
| --- | --- | --- | --- | --- | --- |
| **A. Fix current design (chosen)** | 11 of 11 | deletes duplicate queue maps; adds lease, eviction, state publishing | ours, via Redis | unchanged | cross-worker unload, vLLM memory release |
| B. llama-swap over per-engine servers | 11 only if we wrap most models in our own HTTP server | deletes `ModelManager`; adds a server shim, voice-cloning adapters and one config per engine | llama-swap `/running`, `/api/events` | app and Celery still needed, as an HTTP client | rewrite; llama-swap needs the Docker socket to start containers (root-equivalent) |
| C. vLLM-Omni and/or llama-server only | vLLM-Omni 0.34.0: 2 registry checkpoint families served online (Qwen3, Fish S2); llama.cpp: 4 (Kokoro, Qwen3, Chatterbox, Fish S2) | deletes most model classes | one process per model, own glue | rebuild | drops 7 or more models |

| Model id | Ready-made engine with `/v1/audio/speech` | Plan | VRAM estimate (registry) | Weights licence |
| --- | --- | --- | --- | --- |
| `kokoro` | llama-server, Kokoro-FastAPI | own worker | 0.5 GB | Apache-2.0 |
| `vibevoice` (Realtime 0.5B) | none found | own worker | 4.5 GB | MIT, research wording |
| `vibevoice-1.5b` | none (vLLM-Omni: offline only, `-hf` weights) | own worker | 12 GB | MIT, research wording |
| `qwen3-tts` | vLLM-Omni, llama-server | own worker | 10 GB | Apache-2.0 |
| `fish-speech-s2` | vLLM-Omni, llama-server | own worker | 8 GB | Fish Audio Research (non-commercial) |
| `f5-tts` | none found | own worker | 3 GB | CC-BY-NC-4.0 |
| `chatterbox` | llama-server (Turbo / Multilingual V3; the latter not in server), vLLM-Omni latest docs only, third-party server (AGPL) | own worker | 5 GB | MIT |
| `cosyvoice-2` | none (vLLM-Omni serves CosyVoice3, a different model) | own worker | 5 GB | Apache-2.0 |
| `orpheus-3b` | none found (no speech endpoint; audio needs a separate decoder) | own worker | 7 GB; the class reserves half the card | Apache-2.0, gated |
| `parler-tts` | none found | own worker | 3 GB | Apache-2.0 |
| `dia-1b` | third-party Dia-TTS-Server | own worker | 10 GB | Apache-2.0 |

The estimates total more than 48 GB, so one GPU lease with eviction is required in every option. None
are measured; section 6 measures them. Revisit option B if vLLM-Omni or llama-server covers most of the
models in use: the HTTP contract would not change.

Sources (read 2026-12-20):
[vLLM-Omni supported models](https://docs.vllm.ai/projects/vllm-omni/en/stable/models/supported_models/),
[speech API at v0.34.0](https://github.com/vllm-project/vllm-omni/blob/v0.34.0/docs/serving/speech_api.md) (one model per server),
[sleep mode](https://github.com/vllm-project/vllm-omni/blob/v0.34.0/docs/features/sleep_mode.md),
[llama.cpp TTS](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal/tts.md),
[llama-swap config](https://github.com/mostlygeek/llama-swap/blob/main/docs/config.example.yaml) and
[routes](https://github.com/mostlygeek/llama-swap/blob/main/internal/server/server.go) (MIT),
[Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI),
[Dia-TTS-Server](https://github.com/devnen/Dia-TTS-Server),
[chatterbox-tts-api](https://github.com/travisvn/chatterbox-tts-api);
licences from each model's Hugging Face card. Home, non-commercial use: all 11 stay enabled.

## 2. Cross-lane contract (fixed now)

Env variables (A reads them; B sets them in compose and `.env.example`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `GPU_DEVICE_ID` | `0` | the only GPU used |
| `GPU_MEMORY_LIMIT_GB` | empty | cap per worker (`torch.cuda.set_per_process_memory_fraction`; vLLM `gpu_memory_utilization`) |
| `MODEL_IDLE_TIMEOUT` | `300` | idle unload, seconds |
| `API_BIND_ADDRESS` | `0.0.0.0` | host side of the published API port (`BACKEND_PORT`, default 8080); LAN hosts reach it |
| `OPENWEBUI_NETWORK` | empty | existing external Docker network to join; used only with `docker-compose.openwebui.yml` |
| `API_TOKEN` | empty (off) | optional; when set, `/v1/*` needs `Authorization: Bearer <token>` |
| `CORS_ALLOW_ORIGINS` | localhost list | only for browser clients on other origins |
| `MODEL_STORE_DIR` | `./model_store` | mounted read-only at `/models`; layout `open_speakers/{huggingface,torch,dac}`, `fish-speech/`, `vibevoice/` |

`HF_HOME=/models/open_speakers/huggingface`, `HF_HUB_OFFLINE=1`; nothing downloads at container start.
`scripts/download-models.sh` is the only downloader.

HTTP (A provides, C consumes):

- `GET /api/models/status`: `{"gpu":{"index","vram_used_gb","vram_total_gb"},"idle_unload_seconds",
  "models":[{"id","state":"idle|loading|loaded|unloading","vram_used_gb","last_used_at"}]}`.
- `GET /api/models` keeps its fields; `status` becomes `available|loading|loaded|unloading`, and each
  entry gains `description`, `group`, `languages`, `license`, `vram_gb`, `load_seconds`.
- `POST|DELETE /api/models/{id}/load` returns 202 and is carried out by the worker.
- `POST /api/tts/jobs/delete` `{"ids":[uuid]}` (max 100): removes finished jobs and their audio; 204.
  Needed for the gallery's bulk bar.
- Job WebSocket events are unchanged (`model_loading` already exists).

## 3. Open WebUI requirements

Sources: [TTS docs](https://docs.openwebui.com/features/voice/text-to-speech),
[env reference](https://docs.openwebui.com/reference/env-configuration),
[audio router source](https://github.com/open-webui/open-webui/blob/main/backend/open_webui/routers/audio/__init__.py)
(read 2026-12-20; the source is the authority for the response shapes).

- Reached two ways, like a vLLM container: the published port (`http://<host>:8080/v1`) or, on a shared
  Docker network, by name (`http://openspeakers-api:8080/v1`).
- Cloning: Open WebUI only selects voices. A voice is cloned once in the UI or with `POST /api/voices`,
  then used by name or UUID as `voice` in `/v1/audio/speech`.
- Set `AUDIO_TTS_ENGINE=openai`, `AUDIO_TTS_OPENAI_API_BASE_URL`,
  `AUDIO_TTS_OPENAI_API_KEY`, `AUDIO_TTS_MODEL`, `AUDIO_TTS_VOICE`; optional
  `AUDIO_TTS_OPENAI_PARAMS` (merged into the body, so `keep_alive` can be passed).
- `POST {base}/audio/speech` with `model`, `input`, `voice`, bearer header. It sends no
  `response_format` unless set, and converts the result to MP3, so an MP3 default is right. It splits
  replies into sentences: short, repeated, back-to-back calls.
- Model list: `GET {base}/audio/models` as `{"models":[{"id"}]}`, falling back to `{base}/models`.
- Voice list: `GET {base}/audio/voices` as `{"voices":[{"id","name"}]}`.
- A cold request just waits, so load time must stay under Open WebUI's client timeout.
  The "loading model" state comes from `/api/models/status`.

## 4. Lanes

### Lane A: backend API and hot-swap

Owns: `backend/app/**`, `backend/tests/**`, `backend/alembic/**`, `backend/requirements.txt`,
`configs/**`, `scripts/test_all_models.py`. Depends on: nothing. No new inference engine (section 1a).

1. `configs/models.yaml` becomes the one registry: add `queue`, `group`, `languages`, `license`,
   `load_seconds`. Delete both `QUEUE_MAP`s and the script's copy; keep the Fish non-commercial note.
2. Residency: remove the unload-after-job calls; rely on `keep_alive` and the idle timer. Workers
   publish model state to Redis (with expiry, refreshed by heartbeat). Fix the stuck `loading` state.
3. One GPU lease across workers: a redis-py [`Lock`](https://redis.io/docs/latest/develop/clients/patterns/distributed-locks/)
   held, and extended, over load and generate. Before loading, the holder asks other workers to unload
   with a Celery [remote control command](https://docs.celeryq.dev/en/stable/userguide/workers.html)
   with replies. Standby Kokoro is exempt. Apply `GPU_MEMORY_LIMIT_GB`.
4. An unload that does not give the VRAM back (in-process vLLM is the likely case): the worker exits and
   Compose restarts it. Only for models where this is needed.
5. `/api/models/status`, status/load/unload and jobs delete as in section 2. The API never loads a model.
6. OpenAI surface: thin handler over a service shared with `/api/tts/generate`; non-blocking DB and
   dispatch; 404 unknown model; 400 unsupported format or a clone-only model with no voice; resolve
   voice profiles by UUID or name; per-model default voice; MP3, WAV, Opus, AAC, FLAC and raw PCM
   through ffmpeg with correct media types; `/v1/audio/voices`, `/v1/audio/models`, `/v1/models` with
   every id; optional bearer token (off when empty) compared with `secrets.compare_digest`; bounded wait.
7. Upgrade API dependencies (section 5), version from one place, `pyyaml` listed explicitly.

Checks: `ruff check`, `ruff format --check`, mypy if configured; unit tests with fake models and fake
Redis for queue routing, format conversion, voice resolution, auth on and off, 404/400, lease and
eviction, and "two jobs, one load". Watch each fail first. Existing tests are never loosened.

### Lane B: Docker, config, install, network access

Owns: `docker-compose*.yml`, `backend/Dockerfile*`, `backend/.dockerignore`,
`backend/requirements-worker.txt` (new), `.env.example`, `frontend/Dockerfile.*`,
`frontend/nginx.conf`, `frontend/.dockerignore`, `openspeakers.sh`, `setup-openspeakers.sh`,
`scripts/*.sh`. Depends on: section 2.

1. Rebuild `Dockerfile.worker` on `Dockerfile.base-gpu`, pinning `transformers==4.51.3` (the version
   the old base supplied) and VibeVoice's dependencies; code still mounted from `VIBEVOICE_REPO_PATH`
   with a repo-relative default.
2. `MODEL_STORE_DIR` mounted `:ro` everywhere at `/models`; point every model-path env there.
3. Shared service settings in one `requirements-worker.txt` and compose anchors; `build:` for every
   service and build order for the base image (compose `additional_contexts`). Pin git clones to
   commits and Python packages to the versions that resolve. Non-root everywhere.
4. Publish `${API_BIND_ADDRESS:-0.0.0.0}:${BACKEND_PORT:-8080}:8080`; keep Postgres and Redis on
   loopback; pass section 2 env.
5. New `docker-compose.openwebui.yml`: `backend` joins `default` and an
   [external network](https://docs.docker.com/reference/compose-file/networks/) named
   `${OPENWEBUI_NETWORK:?}` with alias `openspeakers-api` (not `backend`, which may clash there).
   Enabled by adding the file to `COMPOSE_FILE`, so a fresh install needs no such network. Document
   both variables in `.env.example` with placeholders only.
6. nginx proxies `/v1` and `/health` with a 600 s read timeout; `npm ci` in frontend images; Node 26.
7. Prod, offline and install scripts follow the same names; remove whichever script duplicates another.

Checks: `docker compose config -q` for each file combination (the Open WebUI overlay with a dummy
network name), shellcheck, hadolint, and `rg -n "<old store path>"` finds nothing in owned files.

### Lane C: UI, modelled on the Cropwright v0.8.0 library gallery

Owns: `frontend/src/**`, `frontend/static/**`, `frontend/package*.json`, `frontend/*.config.*`,
`frontend/tsconfig.json`. Depends on: section 2 only.

Reference (read-only, never edit or run anything there): the sibling repo's v0.8.0 worktree,
`CW = OpenProcessor/.claude/worktrees/int-v080/frontend/src` (branch `int/v080`, beside this repo;
**not** its main checkout). Read `CW/../CLAUDE.md` "Styling". Copy and trim files; add no UI library.
Both repos are AGPL-3.0; keep a short source note and add Lucide to an attribution line.

Audit of the current UI

- All pages: raw palette classes everywhere (ModelParams 99, settings 112, clone 73, history 64,
  models 55, batch 53), hand-written inline SVGs, `✓`/`⚠` glyphs as icons, four different h1 styles,
  ad-hoc widths, no shared Button/Card/Empty/Error components.
- Light/dark is half done: `/`, history, batch and models hard-code `text-white`/`bg-gray-800`, so
  they are unreadable in light mode. Cropwright is dark only: do the same, delete the theme toggle.
- `/`: marketing hero, feature cards, "Production Models", tech-stack badges, repeated CTAs; model
  list hard-coded (`routes/+page.svelte:39-49`). This is the "cheesy AI app". Remove; `/` opens TTS.
- `/about`: more marketing; fold licence and links into a small About dialog.
- `/tts` (710 lines): form, streaming audio, voices, scoring and history in one file; native option
  text carries status glyphs; "No jobs yet." as bare text.
- `/clone` (832 lines): `window.confirm` for delete; upload, list, rename and test mixed; voices are a
  long list, not a browsable collection.
- `/history`: hand-rolled list, icon buttons, no selection or error state.
- `/batch`, `/compare`: fake fixed-width progress bars (`compare/+page.svelte:360`), no skeletons.
- `/models`: dark-only status badges; status never changes (backend bug); no load or unload action.
- `/settings` (597 lines): mostly read-only system facts; reduce to GPU, storage, API endpoint and
  an Open WebUI setup snippet.
- Sidebar with marketing subtitle, ad-hoc toasts, "Live" GPU dot, background gradients.

Gallery pattern to mimic (source in `CW/`, target in `frontend/src/`)

| Source | Target and use |
| --- | --- |
| `routes/p/[project]/library/+layout.svelte` | `routes/+layout.svelte`: left sidebar, slim top toolbar (loaded-model chip, GPU), one scrolling pane |
| `lib/components/library/LibrarySidebar.svelte`, `lib/library/navEntries.ts`, `lib/components/ui/SidebarNav.svelte` | `components/shell/AppSidebar.svelte`, `lib/navEntries.ts`, `components/ui/SidebarNav.svelte`; groups Create (Speech, Batch, Compare), Library (Voices, History), System (Models, Settings) |
| `lib/components/library/{FilterBar,FilterChip,FilterClearAll}.svelte`; `search/BrowseFilters.svelte` (pattern only) | `components/gallery/`: History (model, status, text), Voices (model) |
| `lib/components/library/collections/CollectionCard.svelte` | `components/gallery/VoiceCard.svelte` (name, model, transcript state, match score, play); also model cards if clearer than a table |
| `lib/components/library/LibraryPhotoList.svelte`, `PhotoGridSkeleton.svelte` (page flow: header, filters, grid, more, empty) | `components/gallery/GalleryPage.svelte`, `GallerySkeleton.svelte` |
| `lib/selection.svelte.ts`, `lib/library/barClearance.svelte.ts`, `lib/components/library/LibraryBulkBar.svelte` | `lib/selection.svelte.ts`, `components/gallery/BulkBar.svelte` (History: delete, download; Voices: delete) |
| `lib/components/library/viewer/InfoPanel.svelte` (layout only) on `ui/Drawer.svelte` | `components/gallery/DetailDrawer.svelte`: player, waveform, text, parameters, download, reuse |

Do not copy `PhotoGrid`, `TimelineScrubber`, `justified` layout or virtual lists: audio cards need a
plain CSS grid. Use the existing page/`page_size` history API with a "Load more" button.

Base kit

| Source | Target |
| --- | --- |
| `app.css` (`@theme`, `@layer base`, `.btn*`, `.input`, `.select`, `.chip`, `.surface`, focus, reduced motion) | `app.css` (replace; drop detector and holdout tokens) |
| `lib/components/ui/{Button,Card,Section,PageShell,PageHeader,Badge,Chip,EmptyState,ErrorState,Skeleton,Segmented,Tabs,Kbd,Disclosure,FilePicker,DataTable,Drawer,Menu,Popover}.svelte` | `components/ui/` (copy each only when a page uses it) |
| `lib/components/ui/{Icon.svelte,iconRegistry.ts}` | `components/ui/` (only the icons used) |
| `lib/components/{Modal,ConfirmDialog,ShortcutOverlay}.svelte`, `lib/actions/trapFocus.ts` | `components/`, `lib/actions/` |
| `lib/components/Toast.svelte`, `lib/stores/toast.svelte.ts` | replace `ToastContainer` and `toasts*` |
| `lib/components/shell/{ErrorPage,NavigationProgress}.svelte` | `components/shell/` |
| `lib/designRules.scan.test.ts` | `lib/designRules.scan.test.ts` (adds vitest) |
| `../vite.config.ts`, `../sveltekit.options.js` (Kit 3 and Tailwind 4 wiring only) | same names |

Style rules: token classes only; no palette colours, `text-[Npx]`, Tailwind size utilities
(`text-caption`..`text-kpi` instead), `uppercase`, emoji or glyph icons; Inter and JetBrains Mono via
fontsource; every page is `PageShell` + `PageHeader`; one primary button per view; every list has
skeleton, empty and error states; confirmations use `ConfirmDialog`; icon buttons have labels; the
sidebar becomes a select below 768px.

Pages: Speech (text and generate on the left, model, voice and parameters on the right, player and
recent jobs below), Voices (card gallery, upload in a dialog, drawer for test and rename), History
(card gallery with filters, selection, bulk bar, drawer), Compare and Batch, Models (cards or
DataTable from `/api/models/status`, polled, load/unload), Settings. Show "Loading model" with elapsed
time. Split the three large pages into components. Add `/v1` to the dev proxy.

Order: upgrades and Tailwind 4 first (one commit each), then tokens and kit, shell, gallery pages,
other pages, scan test. Checks: `npm run check`, `npm run build`, `npm test`, `npm audit`. If `check`
cannot run on the host, report it for the wave.

## 5. Dependency upgrades (versions read from PyPI, npm and nodejs.org on 2026-12-20)

Order: frontend (C), API (A), images and workers (B). Verify each after install; let the resolver
reject, do not force.

1. Frontend: Node 26 LTS; `svelte` 5.63.0; `@sveltejs/kit` 3.5.3 (needs Node 22.17+,
   [guide](https://svelte.dev/docs/kit/migrating-to-sveltekit-3)); `adapter-static` 4.0.1;
   `vite` 8.4.4 ([guide](https://vite.dev/guide/migration)); `vite-plugin-svelte` 7.3.3; `tailwindcss`
   and `@tailwindcss/vite` 4.3.5 ([guide](https://tailwindcss.com/docs/upgrade-guide), drop autoprefixer
   and postcss); `typescript` ~6.0 (not 7 yet, as Cropwright); `svelte-check` 4.8.1; `axios` 1.22.0;
   `wavesurfer.js` 8.1.2 (major: check the player). Icon and font packages: take Cropwright's pins.
2. API: `fastapi` 0.168.3; `uvicorn` 0.58.0; `sqlalchemy` 2.1.10 with `psycopg[binary]` 3.3.10
   replacing psycopg2, since 2.1 [makes psycopg 3 the default](https://docs.sqlalchemy.org/en/21/changelog/migration_21.html);
   `alembic` 1.20.1; `pydantic` 2.14.4; `pydantic-settings` 2.16.4; `celery` 5.7.0; `redis` 8.2.1 (keep
   within kombu's bound); `ruff` 0.17.8; `pytest` 9.2.0. Lane B's worker requirements use the same pins.
3. ML: keep Python 3.12 and `torch`/`torchaudio` 2.10.0 cu128 (torch is 2.16.0 but torchaudio only
   2.11.1, and model libraries constrain it). Current: `kokoro` 0.9.4, `f5-tts` 1.2.0,
   `chatterbox-tts` 0.1.7, `qwen-tts` 0.1.1, `faster-whisper` 1.2.1. Upgrade ML stacks only after
   every model works, one worker at a time.
4. Postgres and Redis images: latest patch of the current major/minor, digest-pinned by B after
   checking Docker Hub.

## 6. Integration wave (coordinator only, after merging A, B, C)

1. `.venv/bin/pre-commit run --all-files`; `npm ci && npm run check && npm run build && npm test`.
2. Build base, then all images; Trivy HIGH/CRITICAL on each.
3. `nvidia-smi`; go on only if GPU 0 is free. Use no other GPU.
4. `GPU_DEVICE_ID=0`, `MODEL_STORE_DIR=<model store>` in the local env (owner or
   coordinator sets it; no lane reads `.env`). `docker compose up -d`; all healthchecks green.
5. Test upgrade of an existing database and an empty one; `docker compose exec backend pytest tests/ -v`.
6. `scripts/test_all_models.py`, one model at a time: all 11 ids, then a swap A, B, A. Record VRAM,
   load time, RTF; fill `load_seconds` and `vram_gb`.
7. OpenAI checks per model and format: non-silent, right media type and sample rate; 404/400/401 cases;
   one call from a second host through the published port, and one from a container on the external
   network by service name; token off and on. If an Open WebUI instance is available, speak
   one reply through it.
8. Browser (`DISPLAY=:11`, Playwright) at desktop and 430 px: every page, one generate, one clone,
   bulk delete, model load/unload; compare side by side with the Cropwright library screens.
9. Reds go back to the owning lane. Then write the docs (with short samples in `docs/samples/`).

## 7. Open questions for the owner

1. Which VibeVoice code should ship: your fork (private mount) or the public community fork pinned
   by commit? The second makes fresh installs work.
2. Dark theme only, like Cropwright: OK?
3. Decided: the API is published to the LAN and the token is optional, off by default. `/api` (voices,
   jobs, deletes) is unauthenticated even with a token, so the port belongs on a trusted network only.
4. Decided: home, non-commercial use; keep every model, including Fish S2-Pro and Orpheus.
5. Later, not now: integer keys, cursor paging (`tts.py:144,244` use `OFFSET`), generated frontend
   types, newer TTS models from `docs/MODELS.md`. Schedule any of these?

## 8. Wave 2: register the downloaded models the app does not load yet

Starts after the section 6 wave passes. Owner request 2026-12-20. Weights are in the model store
(`docs/MODELS.md` sections 2.4 and 3); nothing is downloaded again. A model counts as added only when it
generates audio on GPU 0 and survives a swap.

1. Fit an existing worker: Chatterbox Turbo, Qwen3-TTS 0.6B Base, Qwen3-TTS VoiceDesign, VibeVoice 7B.
2. New worker, cloning with a permissive licence: VoxCPM2, Zonos, MOSS-TTS-Local, MOSS-TTSD,
   MOSS-VoiceGenerator.
3. New worker, restricted licence (home use): Voxtral 4B (vLLM-Omni), XTTS-v2, IndexTTS-2, Higgs v3
   (community conversion, unverified provenance).

VibeVoice ASR models are speech recognition and stay out of scope.

## 9. Newer models to add (researched 2026-12-20)

Nothing downloaded or run; VRAM and quality are the publishers' figures unless marked AA ([Artificial Analysis arena](https://artificialanalysis.ai/text-to-speech/leaderboard),
blind-vote Elo on provider voices, not a cloning test). Card = `https://huggingface.co/<repo>`. All ungated. NC = non-commercial weights.
vO = [vLLM-Omni latest docs](https://docs.vllm.ai/projects/vllm-omni/en/latest/models/supported_models/) (may be ahead of v0.34.0); SG = [SGLang-Omni](https://github.com/sgl-project/sglang-omni).

| Rank, `hf download` id | Released | Size, VRAM | Clone / stream | Languages, licence | Serve | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| 1 quality+live `BreezeBlue/Breeze-TTS-2` | 2026-08 | 7.7 GB; 7.7 GiB (14.4 fast) | yes, needs transcript / yes | en, zh; NC | vO, own | AA 1232 |
| 2 quality `fishaudio/drama-3-int4` (unofficial quant) | 2026-10 | 22 GB; fit on 48 GB unverified | yes, needs transcript / yes | many; Fish Community (NC, no hosting for others) | SG | full model AA 1279, first |
| 3 live `Zyphra/ZONOS3-Mini-hf` | 2026-11 | 2.4 GB; not stated | yes, no transcript / yes | 43; Apache-2.0 | SG, Transformers from source | [vendor benchmark](https://www.zyphra.com/our-work/zonos3-mini); replaces Zonos v0.1 |
| 4 quality `bosonai/higgs-tts-3-4b` | 2026-06 | 9.3 GB; not stated | yes / yes | 100+; Boson NC | vO, SG | AA 1032; official, replaces our community copy |
| 5 live `inclusionAI/Ming-3.0-tts-0.5B` | 2026-09 | 3 GB; not stated | yes / not on card | 7; MIT | vO, own repo | AA "Ming-3.0-tts" 1174 (variant not named) |
| 6 quality `OpenMOSS-Team/MOSS-TTS-Local-Transformer-v1.5` + `OpenMOSS-Team/MOSS-Audio-Tokenizer-v2` | 2026-06 | 9 + 8.5 GB; not stated | yes / yes | 31; Apache-2.0 | SG, own | vendor: steadier cloning than v1.0 on disk |
| 7 quality `IndexTeam/IndexTTS-2.5` | 2026-08 | 5.5 GB; about 6 GB | yes / not on card | zh, en, ja, es, ar; bilibili licence | own; vO from a native bundle | card only; take instead of IndexTTS-2 |
| 8 live `software-mansion/Reverb-TTS` | 2026-10 | 6 GB repo; not stated | yes / not on card | 7; CC-BY-NC-4.0 | own | author's [Open TTS Leaderboard](https://huggingface.co/spaces/hf-audio/open_tts_leaderboard) table |
| 9 live `herimor/voxtream3` | 2026-12 | 1.6 GB; not stated | yes / full (text in, audio out) | 80; CC-BY-NC-4.0 | own | self-reported only; very new |

Order for wave 2: Breeze 2, ZONOS3-Mini, Higgs 3 (official), then Drama 3. These rank above Zonos v0.1, XTTS-v2 and the Higgs conversion in section 8.
Full `fishaudio/drama-3` (41.5 GB) is not practical here: its [recipe](https://recipes.vllm.ai/fishaudio/drama-3) asks for at least 48 GB, leaving nothing for anything else.
The int4 card was tested on A100 80 GB and H200 only (GPTQ-Marlin supports Ampere). SG is a second serving stack; section 1a chose our own workers, so try each model's own code first.

Reference transcription with word timestamps: **yes, upgrade from faster-whisper small.**

- Cheapest: stay on faster-whisper, set `WHISPER_MODEL=large-v3-turbo` (`mobiuslabsgmbh/faster-whisper-large-v3-turbo`, 1.6 GB, MIT; the library's own `turbo` alias). Do this first.
- Best candidate: `CohereLabs/cohere-transcribe-2.0-nano` (2026-12, 0.9 GB, Apache-2.0, 14 languages, word timestamps at 10 ms, Transformers 5.27+, Python 3.11+).
  Its [card](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) reports lower Open ASR Leaderboard WER than whisper-large-v3 (5.77 vs 8.24); timestamp accuracy and CPU speed are unmeasured here. It does not compare with whisper small.
- Not chosen: [`moondream/parakeet-ultra`](https://huggingface.co/moondream/parakeet-ultra) (CC-BY-4.0, word timestamps, no Chinese or Japanese);
  [`Qwen/Qwen3-ASR-0.6B`](https://huggingface.co/Qwen/Qwen3-ASR-0.6B) (needs `Qwen/Qwen3-ForcedAligner-0.6B` for timestamps, 11 languages).

## 10. Runtime model and GPU settings in the UI

Owner request 2026-12-21. Starts after the backend review merges; comes before section 8.

- `.env` keeps only installation facts: secrets, ports, paths, and `ALLOWED_GPUS` (the cards the
  stack may use at all, default `0`). Workers see exactly those cards.
- Postgres holds the changeable settings, edited in the UI and applied without a restart: per model
  GPU (or automatic), enabled, keep loaded, idle unload seconds, memory cap; global defaults. Values
  from `.env` and `configs/models.yaml` only seed the defaults.
- API: `GET /api/gpus` (index, name, memory total and free), `GET|PATCH /api/models/{id}/settings`.
  Workers read the settings before each load; a GPU change unloads the model first. Engines that bind
  a card at process start (vLLM) restart their worker.
- UI: Models page gets a card picker and the settings above, showing free memory and refusing a model
  that cannot fit.
- Checks: unit tests for resolution and fit; a live move of one model between two allowed cards.

## 11. Requests from the client app (relayed 2026-12-21)

Built together with section 10, after the current models pass.

- `POST /v1/audio/transcriptions` (OpenAI shape: file, model, language, `json` / `verbose_json` with
  timestamps), served by the ASR worker.
- `/v1/audio/speech`: complete files with a correct duration, bounded chunking of long text, and an
  `X-Audio-Seconds` response header.
- `/v1/models` and `configs/models.yaml`: `kind` (speech or transcription), capabilities, GPU,
  `best_for`; the status feed includes both kinds and reports errors.

## 12. Long-form and multi-speaker generation

Owner request 2026-12-21. Built with sections 10 and 11. Today text is capped at 4096 characters and
dialogue mode has two speakers sharing one voice setting.

- Speech page has two modes: Short (one voice) and Script (long-form, speaker turns).
- Script mode: up to 4 speakers (the model's limit), each mapped to a saved or preset voice; add,
  reorder and paste turns; speaker rotation across paragraphs.
- The worker splits long text at sentence boundaries, uses native multi-speaker generation where the
  model has it (VibeVoice, Dia) and otherwise generates turn by turn, then joins the parts into one
  audio file with progress, playback and download.
- Each model reports its speaker and length limits; the UI only offers what it can do.

## 13. Model feature gaps

Read-only audit 2026-12-20 of `feat/script-mode` against upstream cards and library source. Nothing was run or listened to.
State: missing = not reachable from the UI; partly = API only or incomplete; broken = offered but wrong. [W2] = section 8.

Exposed today:

- Kokoro: 7 preset aliases, speed. VibeVoice 0.5B: 12 presets, streaming, cfg, steps.
- VibeVoice 1.5B: cloning, 4-speaker script, cfg, steps. Fish S2: cloning, 4-speaker script, 6 tags, sampling, seed, speed.
- Qwen3: 9 speakers, style instruction (presets only), cloning, 10 languages. Orpheus: 7 voices, streaming, 6 tags, temperature, top_p.
- F5: cloning, speed, steps, CFG, sway, loudness, seed. Chatterbox: English cloning, sampling, seed.
- CosyVoice 2: cloning with or without transcript, style instruction. Parler: description, 6 presets, seed.
- Dia: 2-speaker script, cloning, 5 sounds, sampling, seed. ASR: auto transcript with timestamps, editable.

| Model | Gap | State | Source |
| --- | --- | --- | --- |
| vibevoice-1.5b | UI always sends cfg 3 / steps 20; the class says 1.3 / 10 and that 3 / 20 destroys speaker match | broken | `frontend/src/lib/params.ts`, `models/vibevoice_1p5b.py` |
| vibevoice-1.5b | Card supports English and Chinese only; 10 languages listed. "Speaker 0/1" picker is unclear | broken | <https://huggingface.co/microsoft/VibeVoice-1.5B> |
| vibevoice | 13 of 25 local presets (it, ja, ko, nl, pl, pt pairs, in-Samuel); those languages are listed with no voice | missing | <https://github.com/microsoft/VibeVoice/tree/main/demo/voices/streaming_model> |
| kokoro | 54 official voices; UI offers 7 (raw names work by API only); no es, hi, it, pt voice in the picker | partly | <https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md> |
| kokoro | ko and pl listed, not supported (read as English). Voice blending (`a,b`) rejected by `voice_pattern` | broken / missing | <https://github.com/hexgrad/kokoro/blob/main/kokoro/pipeline.py> |
| chatterbox | Tag chips `[laugh]` etc. belong to Turbo, not the loaded model; Turbo is in the pinned 0.1.6 wheel [W2] | broken | <https://huggingface.co/ResembleAI/chatterbox-turbo> |
| chatterbox | Multilingual, 23 languages (`mtl_tts`, V2 in 0.1.6; V3 needs a newer release); voice conversion (`vc.py`) | missing | <https://huggingface.co/ResembleAI/chatterbox> |
| f5-tts | "Remove silence" does nothing: `infer()` applies it only when `file_wave` is passed | broken | <https://github.com/SWivid/F5-TTS/blob/1.2.0/src/f5_tts/api.py> |
| f5-tts | Default base checkpoint is zh + en; 12 languages listed; community checkpoints for others not loadable | broken / missing | <https://github.com/SWivid/F5-TTS/blob/main/src/f5_tts/infer/SHARED.md> |
| f5-tts | cross_fade_duration (API only), fix_duration, speech editing | partly / missing | <https://github.com/SWivid/F5-TTS/tree/main/src/f5_tts/infer> |
| cosyvoice-2 | Instruction passed without `<\|endofprompt\|>`, which upstream's example includes (effect untested) | broken | <https://github.com/FunAudioLLM/CosyVoice/blob/main/example.py> |
| cosyvoice-2 | `[laughter]` `[breath]` `[cough]` `<strong>` chips; speed; cross-lingual mode; streaming; voice conversion | missing | <https://github.com/FunAudioLLM/CosyVoice/blob/main/cosyvoice/cli/cosyvoice.py> |
| cosyvoice-2 | Card lists zh en fr es ja ko it ru de; app adds pt, ar and omits it. "Voice design" text is wrong (needs a clip) | broken | <https://huggingface.co/FunAudioLLM/CosyVoice2-0.5B> |
| qwen3-tts | VoiceDesign (voice from text) and 0.6B variants, weights on disk [W2] | missing | <https://github.com/QwenLM/Qwen3-TTS> |
| qwen3-tts | temperature, top_p, top_k, max_new_tokens not passed; seed ignored; language "Auto"; x-vector-only choice | missing | <https://github.com/QwenLM/Qwen3-TTS> |
| qwen3-tts | Speaker descriptions and dialects not shown (API reports all 9 as English); instruction ignored for clones | partly | <https://github.com/QwenLM/Qwen3-TTS> |
| fish-speech-s2 | Free-form `[tags]` (15,000+, work when typed) shown as 6 chips; 80+ languages listed as 10 | partly | <https://huggingface.co/fishaudio/s2-pro> |
| fish-speech-s2 | Several reference clips per speaker; streaming; chunk_length, max_new_tokens (API only) | missing / partly | <https://github.com/fishaudio/fish-speech> |
| orpheus-3b | repetition_penalty, max_tokens (package 1.3 / 1200); `<sniffle>` `<groan>` chips | missing | <https://github.com/canopyai/Orpheus-TTS> |
| orpheus-3b | Voices `tara` (upstream's first) and `dan` rejected by the 0.1.0 package list; needs an override | missing | <https://pypi.org/project/orpheus-speech/0.1.0/> |
| orpheus-3b | Multilingual research checkpoints (7 pairs); zero-shot cloning via the pretrained model | missing | <https://github.com/canopyai/Orpheus-TTS> |
| parler-tts | 34 named speakers (Jon, Lea, Jenna...) for a stable voice; only by typing the name | partly | <https://github.com/huggingface/parler-tts/blob/main/INFERENCE.md> |
| parler-tts | Streaming (`ParlerTTSStreamer`), temperature | missing | <https://github.com/huggingface/parler-tts/blob/main/INFERENCE.md> |
| dia-1b | 5 of 21 nonverbal chips; `(whispers)` is not on upstream's list; max_tokens | partly | <https://github.com/nari-labs/dia> |
| dia-1b | Cloning a two-speaker dialogue from one [S1]/[S2] clip (saved voices go turn by turn) | missing | <https://github.com/nari-labs/dia> |
| ASR | No transcribe page or `/v1/audio/transcriptions` (section 11); language hint, translate, hotwords, initial_prompt | missing | <https://github.com/SYSTRAN/faster-whisper/tree/v1.2.1> |
| all | Batch page: no built-in voices, language or model settings. Preset lists show no gender or language | partly | `frontend/src/routes/batch`, `routes/tts` |
| all | `/v1/audio/speech` fixes `language="en"` and empty `extra` | partly | `backend/app/api/endpoints/openai_compat.py` |
| all | Seed box shown for every model; ignored by Qwen3, CosyVoice and Orpheus | broken | `frontend/src/lib/params.ts` |

Ordered work list (each with a unit test; paths under `backend/app/` or `frontend/src/`):

1. Wrong output: `lib/params.ts` (1.5B defaults 1.3 / 10, drop speaker picker, Chatterbox and Dia chips); `models/f5_tts.py` (remove silence with the library helper); `models/cosyvoice.py` (append the end-of-prompt token).
2. Honest metadata: `configs/models.yaml` and each class's `supported_languages` / `help_text` (Kokoro, 1.5B, F5, CosyVoice).
3. Voices: name, language, gender and description per preset in `configs/models.yaml`, served by `api/endpoints/voices.py`; add the missing ones in `models/{kokoro,vibevoice,orpheus}.py` and Parler; group the picker in `routes/tts`.
4. Controls and tags: `lib/params.ts` plus the class (Qwen3 sampling and seed, Orpheus repetition and length, CosyVoice speed and tags, Fish and Dia chips); per-model seed flag.
5. Batch and OpenAI parity: `routes/batch` reusing `ParamFields`; `openai_compat.py` language from the voice.
6. Bigger modes: section 8 (Turbo, VoiceDesign), then Chatterbox multilingual, CosyVoice cross-lingual, streaming for CosyVoice and Parler, voice conversion.

## 14. Order of work to finish (owner approved all, 2026-12-21)

1. Every current model and the speech-to-text worker pass (local faster-whisper).
2. Cloning on every cloning model, and model swapping.
3. Merge Script mode and per-model settings; rebuild and retest.
4. GPU and model settings in the UI (section 10).
5. Transcription endpoint (section 11) and a joint test with Open WebUI.
6. Newer and unused models (sections 8 and 9).
7. README, CLAUDE.md, CHANGELOG, `docs/MODELS.md`.

Later, not now: move speech-to-text to a Rust engine for speed, once this
backend works over the network.

## 15. Status and remaining work

Live run on the deployed stack, 2026-12-21, ended early when the GPUs were recalled.

Verified:

- Chatterbox Turbo cloning: four speakers pass both speaker scorers.
- Voice design, save to library, speak with F5-TTS (match 0.88).
- VibeVoice 7B two-speaker script.
- Orpheus on a chosen card with a 12 GB cap (first run); transcription of results.
- UI in headless Chromium at 1440 and 390 px: every page loads without console errors or
  overflow; cloning from an uploaded clip, reference playback in the voice drawer, history
  playback and download, and the model settings dialog work.
- Backend tests: 362 passed, 2 skipped; `test_version.py` fails only where the override file
  does not mount `pyproject.toml` and `VERSION`, and passes with them mounted.

Not verified:

- One saved voice scored across the other cloning models in one run.
- Voice conversion (Chatterbox, CosyVoice).
- Websocket audio chunks (CosyVoice, Fish, VibeVoice 0.5B, Parler).
- A second Orpheus generation in the same load, and the Orpheus decoder-card fix on a card
  other than the first (covered by a unit test only).
- Generating with a cloned voice and running a two-speaker script from the browser.

Left:

- The GPU worker images are rebuilt but their containers are stopped; start them with
  `docker compose up -d` when a card is free.
- Fixed without a GPU, so still to be watched on a card: VibeVoice 7B's worker now restarts on
  unload (a CPU run with the 1.5B weights shows Python releasing every tensor, so what stays is in
  torch's GPU allocator); an error on the Orpheus or CosyVoice generation thread now fails the job.

GPU pass on 2026-12-21 (host GPU 0, 11 GB cap), cut short when the card was recalled:

- One saved voice cloned by F5-TTS, Chatterbox and CosyVoice 2: ECAPA similarity to the reference
  0.74, 0.73 and 0.74; a different speaker scores 0.04. All transcripts match the text.
- Voice conversion with Chatterbox and CosyVoice 2: similarity 0.69 and 0.70, words unchanged.
- Websocket `audio_chunk` events arrive from CosyVoice 2 (4 chunks, first after 6 s) and Parler
  (15 chunks, first after 48 s including the model load).
- Still not verified: Qwen3 0.6B with that voice, VibeVoice 0.5B and Fish chunks, a second Orpheus
  generation in one load, generating with a cloned voice and a two-speaker script in the browser,
  speech requested from the Open WebUI container.
- Left to restore after that run: recreate the backend without the GPU overrides
  (`docker compose up -d --no-deps backend`), then pin `kokoro` and `f5-tts` to GPU 1 again, and
  delete the `zz-verify` voice and its jobs.

GPU pass on 2026-12-21, 13:19 to 13:35 UTC (host GPU 1, one model at a time, 8 GB cap on the
workers started with overrides):

- From the Open WebUI container: Kokoro speech, a saved voice on F5-TTS and transcription work.
- Headless Chromium on the deployed UI, no console errors: cloned a voice from an uploaded clip,
  generated and played with it (similarity 0.79 and 0.76), ran and played an F5-TTS two-speaker
  script, and a five-turn long Kokoro script (833 characters, 51 s of audio).
- Qwen3 0.6B spoke with that cloned voice (similarity 0.61).
- VibeVoice 0.5B websocket chunks: 72 chunks, first after 72 s including the model load; warm,
  40 chunks, first after 0.6 s.
- Orpheus 3B does not load under an 8 GB cap: vLLM has 0.25 GiB left for the KV cache and needs
  0.88 GiB at a sequence length of 8192. The model lists 7 GB in its settings, so admission lets it
  try. A second generation in one load is still not verified.
- Still not verified: Fish chunks, the Orpheus decoder-card fix on a card other than the first.
- Left over: the voices `zz-verify` and `zz-ui-clone` and the verification jobs from 12:55 to
  13:35 UTC are still in the library and history; their deletion was not permitted in this session.
