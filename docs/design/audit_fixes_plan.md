# Audit fixes plan (2026-12-22)

Main is at `cc49608` (review fixes merged, Docusaurus site merged). Code under `backend/`,
`frontend/src/`, `scripts/`, compose files and the installer is unchanged since the audited SHA
`a823572` (`git diff --stat a823572 HEAD -- backend frontend/src scripts docker-compose*.yml
setup-openspeakers.sh openspeakers.sh .env.example` prints nothing), so every audit line number
below still holds.

Sources, and which wins:

- Three audit reports and three adversarial refute reports in `.claude/work/audit/`
  (`env_docs_setup`, `structure_tests`, `security_efficiency`, each with `.refute.md`; proofs in
  `.claude/work/audit/proofs/`). **A refute verdict supersedes the report** (reclassification,
  BREAKS, RIGHT-SIZE). Where this plan disagrees with a refute, it says why with a measurement.
- Coordinator findings W1 to W5 and SC, re-verified for this plan (evidence quoted in each task).
- The owner decision of 2026-12-22 (W4): PostgreSQL 18 with pgvector and VectorChord; speaker
  voiceprints in the database, not in `.npy` files; audio stays in files.

Method: `codebase-audit` skill, sections 7 (right-sizing) and 8 (deliverable). Standards applied
to every task: `rules/database.md`, `rules/api.md`, `rules/docker.md`, `rules/python.md`,
`rules/svelte.md`, the `migration-safety` and `supply-chain-gate` skills, `standards/08`
("Runtime image contents"). Nothing in this plan is pushed, tagged or published by a lane.

## 0. Index

| ID | Area | Title | Class | Sev | Size | Lane |
| --- | --- | --- | --- | --- | --- | --- |
| DB1 | database | PostgreSQL 18 + pgvector + VectorChord image | owner decision | High | M | D |
| DB2 | database | Voiceprint tables (voice, job output) and migration 008 | owner decision | Medium | M | D |
| DB3 | database | Similarity scoring reads and writes vectors in the DB; backfill; no more `.npy` | owner decision | Medium | M | D |
| DB4 | database | "Closest library voice" lookup and duplicate hint | owner decision | Low | M | D |
| DB5 | database | PG17 to PG18 upgrade by dump and restore, for this host and for every install | LIVE on upgrade | High | M | D |
| DB6 | database | Store the reference's speech length; cold `GET /api/voices` stops decoding (EF-02) | LIVE | Medium | M | D |
| DB7 | database | Indexes for the job list order and the voice FK (EF-03, EF-04) | LATENT | Low | S | D |
| DB8 | database | Pool timeout answered as 503 (EF-05) | LATENT | Low | S | D |
| DB9 | database | `openspeakers.sh db reset/backup/restore` (S5, U1) | LIVE | Medium | S | D |
| DB10 | database | CI runs migrations on the same Postgres image; a `db` test tier | gap | Medium | S | D |
| BE1 | backend | Reference decode reads the whole file: 0.21 MB costs 1.76 GB (SE-01) | LIVE | High | S | U |
| BE2 | backend+frontend | One upload limit: one setting, every route, before the body is written, served to the UI (SE-02, B3, W5) | LIVE | Medium | M | U |
| BE3 | backend | Any web page can drive the API (SE-03) | LIVE | Medium | M | U |
| BE4 | backend | Long waits hold request threads; `/health` stalls (SE-04, EF-01, W5) | LIVE | Medium | S | U |
| BE5 | backend | Voice audio served with the wrong media type (SE-05) | LIVE | Low | S | U |
| BE6 | backend | Built-in voice in the wrong case accepted, then ignored or fatal (B1) | LIVE | Medium | S | R |
| BE7 | backend | `/v1` takes a deleted voice's UUID as a free-text voice (B2) | LIVE | Low | S | R |
| BE8 | backend | Dia and F5 convert to PCM16 without clipping (B4) | LATENT | Medium | S | R |
| BE9 | backend | Two MP3 encoders; timeout fails the job while a bad exit keeps the WAV (B5) | LATENT | Low | S | R |
| BE10 | backend | Revoke on cancel does nothing (B6) | LATENT | Low | S | R |
| BE11 | backend | Scoring queue looked up through Kokoro's registry entry (B7) | LATENT | Low | S | R |
| BE12 | backend | Remote ASR language names cut to 8 characters (B8) | LATENT | Low | S | R |
| BE13 | backend | Batch ZIP deflates audio in memory (EF-07) | LIVE (bounded) | Low | S | R |
| BE14 | backend | VibeVoice `torch.load(weights_only=False)` on any path (SE-06) | LATENT | Low | S | R |
| BE15 | backend | Kept-loaded Kokoro loads on the first request, 74 s after a restart (W1) | LIVE | Medium | S | R |
| BE16 | backend | Job search `ILIKE` wildcards unescaped (EF-03 part) | LATENT | Low | S | R |
| IM1 | images | Runtime images ship tests, other images' locks and dev tools; API deps unlocked (W2, SE-08) | LIVE | Medium | M | P |
| IM2 | images | A release check that lists the BUILT image (W2) | gap | Medium | S | P |
| IM3 | supply chain | The Trivy gate cannot assess: `config` crashes, `fs` walks worktrees and misses locks, GPU scans time out (SC) | LIVE | High | S | P |
| IM4 | supply chain | Frontend image: 39 HIGH/CRITICAL, all with a fix (SC) | LIVE | High | S | P |
| IM5 | supply chain | Worker lock CVEs (SE-07, SC) | LATENT | Medium | L (scoped) | P |
| IM6 | supply chain | GPU worker images never scanned (SC) | gap | Medium | S | wave |
| IM7 | CI | CI hooks job has no `hadolint` | LIVE on push | Medium | S | P |
| IM8 | tooling | `.gitignore` misses secret file patterns (SE-09) | LATENT | Low | S | P |
| IM9 | supply chain | Cloning-eval venv pins torch 2.8.0 (CVE-2026-24747) | LATENT | Low | S | P |
| IM10 | tests | `test_downloaded_models.py` fails bare when `scripts/` is absent (W3) | LIVE | Low | S | P |
| IM11 | docs | Contributor commands fail on the documented setup (S10) | LIVE | Medium | S | P |
| IN1 | install | README build command never builds the Kokoro image (S2) | LIVE | High | S | S |
| IN2 | install | Weights downloaded after start are not listed; restart step missing (S3) | LIVE | High | S | S |
| IN3 | install | No-GPU path fails with the documented `.env` (S4) | LIVE | High | M | S |
| IN4 | install | Updating a 0.2.0 install breaks compose, hides weights, and (now) its database (S6) | LIVE on release | Medium | M | S |
| IN5 | install | `vibevoice-repo` left to Docker, root-owned (S7) | LIVE | Medium | S | S |
| IN6 | install | `openspeakers.sh clean` prunes every project on the host (S8) | LIVE | Medium | S | S |
| IN7 | install | `HF_TOKEN` in `.env` is ignored by the downloader (S9) | LIVE | Medium | S | S |
| IN8 | install | Offline package drops optional models (S11) | LIVE | Low | S | S |
| IN9 | install | Setup ports, docker-group hint, missing `openspeakers.sh` (S12) | LIVE | Low | S | S |
| IN10 | install | Downloader keeps quotes from `.env` (S13) | LIVE | Low | S | S |
| IN11 | install | `openspeakers.sh` help and health wrong about workers (D1) | LIVE | Low | S | S |
| IN12 | config | `ENVIRONMENT` does nothing; `LOG_LEVEL` misses workers (E1) | LIVE | Low | S | S |
| IN13 | config | Two settings nothing reads (E2) | LATENT | Low | S | S |
| IN14 | config | `.env.example` untiered, omits advanced settings (E3) | LATENT | Low | S | S |
| IN15 | install | Four smaller traps (P1 to P4) | LATENT | Low | S | S |
| IN16 | install | Container logs never rotate | LATENT | Low | S | S |
| RL1 | release | Setup installs v0.2.0 files that do not match (S1) | LIVE on push | Critical | M | owner |
| TS1 | tests | Two behaviours with no test: WS dead-worker recheck, `/v1` speed clamp (T1 M14, M16) | gap | Medium | S | T |
| TS2 | tests | Conditional-only asserts and loose status asserts (T2) | LATENT | Low | S | T |
| TS3 | tests | Smoke cloning list hard-codes 7 of 17 cloners (T3) | gap | Low | S | T |
| TS4 | tests | Nothing checks the installer's file list (T4) | gap | Low | S | T |
| TS5 | tooling | Docs-vs-code guard checks links only (G1) | LATENT | Low | S | T |
| TS6 | docs | Stale docstrings and help (D2) | LIVE | Low | S | T |
| TS7 | docs | `wav.ts` says the upload rejects WebM (X2 remainder) | LATENT | Low | S | T |
| TS8 | frontend | TTS page judges VRAM fit against the default GPU (F1) | LATENT | Low | S | T |
| DOC1 | docs | Screenshots show the 0.2 UI and a machine path | LIVE (public) | Medium | S | wave |
| DOC2 | docs | docs-site pages to re-check after each lane | gap | Low | S | each lane |
| DOC3 | docs | CLAUDE.md and CHANGELOG for this round | gap | Low | S | coordinator |
| NS1 | standards | Frontend types are hand-written, not generated from the OpenAPI contract | gap | Low | L | phase 2 |
| NS2 | standards | SQL in route handlers and services (19 sites), no repository layer | gap | Low | M | phase 2 |
| NS3 | standards | Existing tables use UUID primary keys inside the database | gap | Low | L | decision |
| NS4 | frontend | nginx sends no security headers | gap | Low | S | phase 2 |

## 1. Severity summary

| Severity | Count | IDs |
| --- | --- | --- |
| Critical | 1 | RL1 (owner-gated release) |
| High | 8 | DB1, DB5, BE1, IM3, IM4, IN1, IN2, IN3 |
| Medium | 23 | DB2, DB3, DB6, DB9, DB10, BE2, BE3, BE4, BE6, BE8, BE15, IM1, IM2, IM5, IM6, IM7, IM11, IN4, IN5, IN6, IN7, TS1, DOC1 |
| Low | 37 | the rest, including NS1 to NS4 |

By area: database 10, backend 16, images and supply chain 11, install and config 16 plus RL1,
tests and tooling 8, docs 3 plus one owner step, phase-2 standards 4. Total 69 tasks, of which 64
are lane or wave work in this round, RL1 is the owner's, and NS1 to NS4 are scoped for phase 2.

Not tasks (refuted or churn, appendix C): F2, F3, EF-06, B9 as its own PR, X1 here (upstream),
the refute's "mypy declared nowhere" (wrong, see appendix C), CLAUDE.md WebSocket line (fixed on
main in `cc49608`).

## 2. Lanes, file ownership and sequencing

All lanes branch from `main` at `cc49608`, in `.claude/worktrees/<name>`, sharing the main
checkout's `.venv` and `frontend/node_modules`. Light checks only in a lane: unit tier
(`cd backend && POSTGRES_HOST=db.invalid REDIS_HOST=redis.invalid .venv/bin/python -m pytest tests -m "not integration and not db" -q`
from the lane, with `../.venv`), `ruff`, mypy, `npm run check` and `npm test`, hooks on touched
files. No compose, no image build, no database server, no GPU in a lane.

Coordinator before the lanes start: `.venv/bin/pip install pgvector==0.5.1` in the main checkout's
`.venv` (lane D imports it; lane P adds it to the requirements and locks), and read
a search of the standards kit for a Postgres image to see whether OpenProcessor's
canonical Postgres image has landed in the standards kit (it had not on 2026-12-22).

| Lane | Branch | Model | Tasks | Owns (only this lane edits these) |
| --- | --- | --- | --- | --- |
| P platform | `chore/runtime-images` | Sonnet, high | IM1 to IM5, IM7 to IM11 | `backend/Dockerfile*`, `backend/.dockerignore`, `backend/requirements*.txt`, new `backend/requirements-dev.txt` and `backend/requirements.lock`, `backend/requirements-worker*.{txt,lock}`, `scripts/lock-worker-requirements.sh`, `frontend/Dockerfile.prod`, `frontend/.dockerignore`, `docker-compose.override.yml`, the `build:` blocks of `docker-compose.yml`, `.github/workflows/ci.yml` install steps and hadolint, `.pre-commit-config.yaml`, `scripts/release/*`, `.gitignore`, `scripts/cloning_eval/requirements.txt`, `backend/tests/test_downloaded_models.py`, `CONTRIBUTING.md`, `docs-site/docs/developer-guide/*` |
| S setup | `fix/install-and-config` | Sonnet, high | IN1 to IN16 | `setup-openspeakers.sh`, `openspeakers.sh` (everything but the `db)` case), `install.sh`, `scripts/download-models.sh`, `scripts/package-offline.sh`, `README.md`, `.env.example`, worker `command:` lines and a logging anchor in `docker-compose*.yml`, `backend/app/core/config.py` (deletions), `backend/app/main.py` line 54 only, `docs/PLAN.md` header, `docs-site/docs/getting-started/*`, `docs-site/docs/configuration/*`, `docs-site/docs/operations/commands.md`, `docs-site/site.config.ts` quick start |
| R speech | `fix/speech-path` | Sonnet, high | BE6 to BE16 | `backend/app/services/speech.py`, `services/audio.py`, `api/endpoints/tts.py`, `api/endpoints/openai_compat.py` (`_voice_for`, speech handler), `tasks/tts_tasks.py` (`_save_audio`, line 211), `core/registry.py`, `core/celery.py`, new `backend/app/gpu/preload.py`, `models/{dia_tts,f5_tts,vibevoice}.py`, `asr/whisper.py`, `docs-site/docs/architecture/model-manager.md`, `docs-site/docs/api-reference/openai-compatible.md` |
| U uploads and browser safety | `fix/uploads-and-origin` | Sonnet, high | BE1 to BE5 | `models/_ref_audio.py`, `services/uploads.py`, `services/transcription.py`, `api/endpoints/voices.py`, `api/endpoints/transcriptions.py`, `openai_compat.py` (`/v1/audio/transcriptions` handler only), `api/endpoints/system.py`, `api/websockets.py`, `backend/app/main.py` (middleware), `core/config.py` (new settings), new `backend/app/core/waits.py`, `frontend/nginx.conf` (and a template), `frontend/src/lib/components/voices/AudioInput.svelte`, new `frontend/src/lib/stores/limits.svelte.ts` and `frontend/src/lib/api/limits.ts`, `frontend/src/routes/+layout.svelte`, `docs-site/docs/configuration/advanced.md` (two settings), `docs-site/docs/guides/{voice-cloning,transcribe,open-webui}.md`, `docs-site/docs/api-reference/overview.md` |
| D database and vectors | `feat/pgvector-voiceprints` | **Opus**, high | DB1 to DB10 | new `docker/postgres/Dockerfile`, the `postgres` service and volumes in `docker-compose.yml`, `docker-compose.prod.yml`, `docker-compose.offline.yml`, the `services.postgres` block of `ci.yml` and a `db` step, `backend/alembic/**`, `backend/app/db/**` (new `embeddings.py`), `backend/app/eval/**`, `backend/app/tasks/eval_tasks.py`, `backend/app/core/database.py`, `backend/app/services/voices.py`, new `api/endpoints/voice_matches.py`, `schemas/voices.py`, `frontend/src/lib/components/voices/VoiceDrawer.svelte`, `frontend/src/lib/api/voices.ts`, `openspeakers.sh` `db)` case, `scripts/docker_push.sh`, new `scripts/db/upgrade-postgres-18.sh`, `scripts/guards/tiers.toml`, `backend/tests/test_migrations.py`, `docs-site/docs/operations/backup-restore.md`, `docs-site/docs/architecture/overview.md`, `docs-site/docs/about/license-and-credits.md` |
| T tests and guards | `test/coverage-and-guards` | Sonnet, medium | TS1 to TS8 | new test files, `backend/tests/test_model_features.py`, `test_smoke.py`, `scripts/test_all_models.py`, `scripts/eval_speaker_similarity.py`, `scripts/guards/guards.toml`, `backend/app/core/config.py` line 14 comment, `docs/MODELS.md` line 18, `frontend/src/lib/wav.ts`, `frontend/src/routes/tts/+page.svelte`, `docs-site/docs/developer-guide/testing.md` (after P) |

Shared files and how they are sequenced:

| File | Edited by | Rule |
| --- | --- | --- |
| `backend/app/api/endpoints/voices.py` | U (create, `/test`, audio), R (B7 line via the constant), D (store speech length, dispatch embedding, delete) | U owns it. R does not edit it: U uses `registry.SCORING_QUEUE` after rebasing on R. D does its voices.py step last, after rebasing on U. |
| `backend/app/main.py` | U (middleware), S (line 54), D (router include, TimeoutError handler) | Merge S, then U; D adds its two hunks after rebasing on U. |
| `backend/app/core/config.py` | S (delete `ENVIRONMENT`, two dead fields), U (`ALLOWED_HOSTS`), T (one comment) | Separate hunks; merge order resolves. |
| `openai_compat.py` | R (`_voice_for`, speech), U (transcription handler) | Different functions; R merges first, U rebases. |
| `tasks/tts_tasks.py` | R (`_save_audio`, line 211) | D leaves the `.npy` skip at lines 77 to 83 as it is (DB3, trap). |
| `docker-compose.yml` | P (`build:` blocks, `project:` context), S (worker `command:` loglevel, logging anchor), D (`postgres` service, volumes) | Separate blocks; merge P, S, then D. |
| `docker-compose.prod.yml`, `.offline.yml` | D (postgres image), S (none) | D only. |
| `.github/workflows/ci.yml` | P (install steps, hadolint), D (postgres service, `db` step) | Merge P first; D rebases. |
| `.env.example`, `README.md` | S | U and D give S nothing: U documents its two settings in `docs-site` and in `.env.example` after rebasing on S (append to S's ADVANCED block). |
| `CHANGELOG.md`, `CLAUDE.md` | coordinator only | After the wave (DOC3). |
| `requirements-worker.txt` and all locks | P | P adds `pgvector==0.5.1` for D, and re-locks once. |
| `openspeakers.sh` | S (all but `db)`), D (`db)` case) | Merge S first. |
| `scripts/guards/tiers.toml` | D (new `db` tier) | T asks nothing of it; T's new tests are unit tier by path. |

Merge order: **P, S, R, U, D, T** (all `--no-ff`). Reasons: P changes how the backend installs
dev tools and adds `pgvector` to the locks (D needs it); S rewrites `.env.example`, README and
`openspeakers.sh` that U and D append to; R adds `SCORING_QUEUE` that U uses; D's voices.py and
main.py hunks sit on U's; T's tests cover the merged code (M14 on U's `websockets.py`, T4 on S's
installer). Lanes start in parallel; a lane whose step depends on an earlier lane does that step
last and rebases first.

After each merge the coordinator runs the hooks on the merged tree and the unit tier. Every
migration lives in lane D only (one head).

## 2b. Corrections from the pre-coding review (they supersede the cards)

An independent review measured every card before coding (2026-12-22). Each correction below is part
of the card it names; where a card and this section disagree, this section wins. Coordinator
decisions on the three open choices:

- **B-1 (BE3):** adopted as written. `ALLOWED_HOSTS` stays empty by default; localhost, `*.localhost`,
  IP literals and service names always pass; `setup-openspeakers.sh` writes the machine's host names
  (lane S, after U merges); the 400 names the setting; CHANGELOG "Upgrading" names it.
- **F-7 (BE2):** first option: nginx's limit is rendered strictly above the API envelope, so the API
  answers every over-limit upload with its JSON 413.
- **F-14 (DB4):** the duplicate hint shows in `VoiceDrawer.svelte` for a voice created in the last
  10 minutes; no new component.

### Blocker

#### B-1 · BE3 · blocker — the Host rule breaks the UI by host name, and the card's own control expects the opposite

- Evidence: BE3 step 2 allows only `localhost`, `*.localhost`, IP literals, service names and
  `ALLOWED_HOSTS` (default empty). nginx forwards `proxy_set_header Host $host`
  (`frontend/nginx.conf:11`, `:48`), so a browser at `http://my-server:5200` reaches the backend
  with `Host: my-server` and `Sec-Fetch-Site: same-origin`. That request counts as a browser request, and the host
  is not allowed, so it gets 400. Every GET fails too, and the whole UI goes dark. The refute's own
  table has this case (`test_se03_alt.py:51`, "UI prod nginx via hostname (no ALLOWED_HOSTS)").
  Yet the BE3 controls say "UI through nginx by LAN IP and host name … all 200", and Done-when
  says "works … by host name". You cannot tell DNS rebinding (`Host: rebind.evil.example`, same-origin)
  apart from a real host name, so no code change satisfies both. Every existing install
  that browses by name would break on upgrade.
- Correction (a decision is needed before lane U starts; record it in the card):
  1. Keep the rule. Add to BE3: "The default `ALLOWED_HOSTS` is empty. `setup-openspeakers.sh`
     writes `ALLOWED_HOSTS=$(hostname),$(hostname -f)` into a new `.env` and offers to add it
     to an existing one (lane S, after U merges, coordinator follow-up). The 400 body says `Host
     <name> is not allowed; add it to ALLOWED_HOSTS`. CHANGELOG 'Upgrading from 0.2.0' names it."
  2. Change the BE3 control to: "by host name with `ALLOWED_HOSTS=<name>` → 200; without → 400
     naming the setting."
  3. Change the wave step 9 and 11 text the same way.

---

### Fix before the lane starts

#### F-1 · all lanes (section 2) · fix-before-lane — the lane test command points at a venv that does not exist in a worktree

- Evidence: section 2 says `cd backend && … .venv/bin/python -m pytest …` "from the lane, with
  `../.venv`". In `.claude/worktrees/<name>/backend`, `../.venv` means
  `.claude/worktrees/<name>/.venv`, and that folder does not exist (the venv is shared and lives
  only in the main checkout).
- Correction: `cd backend && POSTGRES_HOST=db.invalid REDIS_HOST=redis.invalid SKIP_KOKORO_TESTS=1
  ../.venv/bin/python -m pytest tests -m "not integration and not db" -q`.
  The expected baseline is 407 passed and 1 skipped.

#### F-2 · DB10 · fix-before-lane — the `db` marker needs `pyproject.toml`, which no lane owns

- Evidence: `addopts = "--strict-markers"` and the marker list are in the root `pyproject.toml:68-73`.
  `scripts/guards/check_tier_matrix.py:96-103` fails when a tier names a marker that is not
  registered there, so the hook turns red. `test_migrations.py` mixes `@pytest.mark.integration`
  (3 tests) and `@pytest.mark.unit` (3 static tests). Moving it to `db` means re-marking those 3
  tests, not just changing `tiers.toml` paths. `tiers.toml` `[tier.unit].runs` still says
  `-m 'not integration'`.
- Correction: add `pyproject.toml` (`[tool.pytest.ini_options].markers` only) to D's owned files.
  DB10 step 2 then reads: "register `db: needs the openspeakers Postgres image` in
  pyproject.toml; re-mark the 3 integration tests of test_migrations.py `db`; change the unit tier's
  `runs` to `-m 'not integration and not db'`; the static tests stay `unit`."

#### F-3 · DB3 · fix-before-lane — `embed_voice` dispatch makes the SQLite tests talk to Redis, and `sqlite_app.py` is not in D's list

- Evidence: `tests/sqlite_app.py:37-44` replaces `apply_async` only for `generate_tts`,
  `clone_voice`, `transcribe_reference` and `align_reference`. DB3 step 4 adds
  `eval.embed_voice.apply_async` to `create_voice_profile` and `/from-job`. Under the unit tier
  (`REDIS_HOST=redis.invalid`), every existing create-voice test would publish to an unreachable
  broker and get a 500. DB2's trap says lane D owns `sqlite_app.py` "for this purpose", but section 2
  does not list it.
- Correction: add `backend/tests/sqlite_app.py` to D's owned files. In DB3 step 4 add: "add
  `eval_tasks.embed_voice` to SqliteApp's recorder tuple, and assert in the create test that
  `api.sent` holds one `embed_voice` on `registry.SCORING_QUEUE`." Every new dispatch passes
  `queue=SCORING_QUEUE` explicitly, because `core/celery.py` `task_routes` belongs to R.

#### F-4 · DB3 / BE15 · fix-before-lane — D edits `core/celery.py`, which R owns

- Evidence: DB3 step 3 says "D adds one call there after rebasing on R". Section 2 gives
  `core/celery.py` to R only, and the shared-file table does not list it.
- Correction: add a row to the shared-file table: "`core/celery.py` | R (SCORING_QUEUE routes,
  preload in `announce_queues`), D (one backfill dispatch in `announce_queues`) | R merges first; D
  appends one line after the preload call." Lane R's brief should say that the hook body ends with the
  preload call, so D's addition is a clean append.

#### F-5 · DB4 · fix-before-lane — the router include belongs in `api/router.py`, not `main.py`, and no lane owns it

- Evidence: routers are included in `backend/app/api/router.py:9-13`, not in `main.py`. The
  shared-file table gives D a "router include" hunk in `main.py`.
- Correction: add `backend/app/api/router.py` (one `include_router(voice_matches.router)` line) to
  D's owned files. Remove "router include" from the `main.py` row, so D's only `main.py` hunk is the
  DB8 handler.

#### F-6 · DB6 · fix-before-lane — the fix edits R's `services/speech.py` and writes from a GET through pure functions

- Evidence: `check_reference` is `services/speech.py:48`, which R owns. `unfit_reason` and `model_fit`
  (`services/voices.py:32,51`) take no session, and they are called from `_response`
  (`api/endpoints/voices.py:41`, U), from `check_fit` (`speech.py:60`, R) and from
  `resolve_voice`. Step 3's "NULL → compute once and store" would add a `db` parameter through
  files owned by three lanes and put a write on `GET /api/voices`.
- Correction for DB6:
  1. Leave `check_reference` as it is.
  2. A new helper `services/voices.py::speech_seconds(path) -> float` (D) returns
     `len(audio) / sr` from `prepare_reference(path, 24000, min_seconds=0)`. Create and
     `/from-job` store it (D's voices.py hunk, after U).
  3. `unfit_reason` reads `profile.reference_speech_seconds` when it is set. Otherwise it falls back
     to today's cached `short_reference`, and it never writes.
  4. The NULL rows are filled by DB3's `eval.backfill_voiceprints` on the worker, in the same
     pass.
  5. The test still spies `prepare_reference` with 0 calls after the backfill. Add the exactly-3.0 s
     boundary case.

#### F-7 · BE2 · fix-before-lane — the nginx and API limits are equal, so the "API's 413 through nginx" Done-when cannot pass

- Evidence: step 5 sets nginx `client_max_body_size` to `MAX_UPLOAD_MB` + 1 MB. The API middleware
  refuses a declared `Content-Length` over `MAX_UPLOAD_MB` + 1 MB. nginx checks `Content-Length` at
  header time and answers with its own HTML 413 before proxying, so any upload over the envelope
  gets nginx's page, not the API's JSON. Done-when requires "through nginx … the API's 413".
- Correction: render nginx at twice `MAX_UPLOAD_MB` (or `MAX_UPLOAD_MB` + 64), strictly above the
  API envelope, so the API is the one that refuses. Alternatively, change Done-when to "nginx
  answers 413 above the envelope; between `MAX_UPLOAD_MB` and the envelope the API's 413". Prefer
  the first.

#### F-8 · BE2 · fix-before-lane — step 5 needs two files lane U does not own

- Evidence: `frontend/Dockerfile.prod:12` does `COPY nginx.conf /etc/nginx/conf.d/default.conf`. A
  template must instead go to `/etc/nginx/templates/default.conf.template`, and P owns that file and
  is editing its final stage for IM4. The `frontend` service has `env_file: []`
  (`docker-compose.yml:298`), so `MAX_UPLOAD_MB` reaches nginx only through a new
  `environment: MAX_UPLOAD_MB: ${MAX_UPLOAD_MB:-50}` entry. envsubst has no `:-default`, so compose
  must supply the default. U does not own `docker-compose.yml`.
- Correction: add to the shared-file table:
  - "`frontend/Dockerfile.prod` | P (IM4 `apk upgrade` block), U (the nginx COPY line → templates
    path, plus a `/docker-entrypoint.d/` script if it does the arithmetic) | P first."
  - "`docker-compose.yml` `frontend.environment` | U | after S."

#### F-9 · BE2 · fix-before-lane — the vitest for `AudioInput.svelte` cannot be written with the installed tools

- Evidence: `vite.config.ts` sets `test.environment: 'node'`. `package.json` has no
  `@testing-library/svelte`, `jsdom` or `happy-dom`. Every existing test is a pure `src/lib/*.test.ts`.
- Correction: replace "vitest: AudioInput refuses a file over the served limit" with "a pure helper
  `uploadProblem(bytes, limitMb)` in `frontend/src/lib/api/limits.ts`, used by `AudioInput.svelte`,
  with `limits.test.ts` covering under, equal and over". Do not add new test dependencies.

#### F-10 · BE3 · fix-before-lane — the WebSocket rule leaves the no-Origin case undefined, and Vite's proxy breaks LAN dev

- Evidence:
  - Step 3 accepts only "Origin in CORS list or Origin host == Host host". Non-browser clients and
    Starlette's TestClient send no `Origin`. `tests/test_api_clients.py:104` (and TS1's new M14 test)
    open `/ws/jobs/{id}` that way.
  - The Vite proxy uses `changeOrigin: true` for `/ws` (`frontend/vite.config.ts:7,26`), so through
    the dev overlay the backend sees `Host: backend:8080`. A browser on `http://<LAN-IP>:5200` sends
    an Origin that is not in the CORS list and not equal to `backend`, so the socket closes with 1008.
- Correction:
  1. Add to step 3: "no `Origin` header → accept (not a browser)."
  2. Add: "`Host` is a service name (request came through the Vite proxy) → accept when the Origin's
     host passes the same `host_ok` rule as step 2." An attacker's origin still fails `host_ok`.
  3. Add the control "dev overlay over LAN IP: `/ws/gpu` opens" to wave step 9.

#### F-11 · BE4 · fix-before-lane — the new `async def` handlers would block the event loop

- Evidence:
  - `/api/voices/{id}/test` uses the sync `Session` from `Depends(get_db)`. Step 4 has the
    `async def` body call `db.get(...)` and `db.rollback()` on the loop.
  - After BE2, `save_upload` (sync file I/O, up to `MAX_UPLOAD_MB`) also runs in that body.
  - `transcribe_file` is fine only if the whole call goes through `to_thread`.
  - "When `borrowed_tokens >= total_tokens` answer 503" is check-then-act.
- Correction:
  1. The whole blocking body runs in a sync function passed to `anyio.to_thread.run_sync(fn, …,
     limiter=WAITS)`: profile lookup, `db.rollback()`, `save_upload`, dispatch, `.get()`. The
     `async def` only gates and awaits.
  2. Gate with `WAITS.acquire_nowait()` → `anyio.WouldBlock` → 503 `Retry-After`. Release in
     `finally`, and run the thread on the default limiter, because a limiter cannot be borrowed
     twice by one task. Do not compare `borrowed_tokens`.
  3. API checked on anyio 4.16.0 (installed): `to_thread.run_sync(func, *args, abandon_on_cancel,
     cancellable, limiter)`; `CapacityLimiter.acquire_nowait`. Cite anyio "Working with threads".

#### F-12 · DB3 · fix-before-lane — "assert the folder is empty" fails on the existing clean-WAV cache

- Evidence: `_resolve_reference_path` (`eval_tasks.py:42-58`) calls `prepare_reference_to_file`,
  which writes `${AUDIO_OUTPUT_DIR}/voices/_clean/<sha1>.wav` (`_ref_audio.py:295-300`). DB3 keeps that
  path.
- Correction: the red test asserts that no `*.npy` exists under `AUDIO_OUTPUT_DIR` and that
  `voices/_embed` does not exist, not that the folder is empty.

#### F-13 · DB2 / DB3 / DB4 · fix-before-lane — new queries without plan tests (rules/database.md)

- Evidence: only `nearest_voices` (DB4) and the DB7 queries have plan tests. `get_voice` (lookup by
  `(voice_profile_id, encoder)`), the upserts, and the backfill's "voices without a row" anti-join
  are new queries with none.
- Correction: add db-tier plan tests:
  - `get_voice` at 20,000 rows uses `voice_embeddings_voice_profile_id_encoder_key`, which is the
    name the naming convention gives (`uq: %(table_name)s_%(column_0_N_name)s_key`).
  - The backfill anti-join uses that index or a hash anti-join with no Seq Scan on
    `voice_embeddings` per voice.
  - The FK on `job_embeddings.job_id` is served by its unique index.
  - Repository tests need a migrated database. Move the `scratch` fixture from
    `test_migrations.py` into a `tests/db_fixtures.py` or `conftest.py` that D owns, and name it in
    DB2.

#### F-14 · DB4 · fix-before-lane — the duplicate-hint UI has no file

- Evidence: step 3 ("shown on the new voice right after creation") names no component. D owns only
  `VoiceDrawer.svelte` and `api/voices.ts`. The create flow lives in other components (the clone
  dialog and the voices page), which no lane owns.
- Correction: either show the hint inside `VoiceDrawer.svelte` when the drawer opens on a voice
  younger than N minutes, which needs no new file, or name the create-flow file and add it to D's
  list.

#### F-15 · DB5 / IN10 · fix-before-lane — a hidden dependency: D's script must use S's `scripts/lib/env.sh`

- Evidence: IN10 says the shared `setting()` helper is "used by … DB5's script". DB5 says only "reads
  it from .env the same way compose does". `scripts/lib/env.sh` is also missing from S's
  owned-file list.
- Correction:
  - Add `scripts/lib/env.sh` (new) to S's list.
  - Fix its interface in the plan now: `setting KEY [DEFAULT]` prints the value after stripping
    one pair of quotes and an unquoted trailing comment (a space, then `#…`).
  - DB5 then reads: "source `scripts/lib/env.sh` (after rebasing on S); never `source .env`."

#### F-16 · IM1 · fix-before-lane — the dev target overwrites the runtime image tag

- Evidence: `docker-compose.override.yml` sets no `image:` for `backend`, so step 6's
  `build: {target: dev}` builds under `open_speakers-backend:latest`. On this host `.env`'s
  `COMPOSE_FILE` includes the overlay (tests need it), so wave step 2's `docker compose build`
  makes `:latest` the dev image. IM2 then fails on it, and `docker_push.sh` (which pushes
  existing images, line 17) could publish it. The frontend already avoids this with
  `image: open_speakers-frontend:dev`.
- Correction:
  - IM1 step 6: `backend: image: open_speakers-backend:dev, build: {target: dev}`.
  - Wave step 2: build release images with `COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml
    docker compose build`, then build the overlay separately.
  - IM2 control: `check_image_contents.sh open_speakers-backend:dev` → exit 1.

#### F-17 · IM2 · fix-before-lane — the check cannot run on the frontend or postgres images, and the push hook has two possible owners

- Evidence: the script runs `pip list` inside the image. nginx-alpine and postgres have no
  `pip`/Python, yet wave step 2 runs it on all ten images ("/app absence only" is not in the card).
  For the `docker_push.sh` call, the card says "P adds the call … or D adds it".
- Correction:
  - Add a `--no-python` flag (or skip the `pip` check when `command -v pip` fails in the image) and
    exit 0 when `/app` is absent.
  - Give the `docker_push.sh` call to **D** (D owns the file and adds the postgres image there);
    P only ships the script.

#### F-18 · IM3 · fix-before-lane — `--file-patterns` misses IM1's new `backend/requirements.lock`, and `config` refuses `--ignore-unfixed`

- Evidence:
  - The pattern `pip:requirements-worker-[a-z0-9]+\.lock` does not match `requirements.lock`, so the
    API lock that IM1 adds would go unscanned.
  - trivy 0.76.2 `config --help` has no `--no-progress` and no `--ignore-unfixed`; `fs` and `image`
    have both. Verified flag sets: `fs`/`image`: `--exit-code --file-patterns --ignorefile
    --ignore-unfixed --no-progress --skip-dirs --timeout`; `config`: the same without
    `--no-progress` and `--ignore-unfixed`.
- Correction:
  - Use `--file-patterns 'pip:requirements(-worker-[a-z0-9]+)?\.lock$'`.
  - The gate drops or refuses `--ignore-unfixed` in `config` mode (refuse with exit 2 and a message).
  - Add the red/green check "fs report lists eight locks".

#### F-19 · S / T · fix-before-lane — `config.py` lines 13 and 14 are one hunk

- Evidence: S deletes `ENVIRONMENT` at `config.py:13` (IN12). T rewrites the orphan comment at
  `config.py:14` (TS6), which sits directly below it. Git cannot merge adjacent edits from two
  branches, so the merge will conflict.
- Correction: move the line-14 comment to S (IN12 deletes it or moves it above `LOG_LEVEL`). Remove
  `backend/app/core/config.py line 14 comment` from T's list and from TS6.

#### F-20 · S / U (and D) · fix-before-lane — `docs-site/docs/configuration/advanced.md` is owned twice

- Evidence: S owns `docs-site/docs/configuration/*`, and IN14 edits `advanced.md`. U owns
  `configuration/advanced.md` (BE2, BE3). D may touch `configuration/gpus.md`. The shared-file table
  has no row for these files.
- Correction: add the row "`configuration/advanced.md` | S (IN14 tiers), U (`MAX_UPLOAD_MB`,
  `ALLOWED_HOSTS`) | S first; U appends its two entries after rebasing." Remove `configuration/*`
  as a glob from S and list S's pages by name.

#### F-21 · section 2 · fix-before-lane — "T owns new test files" collides with every lane

- Evidence: T's owned list starts with "new test files". DB1 to DB9, BE1 to BE16, IN1 and IM10 each
  create their own test files (`test_postgres_image.py`, `test_voiceprint_repository.py`, fake-docker
  tests, README parser, …).
- Correction: T owns only the files that TS1 to TS8 name. Each lane owns the new test files its own
  cards name. Name them in the cards where they are unnamed: DB5/DB9 → `tests/test_db_scripts.py`;
  IN1/IN3/IN5/IN6/IN11 → `tests/test_install_scripts.py`; BE3 → `tests/test_origin_guard.py`;
  BE4 → `tests/test_waits.py`.

---

### Notes (no change needed before the lanes, but tell the lane)

- **N-1 · DB2 trap is resolved by measurement.**
  - SQLite: `pgvector.sqlalchemy.VECTOR(192)` plus `Index(..., postgresql_using="vchordrq",
    postgresql_ops=...)` compile under `Base.metadata.create_all` on SQLite, and a vector round
    trip works. `BigInteger().with_variant(Integer, "sqlite")` plus `Identity(always=True)` already
    works at `models.py:128`. Even `postgresql.insert().on_conflict_do_update` executes on SQLite
    (SQLAlchemy 2.1.10). Only `<=>` (cosine distance) fails on SQLite, and DB4 already fakes the
    repository. No `skip_sqlite` handling is needed. Remove that branch from the trap.
  - PG18: `alembic.autogenerate.compare_metadata` against tables made from the models reports
    **no diffs and no warnings**, with or without `ischema_names`, because importing
    `pgvector.sqlalchemy` registers `ischema_names["vector"]` (verified: `True`). Drop the `env.py`
    step from the trap, since importing the models is enough.
  - pgvector 0.5.1 has `py.typed`, so mypy needs no override.
  - The value read back is a `list`, not ndarray; wrap it with `np.asarray(..., dtype=np.float32)`.
- **N-2 · DB4 plan test is feasible as written (measured).** 20,000 unit vectors, single-list
  `vchordrq` index, `ANALYZE`, query `WHERE encoder = :e AND voice_profile_id <> :me ORDER BY
  embedding <=> :q LIMIT 5` → `Limit -> Index Scan using ix_voice_embeddings_embedding`, with
  the filters applied as `Filter:`. There is no Seq Scan.
- **N-3 · BE2 library check.** `starlette.middleware.body_limit.RequestBodyLimitMiddleware` exists
  in the pinned Starlette 1.11.2. Measured under FastAPI 0.168.3: a declared `Content-Length` over
  the limit gets a **plain-text** `413 Content Too Large` and the handler is not called. A
  chunked body over the limit raises a Starlette `HTTPException(413)` that reaches the app's
  handler (API shape). The custom declared-length layer is therefore justified, but only for the
  response shape. It must use `_error()` so `/v1/*` gets OpenAI's error shape. Because it sits
  outside `RequestIDMiddleware`, its 413 has `request_id: null`, which is acceptable; say so.
- **N-4 · BE15.** `load_model` with `keep_alive=-1` sets `_keep_until = inf`. `_set_keep_alive(None)`
  never clears inf (`manager.py:202-206`), so a user who later turns off `keep_loaded` keeps the
  model loaded until the next eviction. Send `keep_alive=None` instead: the resolved `keep_loaded`
  already blocks idle unload (`manager.py:312-326`). Verified: every worker runs `--pool=threads
  --concurrency=1`, so there is one `ModelManager` per container and the preload serves later
  jobs. `pinned` skips the lease at `manager.py:175` and `:237`. Only `kokoro` is `standby`.
- **N-5 · BE1.** `chatterbox.py:97-98` decodes a conversion **source** in full and then `check_length`
  refuses anything over 30 s. Under the 120 s cap, a 10-minute source is refused with "is 120 s long".
  Have `check_length` read `sf.info` on the original file before preparing, or accept the message
  and say so in the card.
- **N-6 · IM1.** `requirements-dev.txt` as `-r requirements.txt` + tools resolves runtime ranges again
  over the `--no-deps` lock, so the dev and runtime package sets drift. Use `-c requirements.lock`
  plus tools in the `dev` stage. In the lane the Dockerfile split cannot be built (no image builds),
  so the first proof is the wave. Say so in the lane brief.
- **N-7 · IN16.** Put `logging: *default-logging` inside the existing `x-service` anchor
  (`docker-compose.yml:48`), which every service merges. That is one hunk and cannot collide with
  P's `build:` blocks or D's `postgres:` rewrite; `gpu-base` does not need it.
- **N-8 · IN4.** S merges before D, so "this step after rebasing on D" can never happen in-lane.
  Make it explicitly a coordinator follow-up commit after D, and take it out of S's brief.
- **N-9 · shared docs.** `docs-site/docs/developer-guide/testing.md` is P's (glob) and T's ("after
  P"), and it is not in the shared-file table. P's IM11 docs must also document
  `-m "not integration and not db"`, which exists only after D, so add the row with order P → D → T.
- **N-10 · DB3.** After the backfill sets `embedding_path = NULL`, voice delete
  (`voices.py:471-474`) no longer removes that voice's `.npy`. That is expected, because removal is
  owner-gated (appendix D), but add it to the appendix D line so the orphan files are counted.

## 3. Area: database (lane D, Opus)

Documented patterns read for this area (cite these in the lane's commits):

- pgvector-python README, SQLAlchemy section (github.com/pgvector/pgvector-python, read
  2026-12-22): `from pgvector.sqlalchemy import VECTOR` (also `Vector`), `mapped_column(VECTOR(n))`;
  an approximate index is an `Index(..., postgresql_using=..., postgresql_ops={'embedding':
  'vector_cosine_ops'})`; nearest neighbours with `order_by(Model.embedding.cosine_distance(q)).limit(k)`;
  with psycopg 3, `register_vector(dbapi_connection)` in an `event.listens_for(engine, "connect")`
  listener when raw arrays are used. Pin `pgvector==0.5.1` (the version OpenAudio and OpenProcessor
  pin).
- VectorChord indexing page (vchord.pgsty.com/docs/vchord/usage/indexing/, read 2026-12-22):
  `CREATE INDEX ON items USING vchordrq (embedding vector_cosine_ops)`; "Without any options, the
  index has a single list, which suits tables under 100,000 rows"; `vchordrq.probes` is "Empty for
  a single-list index".
- docker-library/postgres PR 1259: from PostgreSQL 18 the image sets `PGDATA` to
  `/var/lib/postgresql/18/docker` and the `VOLUME` to `/var/lib/postgresql`; a volume at the old
  `/var/lib/postgresql/data` makes the entrypoint refuse to start.
- Sibling implementations to copy, not re-derive: OpenProcessor's `docker/postgres/Dockerfile`
  (image), OpenProcessor `docker-compose.yml` `postgres:` service (volume at `/var/lib/postgresql`),
  OpenAudio `backend/app/db/models/speakers.py` and `backend/alembic/versions/0001_baseline.py`
  (vector column, `vchordrq` index, a migration-local `Vector` type so the revision imports no live
  code).

### DB1 — PostgreSQL 18 + pgvector + VectorChord image

**Class:** owner decision (2026-12-22) · **Severity:** High (blocks DB2 to DB5) · **Size:** M ·
**Reachable by:** every install.

**Bug.** The stack runs `postgres:17.12-alpine` (`docker-compose.yml:94`, `docker-compose.offline.yml:7`,
CI `ci.yml` backend service). The Open* standard is one Postgres image with pgvector and
VectorChord.

**Evidence.** `docker exec open_speakers-postgres ... show server_version` → `17.12`.
`rg -n 'image: postgres' docker-compose*.yml` → two hits, both 17.12-alpine. OpenProcessor's image
builds from `pgvector/pgvector:0.8.7-pg18-trixie@sha256:ab49…`, adds VectorChord 1.5.0 (pgsty fork,
SHA-256 checked), rebuilds gosu 1.20 on Go 1.26 (CVE-2025-68121 in the base's gosu), holds pgdg
packages and runs `apt-get upgrade` for Debian fixes, and preloads `vchord` in
`postgresql.conf.sample`. The base image is already local (`pgvector/pgvector:0.8.7-pg18-trixie`).

**Root cause.** The stack predates the shared standard.

**Fix.**

1. Copy `OpenProcessor/docker/postgres/Dockerfile` to `docker/postgres/Dockerfile` unchanged except
   the `LABEL` title (`openspeakers-postgres`) and the comments that name OpenProcessor files. If the
   canonical version has landed in the standards kit, copy that instead and say so in the commit.
2. `docker-compose.yml` `postgres:`: `build: {context: ./docker/postgres}`, `image:
   open_speakers-postgres:latest`, volume **`postgres18_data:/var/lib/postgresql`** (new key; the old
   `postgres_data` key stays declared, unused, so compose never removes it and DB5 can find it),
   `shm_size: 256m`, `stop_grace_period: 60s`; keep the healthcheck, `127.0.0.1` port and
   `no-new-privileges`.
3. `docker-compose.prod.yml`: `image: davidamacey/openspeakers-postgres:${VERSION}`; `.offline.yml`
   the same tag; `scripts/docker_push.sh` builds, scans (IM3) and pushes it with the others.
4. `docs-site/docs/about/license-and-credits.md`: VectorChord is AGPL-3.0 (same as this project),
   pgvector PostgreSQL licence.

**Traps.** ⚠️ Mounting the new image at `/var/lib/postgresql/data` refuses to start (PR 1259); a
compose file that keeps the old key and path would also point PG18 at a PG17 data folder. ⚠️ The
first build downloads the `.deb` and builds gosu (network); the base `pgvector` image is local.
⚠️ The OS-refresh `ARG` keeps a warm cache stale; the release build passes a new value (see
OpenProcessor `build_and_publish.sh`). ⚠️ `CREATE EXTENSION vchord` needs the preload; the sample
config edit covers a plain start, so no `-c shared_preload_libraries` is needed in compose.

**Tests.** Red: `tests/test_postgres_image.py` (db tier) asserts `SELECT extversion FROM pg_extension`
lists `vector` and `vchord` after migration 008, and `SHOW server_version_num` ≥ 180000; on today's
stack it fails (17.12, no extensions). Control: `pg_isready` healthcheck green; IM2's image check
passes on the postgres image (no tests/dev tools inside).

**Done when.** The wave's stack runs PG18 with both extensions and the Trivy gate (IM3) passes on
the image.

### DB2 — Voiceprint tables and migration 008

**Class:** owner decision · **Severity:** Medium · **Size:** M · **Reachable by:** every cloned
job and every voice.

**Bug.** ECAPA voiceprints (192 floats, `app/eval/similarity.py`) are cached as `.npy` files whose
path is stored in `voice_profiles.embedding_path`, a column that also holds model clone artefacts
(`.pt`). Generated-output voiceprints are computed and thrown away. Nothing can ask "which voice is
this closest to".

**Evidence.** Live (read-only): `select count(*), count(*) filter (where embedding_path like '%.npy') …
from voice_profiles` → `45|40|0` (45 voices, 40 `.npy`, 0 other artefacts);
`tts_jobs`: `535` rows, `125` scored, `75` with a voice. `eval_tasks.py:63-95` writes
`AUDIO_OUTPUT_DIR/voices/_embed/<id>.npy`. Memory note `gotcha_voice_id_resolution.md`: "Don't reuse
`embedding_path` for new caching schemes … add a dedicated column."

**Root cause.** A file cache standing in for a database column.

**Fix.**

1. Models (`app/db/models.py`), following `rules/database.md` (integer key inside, FK indexed):
   - `voice_embeddings`: `id bigint GENERATED ALWAYS AS IDENTITY` PK; `voice_profile_id uuid NOT
     NULL` FK → `voice_profiles.id` `ON DELETE CASCADE`; `encoder varchar(64) NOT NULL` (the value
     of `similarity._MODEL_SOURCE`); `embedding vector(192) NOT NULL`; `created_at timestamptz NOT
     NULL default now()`; unique `(voice_profile_id, encoder)` (serves the lookup by voice);
     `vchordrq` index on `embedding vector_cosine_ops` (serves DB4).
   - `job_embeddings`: same shape with `job_id uuid` FK → `tts_jobs.id` `ON DELETE CASCADE`, unique
     `(job_id, encoder)`; no vector index (no query needs one: index only for a named query).
2. Migration `008_voiceprints.py`: `CREATE EXTENSION IF NOT EXISTS vector`, `… vchord`, both tables,
   names through `op.f()` under the existing convention (`ix_voice_embeddings_embedding`, PK
   `voice_embeddings_pkey`, etc.), a comment on each index naming its query. Use a migration-local
   `Vector(sa.types.UserDefinedType)` as OpenAudio's `0001_baseline.py:82-89` does: the test
   `test_migrations.py` allows only `alembic`, `sqlalchemy` and stdlib imports in a revision
   (`ALLOWED_IMPORT_ROOTS`, line 27). Downgrade drops the tables, not the extensions.
3. Repository module `app/db/embeddings.py` (SQL only here): `get_voice(db, voice_id, encoder)`,
   `put_voice(...)` (upsert on the unique key), `put_job(...)`, `nearest_voices(db, embedding,
   encoder, limit, exclude_id)`.
4. `schemas/voices.py` unchanged except DB4's new response.

**Traps.** ⚠️ `alembic check` must report no diff: reflection of a `vector` column and of a
`vchordrq` index with ops may show a false diff; measure, and if so register the type for reflection
in `env.py` (`connection.dialect.ischema_names["vector"]`) — find the documented way in the pgvector
or Alembic docs first, do not guess. ⚠️ `tests/sqlite_app.py` creates every table on SQLite: check the
`VECTOR` column and the `postgresql_using` index compile there (measure; if not, give the two tables
`info={"skip_sqlite": True}` handling in `sqlite_app.py`, which lane D owns for this purpose).
⚠️ Workers import `app.db.models`, so every worker image needs `pgvector` (lane P adds it to
`requirements-worker.txt` and `APP_PACKAGES` and re-locks). ⚠️ A future encoder with another
dimension needs its own column or table: the `encoder` column records which model made a row; it
does not make the dimension variable.

**Tests.** Red: db-tier `test_migrations.py` (existing: fresh upgrade, round trip, one head,
`op.f()`, no app imports) with 008 added, plus `test_voiceprint_repository.py` (put, get, upsert
replaces, cascade on voice delete). Watch the cascade test fail with the FK made `ON DELETE NO
ACTION`. Control: the existing migration tests stay green; unit tier green.

**Done when.** `alembic upgrade head` on an empty PG18 database and on the restored live dump both
succeed; `alembic check` is clean; one head.

### DB3 — Scoring reads and writes vectors in the database; backfill; no more `.npy`

**Class:** owner decision · **Severity:** Medium · **Size:** M · **Reachable by:** every cloned
job (`compute_similarity`), `/voices/{id}/test`.

**Bug.** `compute_similarity` loads the reference voiceprint from `.npy` and writes it to
`embedding_path`; the output voiceprint is discarded.

**Evidence.** `backend/app/tasks/eval_tasks.py:67-95` (`np.load`, `np.save`, `profile.embedding_path
= str(target)`).

**Root cause.** As DB2.

**Fix.**

1. `compute_similarity`: reference voiceprint from `embeddings.get_voice(db, profile.id, ENCODER)`;
   if absent, compute it with `speaker_embedding(_resolve_reference_path(profile))` and `put_voice`;
   compute the output voiceprint, `put_job`, score with the existing `cosine_similarity`, write
   `speaker_similarity`. End the read transaction (`db.rollback()`) before the ECAPA computation and
   open a new one to write (rule: no transaction across a long computation).
2. Delete `_embedding_cache_path`, `_load_or_compute_reference_embedding`'s file path and `np.save`.
3. Backfill task `eval.backfill_voiceprints` on the scoring queue, idempotent: for each voice
   without a row, read its `.npy` if `embedding_path` ends in `.npy`, accept it only if shape is
   `(192,)` and the norm is within 1e-3 of 1, else compute from the reference; `put_voice`; then set
   `embedding_path = NULL` for that voice when it was a `.npy`. Never delete the `.npy` files
   (owner-gated, appendix D). Dispatch it once from `worker_ready` of the worker that consumes the
   scoring queue (lane R adds the hook point in `core/celery.py` for BE15; D adds one call there
   after rebasing on R).
4. New voices: dispatch `eval.embed_voice(voice_id)` after create and `/from-job` (voices.py, after
   rebasing on U), so DB4 can answer without waiting for a clone.
5. Not an alembic data step: ECAPA lives only in the worker image, and a revision may not import app
   code.

**Traps.** ⚠️ Keep the `.npy` skip in `tts_tasks.py:77-83`: an upgraded install carries `.npy`
paths until the backfill has run, and a job in that window must still skip them (the v0.2.0 bug).
Remove it one release later (note in CHANGELOG). ⚠️ The speechbrain weights cache under
`AUDIO_OUTPUT_DIR/_models` stays a file (model weights, not data). ⚠️ The score must not change:
the stored reference vector is the same ECAPA output; the backfill check compares the `.npy` with a
recomputed vector for 3 voices in the wave (cosine ≥ 0.999).

**Tests.** Red (unit, fakes for `speaker_embedding`): `compute_similarity` on a job whose voice has no
row computes once, stores both rows, writes the score, and writes no file under `AUDIO_OUTPUT_DIR`
(assert the folder is empty); a second job for the same voice calls `speaker_embedding` once (only
the output). Backfill: a valid `.npy` is imported and `embedding_path` cleared; a wrong-shape `.npy`
is recomputed; a `.pt` path is left alone. Control: a job without a voice is skipped as today; a
failed embedding leaves `speaker_similarity` NULL.

**Done when.** In the wave all 45 voices have a `voice_embeddings` row (40 imported, 5 computed),
`rg -n 'np\.save|\.npy' backend/app` shows only the `tts_tasks.py` skip, and a new clone writes a
`job_embeddings` row and a score.

### DB4 — "Closest library voice" lookup and duplicate hint

**Class:** owner decision · **Severity:** Low · **Size:** M · **Reachable by:** Voices page.

**Bug.** No way to find a library voice by sound, or to see that a new voice duplicates one.

**Evidence.** No route or query uses voiceprints (`rg -n 'embedding' backend/app/api` → only the
delete loop at `voices.py:471`).

**Root cause.** Voiceprints were not queryable (files).

**Fix.**

1. `GET /api/voices/{voice_id}/similar?limit=5` (new router `api/endpoints/voice_matches.py`, thin
   handler over `embeddings.nearest_voices`): `limit` 1 to 20; returns `[{voice_id, name,
   similarity}]` with `similarity = 1 - cosine_distance`, excluding the voice itself; 404 for an
   unknown voice, 409 with "not scored yet" when the voice has no row.
2. UI: `VoiceDrawer.svelte` shows "Sounds like" with the top matches, labelled with the existing
   `matchTier` from `frontend/src/lib/format.ts` (no new threshold: F2 is NOT A DEFECT and the 0.5
   band is documented).
3. Duplicate hint: the same list, shown on the new voice right after creation (when its embedding
   arrives) if the first match is "Same speaker". No server-side refusal.

**Traps.** ⚠️ With 45 rows the planner seq-scans; the plan test must load enough rows. ⚠️ `limit`
is bounded; `ORDER BY embedding <=> :q LIMIT :k` with `WHERE encoder = :e` — check the plan still
uses the index with the filter (vchordrq prefilter is documented on the Filtering page; read it).

**Tests.** Red: db-tier plan test inserts 20,000 random unit vectors, `ANALYZE`, `EXPLAIN` of the
repository query shows `Index Scan using ix_voice_embeddings_embedding` and no `Seq Scan on
voice_embeddings`; API test (SQLite app with the repository faked) for 404, 409, ordering and
self-exclusion. Watch the plan test fail with the index dropped. Control: `GET /api/voices` unchanged.

**Done when.** The drawer shows matches for a cloned voice in the wave; the plan test passes in CI
(DB10).

### DB5 — PG17 to PG18 upgrade by dump and restore

**Class:** LIVE on upgrade · **Severity:** High (data appears lost) · **Size:** M ·
**Reachable by:** this host, and every existing install that takes the new compose files.

**Bug.** A new major needs dump and restore. With DB1 a user who updates gets an empty PG18 on a new
volume: voices and history seem gone (they are in the old volume).

**Evidence.** v0.2.0 and today both use the volume key `postgres_data` at
`/var/lib/postgresql/data` (`git show v0.2.0:docker-compose.yml` lines 12 and 22). Live volume:
`open_speakers_postgres_data`. Folder names change the project name (S5 evidence:
`openspeakers_postgres_data` for a clone named `OpenSpeakers`).

**Root cause.** Major-version upgrade has no path.

**Fix.** `scripts/db/upgrade-postgres-18.sh`:

1. Resolve the project name from `docker compose config --format json` (`.name`); find the old
   volume by labels `com.docker.compose.project=<name>` and `com.docker.compose.volume=postgres_data`
   (never a hard-coded name: the S5 bug). None → "nothing to upgrade", exit 0.
2. If the new volume already holds a cluster (`PG_VERSION` exists) → refuse.
3. Stop `backend` and every worker (writers). Dump with `pg_dump -Fc` from the running PG17
   container if it is up, else from a temporary `postgres:17.12-alpine@sha256:84962f…` container on
   the old volume (`--rm`, no published port). Dump to `backups/pg17-<timestamp>.dump` (P2 ignores
   `backups/`).
4. Start the new `postgres` service, wait healthy, `pg_restore --exit-on-error --no-owner -d`.
5. Compare row counts of `voice_profiles`, `tts_jobs`, `model_settings`, `alembic_version` between
   dump source and target; mismatch → stop, print both, leave both volumes.
6. Start `backend` (migration 008 runs), then the workers.
7. Print, never run: the command to remove the old volume, for the owner.

**Traps.** ⚠️ Run against the live data only after a rehearsal on a copy (wave step 6). ⚠️ The dump
is made with PG17 tools, restored with PG18's `pg_restore` (newer reads older: supported).
⚠️ `--no-owner` because roles match by name only if `POSTGRES_USER` matches; the script reads it
from `.env` the same way compose does (P1: do not `source .env`). ⚠️ Disk: the dump is small
(535 jobs); say the free space needed when the dump would exceed 1 GB.

**Tests.** Red: a unit-tier pytest runs the script with a fake `docker` on `PATH` (the pattern the
setup audit used) and asserts: volume found by label, no `volume rm`, `pg_restore --exit-on-error`, counts
compared, backend started after restore. Control: no old volume → exit 0 and no docker writes. The
real proof is the wave rehearsal (section 9 step 6).

**Done when.** Rehearsal and live cutover end with equal counts and all 45 voices playable; the old
volume still exists.

### DB6 — Store the reference's speech length (EF-02, right-sized)

**Class:** LIVE · **Severity:** Medium · **Size:** M · **Reachable by:** first `GET /api/voices`
after every backend start; also every TTS submit with a saved voice (`check_fit`).

**Bug.** `model_fit` decodes every reference clip to measure speech length after trim; cached per
process.

**Evidence.** Refute re-run: cold 6.39 s with 45 `prepare_reference` calls, warm 0.03 s. Refute
SE-01: the same path decodes a clip uploaded under a model with no minimum on the next cold list.

**Root cause.** A property of the stored clip is recomputed at read time.

**Fix.** (Refute RIGHT-SIZE: no cursor paging for a 45-row list.)

1. Migration 009 (lane D, after 008): `voice_profiles.reference_speech_seconds double precision`
   NULL.
2. `check_reference` at upload already decodes: return the trimmed length and store it at create
   and `/from-job` (voices.py, after rebasing on U).
3. `unfit_reason` compares the stored number; NULL → compute once and store (lazy backfill for old
   voices), never on every list.

**Traps.** ⚠️ The stored number must come from the same `prepare_reference` call at 24 kHz, or the
verdict moves at the 3.0 s boundary (test exactly 3.0 s). ⚠️ BE1 caps the decode; store the length
measured under the cap.

**Tests.** Red: cold list with `prepare_reference` spied → 0 calls when every voice has the column
set (proof script `test_list_voices_cost.py`). Control: `test_reference_minimum.py`,
`test_voice_fit.py` green.

**Done when.** Cold `GET /api/voices` with 45 voices answers under 0.2 s in the wave.

### DB7 — Job list and voice FK indexes (EF-03, EF-04, right-sized)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Bug.** `tts_jobs` has indexes on `model_id`, `status`, `batch_id` only; `list_jobs` sorts by
`created_at`; `voice_profile_id` (FK used by the voice list aggregate and the voice delete) has none.

**Evidence.** Refute: ORM and migrations checked, only those three indexes; `models.py:45` no
`index=True`.

**Fix.** In migration 009: `ix_tts_jobs_created_at_id` on `(created_at DESC, id DESC)` (query:
`list_jobs` order), `ix_tts_jobs_voice_profile_id` (queries: `_attach_similarity_stats`, delete
update). Comments name the queries. Cursor paging stays a standards item: refute RIGHT-SIZE (no
measured cost at 536 rows); recorded in appendix E.

**Traps.** ⚠️ Plain `CREATE INDEX` on a populated table: fine at this size, no traffic during the
upgrade (the backend is stopped while it migrates).

**Tests.** db-tier plan tests at 100,000 jobs: page 1 of `list_jobs` uses the new index (no Sort on
`tts_jobs`); the similarity aggregate uses `ix_tts_jobs_voice_profile_id`. Control: ordering and
filters unchanged (existing job list tests).

### DB8 — Pool timeout answered as 503 (EF-05, right-sized)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Bug.** `core/database.py:24-29` `pool_size=10, max_overflow=20`, default 30 s wait; a pool timeout
is a 500.

**Fix.** `pool_timeout=5`; an exception handler maps `sqlalchemy.exc.TimeoutError` to 503 with
`Retry-After: 5`, same error shape (main.py, after U). `max_overflow` stays until BE4's limiter is
measured in the wave (refute: decide from the limiter numbers); record the decision in the commit.

**Tests.** Red: a route that raises `sqlalchemy.exc.TimeoutError` → 503 with `Retry-After`. Control:
other errors keep their codes.

### DB9 — `openspeakers.sh db reset/backup/restore` (S5, U1)

**Class:** LIVE · **Severity:** Medium (S5 reclassified Medium by the refute; U1 matters more now:
a restore that silently half-applies loses vector data too) · **Size:** S.

**Bug.** `db reset`: hard-coded volume name, `rm -f` on a running container, `exec` into a stopped
backend (`openspeakers.sh:434-441`). `db restore`: plain `pg_dump`, `psql` without
`ON_ERROR_STOP`, reports "Restored" after errors (`:449-468`, U1 unverified by run).

**Fix.**

1. Reset: stop backend and all eight workers; `docker compose exec -T postgres dropdb --force` then
   `createdb`; `docker compose up -d backend` (migrations run at start); restart what was running;
   drop the `|| true`; the warning says audio files are kept.
2. Backup: `pg_dump -Fc` to `backups/openspeakers_<ts>.dump`. Restore: `pg_restore --clean
   --if-exists --exit-on-error --no-owner` into the same image (extensions present), non-zero exit
   on error.
3. `docs-site/docs/operations/backup-restore.md`: the new commands, that voiceprints are in the
   database, and that a restore needs the openspeakers Postgres image.

**Traps.** ⚠️ Restoring into a server without `vchord` preloaded fails on the index; the page says
so. ⚠️ Old `.sql` backups restore with `psql -v ON_ERROR_STOP=1`; keep that branch by file suffix.

**Tests.** Fake-docker trace: reset has no `volume rm` and no `exec backend` after `stop backend`;
answering "no" runs nothing; restore of a dump file calls `pg_restore --exit-on-error`. Wave: backup
then restore on the scratch project from DB5's rehearsal, counts equal.

### DB10 — CI migrations on the same Postgres image; a `db` tier

**Class:** gap · **Severity:** Medium · **Size:** S.

**Bug.** CI's backend job uses `postgres:17.12-alpine` (`ci.yml` services) and runs `-m "not
integration"`; `test_migrations.py` is in the integration tier (`tiers.toml`), so no migration test
runs in CI. With DB2 the migration needs `vector` and `vchord`.

**Fix.**

1. CI backend job: build `docker/postgres` with `docker buildx build --load` (GitHub Actions cache,
   actions pinned by SHA as the hooks require), `docker run -d -p 5432:5432` it, wait for
   `pg_isready`; drop the `services.postgres` block. The published image cannot be used until the
   owner publishes it.
2. `tiers.toml`: new tier `db` (marker `db`, needs `postgres` only): `test_migrations.py`,
   `test_postgres_image.py`, the repository and plan tests. Unit run becomes `-m "not integration
   and not db"`; CI adds a step `pytest -m db`.
3. Answer the review question for this step: it proves migrations and query plans on the real
   server, which no other CI step proves; it builds one image the other jobs do not build.

**Tests.** `check_tier_matrix` passes; a planted bare constraint name fails the CI `db` step
(migration-safety step 8, verified locally by the coordinator, not pushed).

## 4. Area: backend, uploads and browser safety (lane U)

### BE1 — Reference decode reads the whole file (SE-01, right-sized)

**Class:** LIVE · **Severity:** High · **Size:** S · **Reachable by:** anyone who reaches the API,
or any web page (BE3), default config.

**Bug.** `_ref_audio._decode` (`models/_ref_audio.py:68,75`) reads the whole file as float64 before
any length check.

**Evidence.** Refute re-run of `proofs/security_efficiency/decode_bomb.py`: 20-minute 48 kHz stereo
FLAC (0.21 MB) +1759 MiB peak RSS; 20-minute AAC `.m4a` +1932 MiB. Also reached from `GET
/api/voices` and `check_fit` (refute).

**Root cause.** Bytes are bounded, samples are not.

**Fix.** Refute RIGHT-SIZE to step 2 only: `_decode` reads at most `_MAX_DECODE_SECONDS` frames as
`float32` (`sf.SoundFile(...).read(int(cap*sr), dtype="float32")`), and passes `duration=cap` to the
`librosa.load` fallback. Cap = 120 s (twice the largest `reference_max_seconds`, 60). No 400 for long
clips (they are accepted by design: `CloneDialog.svelte:58`).

**Traps.** ⚠️ Measured at cap 600 s: +661 MiB (FLAC), +848 MiB (m4a); 120 s is extrapolated to
about 5x less — measure it. ⚠️ `add_clip` already reads duration first (refute: step 3 done).

**Tests.** Red: `decode_bomb.py` as a unit test (`resource.getrusage` peak, 20-minute FLAC
generated in `tmp_path`) → growth under 300 MiB, verdict still "silent or too short". Control: a
4 s 440 Hz WAV still yields 4 s; `test_ref_audio.py` green.

**Done when.** The proof's 20-minute files stay under the measured bound.

### BE2 — One upload limit (SE-02, B3, E3, W5 reconciled)

**Class:** LIVE · **Severity:** Medium · **Size:** M · **Reachable by:** `POST /api/voices`,
`/api/voices/{id}/test` (no bound at all), the published port 8080.

**Bug.** Four implementations of the ceiling: `save_upload` (streaming, `MAX_UPLOAD_MB`),
`create_voice_profile` (own 50 MB after writing the whole file, own suffix and content-type lists),
`/test` (none; client suffix kept, `.pt` stored), `AudioInput.svelte` (hard-coded 50 MB, lines 11,
43, 96); nginx caps 100 MB; nothing bounds a body on 8080.

**Evidence.** Proofs: `/test` with 60 MB `.pt` → 200, stored; `POST /api/voices` 60 MB → 413 after
writing 62,914,560 bytes; `MAX_UPLOAD_MB=0` → `/api/voices` 201, `/api/transcriptions` 413. M13
survives. `frontend/nginx.conf:7 client_max_body_size 100m`.

**Root cause.** Voice creation and `/test` predate `save_upload`; the UI copies the number.

**Reconciled design** (the refute said "drop serving the limit", E3's refute said "do not advertise
`MAX_UPLOAD_MB` until the UI reads it from the backend", W5 asks for OpenAudio's pattern; these
resolve to one design: serve it, then advertise it):

1. **One setting**, `MAX_UPLOAD_MB` (`core/config.py:112`, default 50), meaning the largest file.
2. **Before the body is written**: an ASGI middleware as OpenAudio's `UploadLimit`
   (`OpenAudio/backend/app/api/app.py:81-100`): a declared `Content-Length` over `MAX_UPLOAD_MB` + 1
   MB envelope is answered 413 in the API's error shape before anything is read; bodies without a
   length go through Starlette's own `RequestBodyLimitMiddleware(max_body_size=...)` (present in the
   pinned Starlette, `starlette/middleware/body_limit.py`) — no hand-written byte counter. Added
   before CORS so CORS wraps the 413.
3. **Every upload route** stores through `save_upload(upload, stem, settings.MAX_UPLOAD_MB)`:
   `create_voice_profile` and `test_voice_similarity` join transcription, clips, convert and edit.
   Delete `MAX_REFERENCE_AUDIO_MB`, `ALLOWED_EXTS`, both `copyfileobj` paths. Delete the content-type
   allowlist (refute BREAKS: spreading it would 422 OpenAI clients' `video/mpeg`; it gates nothing).
4. **Served**: `GET /api/limits` → `{"max_upload_mb": N}` (thin handler in `system.py`, schema).
   Frontend: `lib/api/limits.ts`, `lib/stores/limits.svelte.ts` loaded once in `+layout.svelte`
   (OpenAudio's `limits.svelte.ts` shape); `AudioInput.svelte` reads it for the check and the hint
   text. No hard-coded 50 remains in `frontend/src`.
5. **nginx** follows the same variable: render `client_max_body_size` at container start from
   `MAX_UPLOAD_MB` (+1 MB) with the nginx image's documented mechanism (templates with `envsubst`, or
   a `/docker-entrypoint.d` script for the arithmetic — read "Using environment variables in nginx
   configuration" on the image's Docker Hub page and pick one). Compose passes `MAX_UPLOAD_MB` to
   `frontend`.
6. Document `MAX_UPLOAD_MB` in `.env.example` ADVANCED (after S) and
   `docs-site/docs/configuration/advanced.md`.

**Traps.** ⚠️ `/test` relies on `NamedTemporaryFile` for a unique name: pass `folder /
f"test_{uuid4().hex}"` as the stem. ⚠️ The 413 text changes; refute checked `rg "too large|413"
frontend/src` → nothing matches. ⚠️ `test_clone_accepts_recordings_and_untyped_uploads` sends
`ref.webm` and `audio/webm`: still passes (suffix in `AUDIO_SUFFIXES`, type list gone). ⚠️ The
middleware reads settings at startup; tests that monkeypatch `MAX_UPLOAD_MB` need the app built after
the patch (check `SqliteApp`).

**Tests.** Red: `MAX_UPLOAD_MB=0` → `POST /api/voices` 413 and `api.sent == []`; `/test` with a 60 MB
`.pt` → 413, nothing left in `voices/`; a request with `Content-Length` over the limit → 413 before
the handler (handler spy not called); `GET /api/limits` returns the setting; vitest: `AudioInput`
refuses a file over the served limit. Control: a 1 s WAV under the default → 201; transcription
413 unchanged (`test_transcription_api.py:90`). Re-run M13: killed.

**Done when.** `rg -n "copyfileobj|MAX_REFERENCE_AUDIO_MB|50 \* 1024" backend/app frontend/src` is
empty and the wave's upload of a file over `MAX_UPLOAD_MB` through nginx and through 8080 both get
the API's 413.

### BE3 — Any web page can drive the API (SE-03, right-sized by the refute)

**Class:** LIVE · **Severity:** Medium · **Size:** M · **Reachable by:** any page open in the
user's browser, also with `API_BIND_ADDRESS=127.0.0.1`.

**Bug.** Cross-site multipart POST runs; foreign `Host` accepted (DNS rebinding); WebSockets accept
any `Origin`.

**Evidence.** Proofs re-run: cross-site multipart POST → 201, 1 row; `/ws/gpu` from
`http://evil.example` → `gpu_stats`; live `Host: rebind.evil.example` → 200 on 8080 and 5200.

**Root cause.** CORS only (`main.py:93-100`).

**Fix.** Not the report's `TrustedHostMiddleware` list (refute measured: it 400s Open WebUI via
`host.docker.internal`, LAN IP, and the UI via LAN IP or host name). Instead, per
`proofs/security_efficiency/refute/test_se03_alt.py`:

1. CSRF: refuse unsafe methods when `Sec-Fetch-Site` is `cross-site` or `same-site` and `Origin` is
   not in `cors_origin_list` (403). Read and cite the OWASP CSRF cheat sheet's Fetch Metadata
   section and Go's `net/http.CrossOriginProtection` doc before writing it (the refute did not).
2. Rebinding: check `Host` only on browser requests (`Sec-Fetch-Site` or `Origin` present); allow
   `localhost`, `*.localhost`, any IP literal, the service names, and a new `ALLOWED_HOSTS` list.
3. WebSocket: accept a handshake whose `Origin` is in the CORS list or whose host equals the `Host`
   host (port ignored: nginx `$host` drops it); else close 1008.
4. One small middleware module with the reason it is custom (Starlette's `TrustedHostMiddleware`
   cannot say "any IP literal"). `ALLOWED_HOSTS` in `.env.example` beside `API_BIND_ADDRESS` (after
   S) and in `docs-site/docs/guides/open-webui.md` / `configuration/advanced.md`.

**Traps.** ⚠️ Through the Vite dev server the backend sees `Host: backend`; dev relies on Vite's
`server.allowedHosts` (not verified live; check in the wave with the dev overlay). ⚠️ Browsers'
`Sec-Fetch-Site` on WebSocket handshakes is unverified: the rule in step 3 does not depend on it.

**Tests.** Red: the three proofs become 403 / 400 / close 1008. Controls: the refute's table of
legitimate callers (Open WebUI by service name, `host.docker.internal`, LAN IP; UI through nginx by
LAN IP and host name; curl with no `Origin`) all 200.

**Done when.** The wave's headless browser on the UI works by LAN IP and by host name, and the
proofs fail as intended.

### BE4 — Waits without holding request threads (SE-04, EF-01, W5)

**Class:** LIVE · **Severity:** Medium · **Size:** S · **Reachable by:** 40 or more concurrent
transcriptions or voice tests.

**Bug.** `transcribe_file` blocks in `AsyncResult.get(timeout=300)` in sync handlers; `/test`
blocks 60 s and holds a pooled connection.

**Evidence.** Refute `starve.py`: 39 waits → `/health` 0.085 s, 40 → 0.410 s, 60 → 6.25 s; EF-01
proof `checked_out_during_wait: 1`.

**Root cause.** A blocking wait inside AnyIO's shared 40-token thread pool.

**Fix.** Refute RIGHT-SIZE (no 202, no polling rewrite): new `core/waits.py` with one
`anyio.CapacityLimiter(8)`; `/api/transcriptions`, `/v1/audio/transcriptions` and
`/api/voices/{id}/test` become `async def` and run the existing blocking call through
`anyio.to_thread.run_sync(fn, ..., limiter=WAITS)`; when `borrowed_tokens >= total_tokens` answer
503 with `Retry-After`. `/test` reads the path, then `db.rollback()` before dispatching (EF-01). Read
and cite anyio's "Working with threads" page for `CapacityLimiter`.

**Traps.** ⚠️ Keep `transcribe_file`'s `TemporaryDirectory` around the whole wait (it is, inside the
same call). ⚠️ The limit (8) and DB8's pool numbers are measured together in the wave.

**Tests.** Red: `starve.py` as a test with 60 waiters → `/health` under 0.5 s and the excess get 503;
EF-01 proof → `checked_out_during_wait == 0`. Control: one transcription returns its text; a timeout
still 503; `test_transcription_api.py` green.

**Done when.** `rg -n "\.get\(timeout" backend/app/api` is empty and the starvation test passes.

### BE5 — Voice audio media types (SE-05)

**Class:** LIVE · **Severity:** Low · **Size:** S.

**Bug.** `get_voice_audio` (`voices.py:446-454`) maps five suffixes; `.webm/.opus/.aac/.mp4` are
served as `audio/wav`.

**Fix.** One `suffix → media type` table beside `AUDIO_SUFFIXES` in `_ref_audio.py`, used by
download (and by `save_upload` for the suffix set).

**Tests.** Red: voice from `rec.webm`, `GET …/audio` → `audio/webm`. Control: `.wav` → `audio/wav`.

## 5. Area: backend, speech path and workers (lane R)

### BE6 — Built-in voice in the wrong case (B1)

**Class:** LIVE · **Severity:** Medium · **Size:** S · **Reachable by:** `/api/tts/generate`,
`/batch`, `/script` with `TARA`, `EN-CARTER`, `AF_HEART`, `EN-FEMALE-1`.

**Bug.** `services/speech.py:82` accepts a case-insensitive match and returns the input as typed;
models compare exactly.

**Evidence.** Refute: probes 202 with the raw case; in the Kokoro worker `AF_HEART` raises
`LocalEntryNotFoundError` (voice files are lower case). M01 survives.

**Fix.** Canonicalise to the `spec.voices` entry (`next(k for k in spec.voices if k.lower() ==
voice.lower())`) before the `free_voice` check. Measured by the refute: 418 passed.

**Traps.** ⚠️ Parler free text passes unchanged.

**Tests.** Red: `TARA` on `orpheus-3b` → job `voice_id == "tara"`. Control: `tara` stays; unknown →
400; Parler free text unchanged. M01 killed.

### BE7 — `/v1` takes a deleted voice's UUID (B2, right-sized)

**Class:** LIVE · **Severity:** Low · **Size:** S.

**Bug.** `_voice_for` lacks the UUID → 404 step; on Parler a UUID becomes free text and the job
fails later with 500.

**Fix.** Refute RIGHT-SIZE (the report's delegation BREAKS 3 tests, measured): one guard in
`_voice_for`, `if as_uuid(voice): raise HTTPException(404, ...)` after the profile lookup, before
the OpenAI-name and `free_voice` branches. Measured: 418 passed, `/v1 → 404 jobs=[]`.

**Tests.** Red: `/v1/audio/speech` Parler + `uuid4()` → 404, nothing queued. Control: `alloy` on
Parler maps to `default-female`; `test_openai_api.py` green.

### BE8 — PCM16 without clipping in Dia and F5 (B4)

**Class:** LATENT · **Severity:** Medium · **Size:** S.

**Bug.** `dia_tts.py:217-218`, `f5_tts.py:153-154` cast `x*32767` to int16; over-range samples
wrap sign. Upstream Dia and F5 do not clip (refute read both).

**Fix.** Use `app.models._pcm.pcm16` in both; in `vibevoice.py` replace only line 313 and keep the
peak normalisation at 310-312 (refute trap).

**Tests.** Red: `pcm16([1.3, -1.2]) == [32767, -32767]` (M05 killed); a Dia or F5 unit test with a
stub returning an over-range array → no sign flip. Control: in-range unchanged.

### BE9 — Two MP3 encoders (B5, refute correction)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Bug.** `_save_audio` (`tts_tasks.py:186-201`) uses libmp3lame defaults; `services/audio.FORMATS`
uses `-q:a 2`. A timeout fails the job (caught by the outer `except`), a non-zero exit keeps the WAV.

**Fix.** RIGHT-SIZE: `_save_audio` takes `FORMATS["mp3"][1]` arguments and adds `ogg` (`libvorbis`)
to `FORMATS`; catch `TimeoutExpired` → keep the WAV and warn, as for a bad exit.

**Tests.** Red: stubbed `subprocess.run` sees the shared arguments; a stub raising `TimeoutExpired`
returns the WAV path (M12 killed). Control: `output_format == audio_format` returns the WAV.

### BE10 — Revoke on cancel does nothing (B6)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Fix.** Option (a), measured 407 passed: delete the revoke call and comment in `tts.py:204-206`.
The CLAUDE.md line is already correct on main (`cc49608`); check it says "a worker skips a cancelled
job" and leave it to DOC3 if not.

**Tests.** A queued job cancelled then run by `generate_tts` → `skipped` (check `test_job_lifecycle`
first; if covered, the deletion is the whole task).

### BE11 — Scoring queue via Kokoro's registry entry (B7)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Fix.** `SCORING_QUEUE = "tts.kokoro"` beside `ASR_QUEUE` in `core/registry.py`; used in
`core/celery.py:51-52` task routes and `tts_tasks.py:211`. U switches `voices.py:423` to it after
rebasing on R. Measured: 418 passed.

**Tests.** Red: `ENABLED_MODELS=f5-tts` → `_score_similarity(job)` dispatches to `tts.kokoro`.
Control: default config, same queue.

### BE12 — Remote ASR language names (B8, right-sized)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Fix.** Refute RIGHT-SIZE: names outside the table become `None`; 2 or 3 letter codes pass through.
No new dependency.

**Tests.** Red: `"Swedish"` → `None` (today `swedish`). Control: `"sv"` → `sv`, `"English"` → `en`.

### BE13 — Batch ZIP (EF-07)

**Class:** LIVE (bounded) · **Severity:** Low · **Size:** S.

**Fix.** RIGHT-SIZE: `ZIP_STORED` for audio in `get_batch_zip` (`tts.py:301-302`); keep the
containment check.

**Tests.** Archive names and contents unchanged; entries have `compress_type == ZIP_STORED`.

### BE14 — VibeVoice pickle branch (SE-06)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Fix.** Delete both path branches in `vibevoice.py:344-353` (the built-in branch covers every
admitted id). Whether presets load with `weights_only=True` is unverified; the wave's VibeVoice
smoke tests it, and `False` stays only for the fixed preset folder if they do not.

**Tests.** Red: `_resolve_voice("/tmp/x.pt")` with a marker-writing pickle → no marker. Control: every
built-in id resolves.

### BE15 — Preload kept-loaded standby models at worker start (W1)

**Class:** LIVE · **Severity:** Medium · **Size:** S · **Reachable by:** the first Kokoro request
after any `worker-kokoro` restart; failed `tests/test_generation.py::TestKokoroGeneration` (60 s).

**Bug.** Kokoro is `standby` and kept loaded (`configs/models.yaml:53`; `resolve()` defaults
`keep_loaded` to `spec.standby`, `model_settings.py:50`), but `ModelManager` is created on the first
task and loads on demand.

**Evidence.** `docker logs open_speakers-worker-kokoro`: ready `01:40:35`; `Loading Kokoro on cuda`
`01:44:12.732`; `Kokoro loaded on cuda` `01:45:26.296` (74 s, of which 44 s before the
`hexgrad/Kokoro-82M` repo warning: imports); job "2.0s audio in 86083ms"; the next job 198 ms.

**Root cause.** Nothing loads a kept model before it is asked for.

**Fix.**

1. `app/gpu/preload.py`: `preload_kept(app, queues)`: for each model in `get_registry()` whose
   `queue` is in `queues`, `spec.standby`, and `resolve(spec, read_overrides())` is enabled and
   `keep_loaded`, send `residency_tasks.load_model` with `keep_alive=-1` to that queue. This reuses
   the task path: the manager, stored settings, and the lease rule (`pinned` skips the lease,
   `manager.py:174-176`) are applied as for any load. A database error logs and skips.
2. Call it from `announce_queues` in `core/celery.py:79-84` (the `worker_ready` hook that starts the
   presence thread), after the heartbeat starts.
3. `docs-site/docs/architecture/model-manager.md`: kept models load at worker start.

**Traps.** ⚠️ Only standby models: a non-standby model with `keep_loaded` set by the user would take
the GPU lease at boot and evict others; it keeps loading on demand. ⚠️ The 74 s still happens, now
before the first request; `test_generation.py`'s 60 s still fails if it runs within 74 s of a
restart, so the wave waits for `/api/models/status` to show Kokoro `loaded` (bounded 180 s) before
the integration tier. ⚠️ `worker-kokoro` also consumes the scoring queue; DB3 adds its backfill call
in the same hook.

**Tests.** Red (unit, fake app capturing `send_task`, overrides faked): Kokoro on `tts.kokoro` → one
`load_model` with `keep_alive=-1`. Controls: override `keep_loaded=False` → none; disabled → none;
queue `tts` (VibeVoice, not standby) → none; DB error → none and a warning.

**Done when.** In the wave a restarted `worker-kokoro` logs "Kokoro loaded" with no request sent,
and `test_generation.py::TestKokoroGeneration` passes after the readiness wait.

### BE16 — Job search wildcards (EF-03 part)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Fix.** `list_jobs` search: escape `%`, `_` and `\`, `.ilike(pattern, escape="\\")`, bound
`search` to 200 characters (422 above).

**Tests.** Red: searching `50%` matches only texts containing `50%`. Control: plain words unchanged.

## 6. Area: images, CI and supply chain (lane P, plus wave)

### IM1 — Runtime images hold only what runs (W2, SE-08)

**Class:** LIVE (standard) · **Severity:** Medium · **Size:** M · **Reachable by:** every built
image.

**Bug.** Backend and worker images copy the whole `backend/` context.

**Evidence.** Built image (2026-12-22): `docker run --rm --entrypoint sh open_speakers-backend:latest
-c 'ls -A /app; pip list'` → `.dockerignore alembic alembic.ini app audio_output configs
requirements-worker-{asr,dia,f5,fish,main,orpheus,qwen3}.{lock,txt} requirements-worker.txt
requirements.txt tests`, `/VERSION` and `/pyproject.toml` at the root, and `mypy==2.5.0
pytest==9.2.0 pytest-asyncio==1.5.0 ruff==0.17.8`. `open_speakers-worker-asr:latest` `/app`: the
same lock files and `tests`. `backend/requirements.txt` mixes ranges (`python-multipart>=0.0.9`,
`websockets>=12.0`, …) with dev tools (lines 39-43). `rg -n mypy backend/requirements*.txt` →
`backend/requirements.txt:43:mypy==2.5.0` (already pinned; see appendix C).

**Root cause.** `COPY . .` from a context shared by nine images; dev and runtime dependencies in one
file.

**Fix.**

1. `backend/requirements-dev.txt`: `-r requirements.txt` plus `pytest`, `pytest-asyncio`, `ruff`,
   `mypy` (moved, exact pins). `requirements.txt` keeps runtime only; add `pgvector==0.5.1`.
2. Lock the API layer like the workers: `backend/requirements.lock` from
   `scripts/lock-worker-requirements.sh` (extend it; one script, not a second), installed with
   `--no-deps`. Also add `pgvector==0.5.1` to `requirements-worker.txt` and `pgvector` to
   `APP_PACKAGES`; re-lock all seven worker locks once (with IM5's changes).
3. `backend/Dockerfile`: stages `base` (OS packages, user, lock install), `dev` (FROM base, installs
   `requirements-dev.txt`), `runtime` (FROM base, last, the default target). Runtime copies only
   `app/`, `alembic/`, `alembic.ini`, and configs. Remove the `pyproject.toml`/`VERSION` copy and the
   `project:` additional context (only `test_version.py` used them; tests now run from a checkout
   or the dev overlay, which mounts both).
4. Worker Dockerfiles: replace `COPY --chown=appuser:appuser . .` with `COPY ... app ./app`; each
   copies only its own lock (already the case for the lock line).
5. `backend/.dockerignore`: add `tests/`, `docs/`, `*.md`, `requirements-dev.txt`.
6. `docker-compose.override.yml` backend: `build: {target: dev}` (and keep the test mounts).
7. CI (both jobs) and the pre-push mypy hook comment install `backend/requirements-dev.txt`;
   `cache-dependency-path` lists both files.

**Traps.** ⚠️ Excluding `requirements-worker-*` in `.dockerignore` breaks the worker builds (they
`COPY` their lock from the same context): use narrow `COPY` lines, not ignores, for locks
(standard 08 allows either). ⚠️ `docker compose exec backend pytest` only works with the dev
overlay after this (documented in IM11 and DOC3). ⚠️ The previous plan's rule "test_version.py must
pass in the built image" is superseded by standard 08; say so in the commit.

**Tests.** IM2 is the test (built image). Unit: `test_version.py` passes from the checkout. Control:
`docker compose config` resolves for base+gpu and base+override+gpu.

**Done when.** IM2 passes on all nine images in the wave.

### IM2 — Release check of the BUILT image (W2 enforce)

**Class:** gap · **Severity:** Medium · **Size:** S.

**Fix.** `scripts/release/check_image_contents.sh <image>`: `docker run --rm --entrypoint sh <image>
-c 'ls -A /app; pip list --format=freeze'`; fail on any of `tests`, `requirements*`, `Dockerfile*`,
`.dockerignore` under `/app`, `/pyproject.toml`, `/VERSION`, or the packages `pytest`,
`pytest-asyncio`, `ruff`, `mypy`. Exit 2 when docker cannot run the image. Called by
`scripts/docker_push.sh` before any push (D owns that file: P adds the call in the same lane commit
order, or D adds it while adding the postgres image; coordinator checks both landed).

**Tests.** Red: run it on today's `open_speakers-backend:latest` → exit 1 listing `tests` and
`pytest`. Control: after IM1's rebuild in the wave → exit 0; the `dev` target → exit 1 (proves it
sees dev tools).

### IM3 — The Trivy gate cannot assess (SC)

**Class:** LIVE · **Severity:** High (a release gate that cannot run looks green or red for the
wrong reason) · **Size:** S.

**Bug and evidence** (`.claude/tmp/trivy.log`, re-measured with JSON into `.claude/tmp/plan/`):

- `config .` → `FATAL unknown flag: --no-progress` (trivy 0.76.2; `trivy config` has no such flag).
  `scripts/release/trivy_gate.sh` adds `--no-progress` in every mode; the file is byte-identical to
  the standards kit's `templates/trivy_gate.sh`. Correct run: `trivy config --severity HIGH,CRITICAL
  --skip-dirs .claude --skip-dirs frontend/node_modules .` → 11 targets, 0 HIGH/CRITICAL
  misconfigurations.
- `fs .` scanned `.claude/worktrees/audit-1/**` and `.claude/worktrees/ci/**` (each finding three
  times) and only `requirements.txt` and `package-lock.json`: the seven `requirements-worker-*.lock`
  files are not recognised. With `--skip-dirs .claude --file-patterns
  'pip:requirements-worker-[a-z0-9]+\.lock'` all seven are scanned (HIGH+CRITICAL rows: asr 0, dia 0,
  f5 11, fish 5, main 5, orpheus 89, qwen3 5; `requirements.txt` 0, `package-lock.json` 0,
  `scripts/cloning_eval/requirements.txt` 1).
- Every GPU worker image scan ended `context deadline exceeded` at the 5-minute default.
- Backend and `worker-asr`: 92 and 88 rows, all Debian OS packages, **0 with a fixed version**
  (`affected` 91 / 87, `fix_deferred` 1 / 1; 45 and 43 distinct ids). Frontend: 39 rows, all
  `fixed` (IM4). Python packages in the images: 0.

**Fix.**

1. `trivy_gate.sh`: pass `--no-progress` only for `image` and `fs`; for `fs` and `config` add
   `--skip-dirs .claude --skip-dirs frontend/node_modules`; for `fs` add the `--file-patterns` above;
   `--timeout ${TRIVY_TIMEOUT:-30m}` for `image`; keep exit 2 for scanner errors, and map trivy's
   own non-finding failures to 2 (OpenProcessor `build_and_publish.sh` reserves `--exit-code 10` for
   findings for this reason; copy that).
2. Unfixed findings: run the release scan with the gate's existing `--ignore-unfixed` (the sibling
   pattern: OpenProcessor's release and CI scans block what a rebuild or pin can fix) and write the
   full JSON report, unfixed included, to the release record so nothing is hidden. The allowlist
   then holds only fixable findings accepted with a reason (IM5). **Coordinator decision:** the brief
   asked to allowlist unfixed ids; with 45 and 43 distinct `affected` Debian ids that is about 50
   lines all saying "no fixed version", re-checked by hand each release. If the owner prefers explicit
   lines, the lane generates them from the JSON (`VulnerabilityID # <pkg> (Debian trixie): status
   affected, no fixed version; re-check each release`).
3. Send the template fix upstream (the standards kit's `templates/trivy_gate.sh`), coordinator task.

**Tests.** Red: `trivy_gate.sh config .` today → exit 1 with the usage text; after → exit 0. `fs .`
after the fix lists the seven locks in its report. Control: a planted fixable pin in a scratch dir
(`fs`) → exit 1; adding its id with a reason → exit 0; a line without reason → exit 2.

### IM4 — Frontend image: 39 fixable HIGH/CRITICAL (SC)

**Class:** LIVE · **Severity:** High (5 CRITICAL in a published image) · **Size:** S.

**Evidence.** `trivy-frontend.json`: 39 rows, 29 ids, all `fixed`; packages libxml2 7, nginx 6,
libexpat 4, busybox 3, busybox-binsh 3, libxslt 3, ssl_client 3, libcrypto3 2, libssl3 2, and
brotli-libs, curl, libcurl, musl, musl-utils, zlib 1 each. The pinned base digest
`nginxinc/nginx-unprivileged:1.30-alpine@sha256:f5116ed4…` **is** the current tag digest
(`docker buildx imagetools inspect`, 2026-12-22): a digest bump fixes nothing.

**Fix.** In the final stage of `frontend/Dockerfile.prod`: `USER root`, `RUN apk upgrade
--no-cache`, `USER 101`, with an `OS_PACKAGES_REFRESH` build arg as OpenProcessor's postgres image
does (so a warm cache re-runs it per release). If `nginx` rows remain (nginx comes from nginx.org's
repo), check whether `nginx-unprivileged` has a newer minor tag that carries the fix and pin that
digest instead.

**Tests.** Wave: rebuild, `trivy_gate.sh --ignore-unfixed image open_speakers-frontend:latest` → 0;
headless UI check passes.

### IM5 — Worker lock CVEs (SE-07, NEEDS SCOPING, right-sized)

**Class:** LATENT · **Severity:** Medium · **Size:** L (scoped) · **Reachable by:** workers take
text and audio from the API's queue; no published ports; vLLM's listeners unverified.

**Evidence.** IM3's fs scan (HIGH+CRITICAL): f5 11 (transformers 7, diffusers 2, filelock 1,
protobuf 1), fish 5 / main 5 / qwen3 5 (transformers), orpheus 89 (pillow 39, aiohttp 12, vllm 10,
pyjwt 5, mcp 4, urllib3 4, …). pip-audit (all severities, refute): orpheus 302 in 20 packages;
widening the lock script's exemptions resolved with vllm 0.19.1 kept and cut it to 109 in 8 packages
(vllm 59).

**Fix.** Enumerate, then act, per lock:

1. Orpheus: add the refute's package list (pillow, filelock, aiohttp, pyjwt, mcp, urllib3, starlette,
   fastapi, cryptography, python-multipart, transformers, opentelemetry-api, dnspython, anyio,
   multidict, idna, fsspec, certifi) to the lock script's `--exclude-newer-package` exemptions;
   re-lock. vllm stays 0.19.1 (0.20 needs torch 2.11 and CUDA 13; a separate base is out of scope).
2. f5, fish, main, qwen3: try `--upgrade-package transformers` (and diffusers, filelock, protobuf for
   f5) within each lock's constraints; record which resolve and which are pinned by a model package
   (f5: transformers pinned by parler and chatterbox, refute).
3. Every remaining fixable id: allowlist with its own reason (package, why it cannot move, why it is
   not reachable: offline, in-process, no port), as `supply-chain-gate` requires.
4. Every changed lock: the worker is rebuilt and its models smoke-tested in the wave (GPU).

**Traps.** ⚠️ One re-lock for IM1 (`pgvector`) and IM5 together: a second re-lock in another lane
would conflict. ⚠️ Orpheus on the new lock is unverified until the GPU smoke.

**Tests.** `trivy_gate.sh fs .` exits 0 with the allowlist; wave: `scripts/test_all_models.py` for
each rebuilt worker.

### IM6 — GPU worker images never scanned (SC)

**Class:** gap · **Severity:** Medium · **Size:** S · **Wave step**, not a lane (scans of 9 to 12 GB
images).

**Fix.** After the wave rebuild: `TRIVY_TIMEOUT=30m scripts/release/trivy_gate.sh --ignore-unfixed
image open_speakers-worker-<name>:latest` for all six GPU images, sequentially, JSON saved under
`.claude/work/release/`. Fixable findings go back to lane P (one re-lock) or the allowlist with a
reason. Base image `open_speakers-gpu-base` (python:3.12-slim + torch 2.10 cu128): OS findings are the
same Debian set as the backend.

**Done when.** Every image has a completed scan (exit 0 or 1, never 2) and fixable findings are fixed
or allowlisted.

### IM7 — CI has no hadolint

**Class:** LIVE on push · **Severity:** Medium · **Size:** S.

**Bug.** `.pre-commit-config.yaml:215-223` runs `hadolint` as `language: system` ("uses the binary on
PATH. Pin the same version in CI"); `ci.yml` installs none. The hooks job runs `--all-files`, which
includes nine Dockerfiles, so it fails with "Executable `hadolint` not found" (by reading; CI has
never run: `ci.yml` is not on `origin/main`).

**Fix.** Copy OpenAudio's step (`OpenAudio/.github/workflows/ci.yml:48-56`): download hadolint
v2.17.0 (the local version, `hadolint --version`) and check SHA-256
`f6b18723466c74b16396a3d9a7018a7822592978a7246ddb6f4e2de1357706b3` before `chmod +x`, onto `PATH`.

**Tests.** The coordinator runs the hooks job's commands in a clean `python:3.12-slim` container
with and without the step (red: hadolint missing; green with it).

### IM8 — `.gitignore` secret patterns (SE-09)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Fix.** Add `.env.*` with `!.env.example`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, `id_ecdsa*`,
`.pypirc`, `.netrc`, `.npmrc`, `credentials.json`, `service-account*.json`, and `/backups/` (P2).

**Tests.** `git check-ignore .env.production id_rsa x.p12 backups/x.dump` lists all four;
`git check-ignore .env.example` lists nothing.

### IM9 — Cloning-eval venv pins torch 2.8.0 (SC)

**Class:** LATENT · **Severity:** Low · **Size:** S.

**Evidence.** fs scan: `scripts/cloning_eval/requirements.txt` torch `2.8.0+cpu`, CVE-2026-24747
(HIGH, fixed 2.10.0).

**Fix.** torch and torchaudio `2.10.0+cpu`, torchcodec `0.10.0` (the pairing the lock script uses).
**Trap:** pyannote.audio 4.0.4 and speechbrain 1.1.2 against torch 2.10: measure by building the venv
with `scripts/cloning_eval/run.sh`'s setup (CPU) in the wave; if it does not resolve, allowlist with
that reason (local evaluation tool, not shipped).

**Tests.** `trivy_gate.sh fs scripts/cloning_eval` exits 0; `pytest scripts/cloning_eval` green.

### IM10 — `test_downloaded_models.py` fails bare without `scripts/` (W3)

**Class:** LIVE · **Severity:** Low · **Size:** S.

**Evidence.** `docker exec open_speakers-backend sh -c 'cd /app && python -m pytest
tests/test_downloaded_models.py -q -x -k kokoro'` → `FAILED … [kokoro]` from `subprocess.run(...,
check=True)` (bash exit 127, coordinator's log); `ls /scripts` → no such file. `tiers.toml` puts the
file in the unit tier, run as `cd backend && pytest` from a checkout.

**Fix.** Before the parametrised test: if `SCRIPT` is not a file, `pytest.fail(f"{SCRIPT} is
missing: this test runs from a repository checkout or the development overlay (tier unit,
scripts/guards/tiers.toml)")`. Fail, not skip: the tier says the script is there.

**Tests.** Red: monkeypatch `SCRIPT` to a missing path → the failure message names the tier (today:
`CalledProcessError`). Control: from the checkout, the 28 cases pass.

### IM11 — Contributor commands on the documented setup (S10, plus the refute's gap)

**Class:** LIVE · **Severity:** Medium · **Size:** S.

**Fix.** `CONTRIBUTING.md` and `docs-site/docs/developer-guide/{setup,testing}.md`: the development
`COMPOSE_FILE` line before the test commands; `.venv/bin/pip install -r backend/requirements-dev.txt`
(mypy is there after IM1); hadolint 2.17.0 on `PATH`. CLAUDE.md changes go to DOC3.

**Tests.** The wave's fresh-clone test follows CONTRIBUTING to `pytest` and `npm run check`.

## 7. Area: install and configuration (lane S)

Each task keeps the report's evidence; refute verdicts applied.

### IN1 — README build command never builds the Kokoro image (S2)

**Class:** LIVE · **Severity:** High · **Size:** S. Evidence: `build --print … worker-kokoro
worker-asr` → `['backend','frontend','worker-asr']`; `worker-kokoro` has `pull_policy: never` and no
`build:`. Fix: README `docker compose build worker backend frontend worker-asr` then `up -d postgres
redis backend frontend worker-kokoro worker-asr`; `openspeakers.sh` maps a build or rebuild of
`worker-kokoro` to `worker`; Development table says so. Trap: no second `build:` on `worker-kokoro`
(tag race). Tests: a unit test parses README `up`/`build` commands and checks each `pull_policy:
never` service has its builder named; control: the full list passes. Done when the README list's
`build --print` includes `worker` and `gpu-base`. Docs-site: `getting-started/build-from-source.md`.

### IN2 — New weights not listed; restart step missing (S3, right-sized)

**Class:** LIVE · **Severity:** High · **Size:** S. Refute RIGHT-SIZE: not the positive-only cache
(workers snapshot the registry in `ModelManager.__init__`, a newly listed model would be rejected by
a running worker; 4.6 ms per call forever). Fix: `docker compose restart` in README quick start, the
"add a model" flows (README:58, :66), the setup summary, and printed at the end of
`download-models.sh`; same in `docs-site/docs/getting-started/download-models.md` and the
`site.config.ts` quick start. Tests: `download-models.sh --dry-run` output ends with the restart
line; control: `--help` unchanged. Done when a model appears after download by following only the
README (wave fresh-install step).

### IN3 — No-GPU path (S4)

**Class:** LIVE · **Severity:** High · **Size:** M. Fix: document `COMPOSE_FILE=docker-compose.yml`
for machines without a GPU (README, `.env.example`, `docs-site/docs/getting-started/requirements.md`,
CLAUDE.md via DOC3); setup script detects the NVIDIA runtime with `docker info` (not only
`nvidia-smi`) and leaves `docker-compose.gpu.yml` out and starts core services when absent;
`openspeakers.sh` removes the gpu files from the configured `COMPOSE_FILE` rather than switching to
the override, and passes `--build` in `start build`. Refute: the override path itself works; the fix
is about intent, not breakage. Trap: `ALLOWED_GPUS` with a comma must not re-add `multigpu.yml`.
Tests: `config` of each documented no-GPU command has no `runtime:` key; control: default has it.

### IN4 — Updating a 0.2.0 install (S6, plus the database)

**Class:** LIVE on release · **Severity:** Medium (High for existing users) · **Size:** M. Fix: setup
script detects the old `COMPOSE_FILE` value or `MODEL_CACHE_DIR` and rewrites `COMPOSE_FILE` with
confirmation (prints the line when unattended); **detects the old `postgres_data` volume and runs
`scripts/db/upgrade-postgres-18.sh` (DB5) before `up -d`** (this step after rebasing on D, or a
coordinator follow-up commit if S merges first, see merge order); "Upgrading from 0.2.0" in
CHANGELOG (DOC3) and `docs-site/docs/getting-started/install.md`: move `model_cache/huggingface`,
changed keys, `--remove-orphans`, the Postgres step. Traps: never overwrite `.env` without
confirmation; keep `POSTGRES_PASSWORD`; a leftover override file would be applied silently. Tests:
old `.env` plus the script → valid config; new `.env` left as is; fake docker: upgrade script called
when the old volume exists. Depends on RL1 for real users.

### IN5 — `vibevoice-repo` root-owned (S7)

**Class:** LIVE · **Severity:** Medium · **Size:** S. Fix: `mkdir -p audio_output model_store
vibevoice-repo` (setup line 270) and in `openspeakers.sh` `create_required_dirs`. Tests: after the
directory step every bind source in `docker compose config` exists; control includes `./configs`.

### IN6 — `clean` prunes the host (S8)

**Class:** LIVE · **Severity:** Medium · **Size:** S. Fix: `docker compose rm -f` and `docker image
prune -f --filter label=com.docker.compose.project=<name>`. Test: fake-docker trace has no
unfiltered prune.

### IN7 — `HF_TOKEN` in `.env` ignored (S9)

**Class:** LIVE · **Severity:** Medium · **Size:** S. Fix: correct `setup-openspeakers.sh:253` to
`HF_TOKEN=... ./scripts/download-models.sh --models orpheus-3b`; remove `HF_TOKEN=` from
`.env.example` (keep the comment) so the secret stops flowing into every container. Test: every
`.env.example` key has a reader (compose, app or script); control `POSTGRES_PASSWORD` passes.

### IN8 — Offline package drops optional models (S11, Low per refute)

Fix: derive the copied folders from the `requires` globs of `configs/models.yaml` (first two path
parts), print store folders left out; copy only registered models. Also check the postgres image is
in its image list after DB1 (the list comes from `compose config --images`, so it follows).
Test: dry run with a fake `VibeVoice-Large` lists it; an unregistered candidate is not copied.

### IN9 — Setup ports, group hint, `openspeakers.sh` (S12)

Fix: read the two ports from `.env`; docker-group check before `docker info`, named in the error;
copy `openspeakers.sh` or move the README sentence under "Build from source" (trap: a prod install
exposes `start build`; prefer moving the sentence). Test: re-run with `FRONTEND_PORT=5300` in `.env`
prints 5300.

### IN10 — Quotes from `.env` (S13)

Fix: one shared `setting()` helper (in `scripts/lib/env.sh`) used by `download-models.sh`,
`package-offline.sh` and DB5's script: strip one pair of quotes and a trailing `#` comment on
unquoted values. Test: quoted value → `/srv/models`; unquoted unchanged.

### IN11 — Help and health (D1)

Fix: help lists 8 workers including `worker-asr`; `health_check` returns non-zero when a core
service fails. Test: health with a failing fake docker exits 1.

### IN12 — `ENVIRONMENT`, `LOG_LEVEL` (E1)

Fix (measured by the refute, 407 passed): delete `ENVIRONMENT` from config, template and `main.py:54`;
`--loglevel=${LOG_LEVEL:-info}` in all eight worker commands. Test: `LOG_LEVEL=DEBUG docker compose
config` shows `--loglevel=DEBUG`; unset shows `info`.

### IN13 — Dead settings (E2)

Fix: delete `QWEN3_TTS_MODEL_PATH`, `KOKORO_MODEL_PATH` (`config.py:80-81`); `extra="ignore"` keeps
old `.env` files loading (measured 407 passed).

### IN14 — `.env.example` tiers (E3, right-sized)

Fix: REQUIRED (none), COMMON, ADVANCED sections; commented ADVANCED lines for
`GPU_DEVICE_ID_<GROUP>`, `MAX_GENERATION_SECONDS`, `F5_TTS_AUTO_TRANSCRIBE`; store layout comment
adds `tts-candidates/`. `MAX_UPLOAD_MB` and `ALLOWED_HOSTS` are added by U after BE2 and BE3 land
(the refute's condition "only once the UI reads it from the backend" is met by BE2). Docs-site:
`configuration/basic.md`, `advanced.md`.

### IN15 — Smaller traps (P1 to P4)

P1: `openspeakers.sh` stops `source ./.env`; read keys with the IN10 helper. P2: in IM8. P3: `db
revision` requires the development overlay (message). P4: `docs/PLAN.md` gets a "historical
(2026-03-27)" header.

### IN16 — Container logs never rotate

**Class:** LATENT · **Severity:** Low · **Size:** S. Evidence: `rg -n 'logging|max-size'
docker-compose*.yml` → nothing; services use Docker's default `json-file` with no size limit on a
host that runs for months. Fix: an `x-logging` anchor (`json-file`, `max-size: 10m`, `max-file: 3`)
applied to every service in `docker-compose.yml` (OpenProcessor uses the same `*default-logging`
anchor). Test: `docker compose config` shows the options on all services.

### RL1 — Setup installs v0.2.0 files that do not match (S1) — owner-gated

**Class:** LIVE on push · **Severity:** Critical · **Size:** M. Evidence: `gh release list` →
v0.2.0 Latest; replay of the setup copy step against `git archive v0.2.0` → build target with a
missing context, machine-specific model mounts, downloader ignores `asr,scoring`; Docker Hub holds only
0.2.0 images (refute U2). Lane S does step 2 only: the setup script refuses a release without
`docker-compose.multigpu.yml` (refute: cheapest correct guard) and README stops naming
`OPENSPEAKERS_VERSION=0.2.0`. Steps owned by the owner: bump `VERSION`, `frontend/package.json`,
`pyproject.toml` to 0.3.0, build and publish all ten images (nine plus postgres) through IM2 and IM3,
publish the release, then push `main`, through the `release-round` skill. Trap: `docker_push.sh`
defaults to `VERSION`; run before the bump it overwrites 0.2.0 images.

## 8. Area: tests, guards and small docs (lane T)

### TS1 — WS dead-worker recheck and `/v1` speed clamp untested (T1 M14, M16)

**Class:** gap · **Severity:** Medium · **Size:** S. The other five survivors are covered by BE6,
BE8, BE9, BE10 and BE2. Fix: M14 — `SqliteApp` WS test, job `RUNNING`, no publish, row moved to
`FAILED`, socket ends with `type: error` within `_RECHECK_SECONDS + 1` (patched small); control: a
live event is forwarded first. M16 — `speed: 4` → job `parameters.speed == 2.0` (clamp intended,
refute). Done when all 16 mutations are killed (M08 gone with BE10's deletion): the coordinator
re-runs them in `git archive` trees after the merges.

### TS2 — Loose asserts (T2, LATENT per refute)

Drive-by: `test_every_default_is_inside_its_own_range` collects range params and `assert ranges`
(measured red with `params=[]`, green fixed); `test_smoke.py:57` `assert models` before the loop;
`:134` `== 404`; `:24` `== {"status": "ok"}`. No new guard (right-sized).

### TS3 — Smoke cloning list (T3)

Fix: targets from `GET /api/models` (`supports_voice_cloning`) like the non-cloning path
(`fetch_models()`, `scripts/test_all_models.py:101`); delete `CLONING_MODELS` and CLAUDE.md step 3's
mention (DOC3). Trap (unverified, GPU): F5 language variants and Chatterbox multilingual with the
English reference may score under 0.4; give `CLONING_TEXT_OVERRIDE` per-language text and record any
per-model floor with the measured score (memory baseline: Dia 0.43 is inherent).

### TS4 — Installer file list (T4, right-sized)

Unit-tier pytest: parse the copy list from `setup-openspeakers.sh` (after S) and assert every relative
path in the prod compose files and every overlay named in the generated `COMPOSE_FILE` is in it
(refute: no installer rewrite). Control: removing `configs` from a scratch copy of the list fails it.

### TS5 — Docs-vs-code guard checks links only (G1, right-sized)

`scripts/guards/guards.toml` `env_prefixes = ["OPENAI_", "ASR_", "WHISPER_", "MODEL_", "MAX_",
"API_", "ALLOWED_"]` (no `GPU_`: refute measured that `GPU_` turns the hook red on the real
`GPU_DEVICE_ID_MAIN`). Run it over all tracked Markdown, which includes `docs-site/docs/**` (measured:
`check_docs_vs_code.py --docs docs-site/docs` rc=0 today). Fix any real hit. `--openapi` deferred to
NS1. Test: a planted `MODEL_FAKE_KNOB` in a scratch README fails.

### TS6 — Stale docstrings (D2)

Fix the table rows: `scripts/test_all_models.py:8-10` path, `--help` text,
`scripts/eval_speaker_similarity.py:17-18`, `config.py:14` orphan comment, `docs/MODELS.md:18`. The
`docker_push.sh:13` row goes to D (owns that file).

### TS7 — `wav.ts` comment (X2 remainder)

`frontend/src/lib/wav.ts:2-3`: the backend accepts WebM; say why the UI still encodes WAV (or delete
the sentence). The CLAUDE.md half is done on main.

### TS8 — TTS page VRAM fit (F1, right-sized)

Refute RIGHT-SIZE: no new `/api/models` field; the TTS page reads `GET
/api/models/{id}/settings` for the chosen model and shows `gpus[effective.gpu].problem`; delete
`shortfall`. Tests: `npm run check`, a vitest for the helper; control: no warning when the problem
is null.

## 9. Area: docs

### DOC1 — Screenshots (wave step)

**Class:** LIVE (public repo) · **Severity:** Medium · **Size:** S. Evidence: `docs/screenshots/` (9
files) and `docs-site/static/img/screenshots/` (5) show the 0.2 UI; `docs/screenshots/settings.png`
shows a machine path under the repo's `model_cache`. Fix, after all lanes merge, on the wave's live
stack with a demo-safe `.env` (neutral `MODEL_STORE_DIR` and paths, no host names): headless Chromium
(`~/.cache/ms-playwright/chromium-1260/chrome-linux64/chrome --headless=new`, `DISPLAY` not needed)
retakes every file at the same names and sizes; open each image and check for paths, host names and
IPs before committing.

### DOC2 — docs-site pages to re-check after each lane

Each lane updates its pages in the same lane (listed in its owned files). The coordinator re-checks
after the merges: `getting-started/*`, `configuration/*`, `operations/*`, `developer-guide/setup.md`,
`guides/{transcribe,open-webui,voice-cloning}.md`, the landing quick start in
`docs-site/site.config.ts`, `architecture/{overview,model-manager}.md`,
`api-reference/{overview,openai-compatible}.md`, `about/license-and-credits.md`.

| Lane | Pages it changes |
| --- | --- |
| P | `developer-guide/setup.md`, `developer-guide/testing.md` |
| S | `getting-started/*`, `configuration/basic.md`, `configuration/compose-files.md`, `configuration/model-store.md`, `operations/commands.md`, `site.config.ts` quick start |
| R | `architecture/model-manager.md`, `api-reference/openai-compatible.md` |
| U | `configuration/advanced.md`, `guides/voice-cloning.md`, `guides/transcribe.md`, `guides/open-webui.md`, `api-reference/overview.md` |
| D | `operations/backup-restore.md`, `architecture/overview.md`, `about/license-and-credits.md`, `configuration/gpus.md` only if compose ports change |
| T | `developer-guide/testing.md` (after P) |

Guard coverage (negative result, measured): `markdownlint-cli2` passes on all 36
`docs-site/docs/**` files (`pre-commit run markdownlint-cli2 --files …` → Passed) and
`check_docs_vs_code.py --docs docs-site/docs` rc=0; both hooks run on every tracked `.md` (no
`files:` filter), so `docs-site/docs/**` is already in scope. TS5 makes the guard check variables
there too.

### DOC3 — CLAUDE.md and CHANGELOG (coordinator, after the wave)

CLAUDE.md: tests need the development overlay and `requirements-dev.txt`; PG18 image and voiceprints
in the database (`voice_embeddings`, `job_embeddings`); kept models load at worker start; no-GPU
`COMPOSE_FILE`; drop "Adding a model" step 3's `CLONING_MODELS`. CHANGELOG Unreleased: every user-
visible change, "Upgrading from 0.2.0", the `.npy` skip removal planned for the next release.

## 10. Phase 2 (scoped, not lane work this round)

Real gaps against the standards that no audit raised. Each is a task for the next round, scoped
here so it is not lost.

- **NS1 — frontend types from the OpenAPI contract** (`rules/api.md`). `frontend/src/lib/api/*.ts`
  and `lib/models.ts` declare types by hand. Enumerate: export `openapi.json` from the app in a
  hook, generate with a maintained generator (read its docs; `openapi-typescript` is the usual one),
  replace the hand types file by file, and give TS5's guard `--openapi`. Size L; touches every API
  module, so it runs after this round's frontend changes.
- **NS2 — SQL into a repository layer** (`rules/database.md`). 19 `db.query`/`select(`/`db.execute`
  sites in `backend/app/api` and `backend/app/services` (`rg -n 'db\.query|select\(|db\.execute'
  backend/app/api backend/app/services | wc -l` → 19). New code in DB2 to DB4 already follows the
  rule (`app/db/embeddings.py`). Move the rest module by module with plan tests.
- **NS3 — integer keys inside** (`rules/database.md`). `tts_jobs`, `voice_profiles` use UUID primary
  keys. Changing released keys is an expand-and-contract migration across every FK; decide with the
  owner whether it is worth it for a single-user home app. New tables follow the rule.
- **NS4 — nginx security headers.** No `X-Content-Type-Options`, `Referrer-Policy` or CSP. A CSP must
  allow SvelteKit's inline bootstrap script (hash or nonce); measure before adding.

## 11. Wave (coordinator, on merged `main`)

GPU time is negotiated over relay before steps 4, 8 and 9; never in a lane.

1. Hooks: `.venv/bin/pre-commit run --all-files` and `--hook-stage pre-push`. Unit tier from the
   checkout: `cd backend && POSTGRES_HOST=db.invalid REDIS_HOST=redis.invalid ../.venv/bin/python -m
   pytest tests -m "not integration and not db" -q`. Frontend `npm test`, `npm run check`,
   `npm run build`.
2. Rebuild every image (`docker compose build`, postgres included). IM2 on all ten:
   `for i in backend worker worker-asr worker-f5 worker-fish worker-qwen3 worker-orpheus worker-dia
   frontend postgres; do scripts/release/check_image_contents.sh open_speakers-$i:latest; done`
   (frontend and postgres checked for `/app` absence only).
3. Trivy (IM3, IM4, IM6): `scripts/release/trivy_gate.sh config .`, `… fs .`, then `--ignore-unfixed
   image` for each image with `TRIVY_TIMEOUT=30m`, sequentially, JSON to `.claude/work/release/`.
4. PG18 rehearsal (DB5) on a copy: `docker compose exec -T postgres pg_dump -Fc` of the live PG17
   database to `backups/`; a scratch compose project (`-p os-pg18-rehearsal`, no published ports) runs
   the new image on its own volume; `pg_restore --exit-on-error`; `alembic upgrade head` against it;
   counts equal (`voice_profiles` 45, `tts_jobs` 535 or the day's count, `model_settings`,
   `alembic_version`); `alembic check` clean; then `docker compose -p os-pg18-rehearsal down -v`
   (scratch only). Then DB9: backup and restore on a second scratch project, counts equal.
5. Live cutover: `scripts/db/upgrade-postgres-18.sh` on the live stack; counts equal; the old
   `open_speakers_postgres_data` volume stays (owner-gated delete).
6. Start the stack; wait for `/api/models/status` to show Kokoro `loaded` without any request
   (BE15, bounded 180 s); backfill (DB3): 45 rows in `voice_embeddings`, `embedding_path` NULL for the
   40 former `.npy` voices; three `.npy` compared with recomputed vectors (cosine ≥ 0.999).
7. Backend full suite with the development overlay: `docker compose exec backend pytest tests -v`
   (unit, db and integration), migration test included; `db`-tier plan tests (DB4, DB7) pass.
8. GPU: one clone with Kokoro scoring end to end (a `job_embeddings` row, a score); the
   `/api/voices/{id}/similar` result for that voice; `scripts/test_all_models.py` for every worker
   whose lock changed (IM5), `--cloning` (TS3); VibeVoice presets with `weights_only=True` (BE14).
9. Security and limits: SE-03 proofs (403, 400, close 1008) and the refute's legitimate-caller table
   through nginx by LAN IP and host name (BE3); an upload over `MAX_UPLOAD_MB` through 5200 and 8080
   gets the API's 413 (BE2); `starve.py` with 60 waiters (BE4); `decode_bomb.py` (BE1); cold
   `GET /api/voices` under 0.2 s (DB6).
10. Fresh install: clone merged `main` into `.claude/tmp/fresh`, follow README word for word with
    the existing model store mounted read-only (`MODEL_STORE_DIR` pointing at it) and
    `download-models.sh --dry-run` (no download); the live stack is stopped during this test (fixed
    container names) and restored after; follow CONTRIBUTING to the tests (IM11); the no-GPU
    `COMPOSE_FILE` config check (IN3); then `docker compose down -v` of the fresh project and remove
    the folder.
11. Headless Chromium over every page (the drawer's "Sounds like", the upload hint with the served
    limit, the TTS fit warning); then DOC1 screenshots with the demo-safe `.env`.
12. Mutation re-run (TS1) in `git archive` trees; independent Opus review of the whole diff and of
    the CI and hook pipeline for duplicate runs and rebuilds (the `db` CI step builds the postgres
    image once).
13. DOC3; repo-specific image cleanup (owner approved specific cleanup on 2026-12-22): remove only
    superseded `open_speakers-*` image ids that no container uses (`docker image ls
    'open_speakers-*'`, dangling after the rebuild) and `open_speakers-frontend:dev` if the override
    rebuilt it; nothing else. Report what was removed and the free space on the data disk.

## Appendix A — Method

- Audits: three dimensions at `a823572` with the `codebase-audit` skill; one adversarial refute per
  report (all proofs re-run by the refuters; fixes measured in `git archive` copies). This plan
  re-read all six reports and applied every refute verdict.
- Re-verified for this plan (2026-12-22, read-only): code unchanged since `a823572`; built image
  contents of backend and `worker-asr`; Trivy JSON for backend, frontend, `worker-asr`, `fs` with the
  correct flags, and `config`; upstream digests of `python:3.12-slim` and
  `nginx-unprivileged:1.30-alpine`; live counts in Postgres; `worker-kokoro` log timings;
  `test_downloaded_models.py` in the live backend container; hadolint absence in CI by reading;
  docs-site guard coverage. Scratch outputs were in `.claude/tmp/plan/` (removed).
- Documents read: pgvector-python README (SQLAlchemy, psycopg 3), VectorChord indexing page,
  docker-library/postgres PR 1259, OpenProcessor's postgres Dockerfile and compose service,
  OpenAudio's vector model, migration, `UploadLimit` and limits store, the standards kit's supply-chain standard,
  `rules/docker.md`, `rules/database.md`, the `migration-safety` and `supply-chain-gate` skills.

## Appendix B — Negative results

- Trivy `config` (correct invocation, `.claude` skipped): 0 HIGH/CRITICAL misconfigurations in 11
  targets.
- Python packages in the backend and `worker-asr` images: 0 HIGH/CRITICAL (all findings are Debian
  OS packages with no fix yet).
- `backend/requirements.txt`, `frontend/package-lock.json`, `requirements-worker-asr.lock`,
  `requirements-worker-dia.lock`: 0 HIGH/CRITICAL in the fs scan.
- Frontend XSS: `rg -n '\{@html|innerHTML|marked|markdown|DOMPurify|eval\(' frontend/src` → only a
  local helper named `marked` and a test title; no HTML rendering of user text.
- Reference audio path is set only at creation (`voices.py:211`, `voice_library.py:52`): no stale
  voiceprint after an edit; DB3 needs no invalidation path.
- WebSocket job ids are UUIDv4; `/ws/gpu` sends GPU statistics only; with BE3's origin rule a
  foreign page cannot read either.
- Base image digests for `python:3.12-slim` and `nginx-unprivileged:1.30-alpine` are the current
  tag digests (no bump available).
- Docs guards already cover `docs-site/docs/**` (DOC2).
- From the audits (re-derived by refuters, held): no route collisions; every Celery task routed at
  its call sites; API token comparison constant-time; Redis clients time out (redis-py 8.2.1 defaults
  5 s); no SQL from strings; containers non-root with digest-pinned bases; no secrets tracked.

## Appendix C — Refuted, reclassified and corrected claims

| Claim | Verdict | Source |
| --- | --- | --- |
| S5 High | Medium: fails safe, no data loss | env refute |
| S11 Medium | Low: optional models, air-gapped path | env refute |
| S3 fix "cache positive results" | RIGHT-SIZE to the restart step: workers snapshot the registry | env refute |
| G1 prefixes incl. `GPU_` | BREAKS pre-push on real `GPU_DEVICE_ID_MAIN`; drop `GPU_` | env refute |
| E3 "advertise `MAX_UPLOAD_MB`" | only after the UI reads it (BE2 does that) | env refute, reconciled |
| B2 delegate to `resolve_voice` | BREAKS 3 tests; one UUID guard | tests refute |
| B3 step 4 "drop serving the limit" | superseded: BE2 serves it (owner parity request W5, E3 condition) | this plan |
| B9 `_get_db` import | BREAKS 16 tests; churn, only with adjacent edits via `database.SessionLocal()` | tests refute |
| F2 three thresholds | NOT A DEFECT: three measures, each documented | tests refute |
| F3 two formatters | NOT A DEFECT: different precision, unreachable inputs | tests refute |
| T2 LIVE test defect | LATENT Low: siblings catch the regressions | tests refute |
| T4 Medium, installer rewrite | Low-Med; a copy-list test only | tests refute |
| X1 vendored guard duplicates | churn here; fix upstream in the standards kit | both |
| SE-01 step 1 refuse >300 s | changes accepted behaviour; product decision, not in the fix | sec refute |
| SE-02 spread content-type list | BREAKS OpenAI `video/mpeg`; delete the list | sec refute |
| SE-02 custom byte-counting middleware | RIGHT-SIZE: Starlette's `RequestBodyLimitMiddleware` exists in the pinned version | this plan (read `starlette/middleware/body_limit.py`) |
| SE-03 host allowlist | BREAKS Open WebUI and LAN UI; Fetch Metadata plus IP-literal rule | sec refute |
| SE-04 "40 waiters, 5.4 s" | 40 → 0.41 s, 60 → 6.25 s; fix is a limiter, not polling | sec refute |
| EF-02, EF-03 paging | dropped (45 rows, 536 rows); indexes and stored length kept | sec refute |
| EF-06 polling | INFO, not a task | sec refute |
| Refute S10/U3 "mypy is declared nowhere" | **wrong**: `backend/requirements.txt:43 mypy==2.5.0` at `a823572` and at HEAD (`git show a823572:backend/requirements.txt`). The real gap is that it sits in the runtime file; IM1 moves it to `requirements-dev.txt` | this plan |
| X2 CLAUDE.md WebSocket line | fixed on main `cc49608` | coordinator |
| SC "allowlist every unfixed finding" | default changed to `--ignore-unfixed` with the full report kept; coordinator decision recorded in IM3 | this plan |

## Appendix D — Owner-gated (not lane work)

- Push `main`, tag, release 0.3.0, publish all ten images (RL1; S1 needs the release with the push;
  IN4 and IM2/IM3 run before it).
- Docker build-cache prune (the general one). Repo-specific image cleanup in wave step 13 is the only
  removal done without asking again.
- Deleting test voices `zz-verify` and `zz-ui-clone`.
- Deleting the old Postgres volume `open_speakers_postgres_data` after the PG18 cutover.
- Removing `audio_output/voices/_embed/*.npy` after DB3's backfill is verified.
- GitHub Settings → Pages → Source: GitHub Actions, so `docs-links.yml` (lychee, weekly) stops
  failing (DOC4).
- Whether to allowlist unfixed Debian ids line by line instead of `--ignore-unfixed` (IM3).
- NS3 (integer keys inside for existing tables).

## Appendix E — Completeness and value pass

What the three audits did not cover, and where it went:

| Gap | Outcome |
| --- | --- |
| Frontend XSS and markdown rendering | Checked, clean (appendix B). No task. |
| WebSocket auth | No auth by design (unauthenticated trusted LAN, documented); browser-borne access closed by BE3; ids unguessable. No task. |
| Backup and restore of vector data | DB9 (custom-format dump, `--exit-on-error`, same image), DB5 counts check, wave step 4. |
| Installer upgrade path from 0.2.0 | IN4 (compose, weights, and now the database via DB5), RL1. |
| PG18 data path change | DB1 trap, measured from the image's PR. |
| CI cannot run hadolint | IM7 (new). |
| Release gate correctness | IM3 (new), IM6. |
| Container log growth | IN16 (new). |
| Frontend types not generated, SQL outside a repository layer, UUID keys inside | NS1, NS2, NS3 (scoped, phase 2). |
| Security headers | NS4 (scoped). |
| Rate limiting of generation | Not a task: single-user trusted network; BE4's limiter bounds the waits that harm the API. |
| Memory limit on `backend` | Not a task: BE1 removes the unbounded decode; a limit would only turn the next bug into a restart. |
| Machine path in a public screenshot | DOC1. |
| AGPL notice for VectorChord | DB1 step 4. |

Value test applied: every task above fixes a reproduced or read defect, closes a standards gate the
global rules make mandatory before feature work (IM1, IM2, IM3, IM7, DB10), or is the owner's
decision (DB1 to DB5). Cut as churn, with reasons in appendix C: F2, F3, EF-06, B9 as its own change,
cursor paging for 45 and 536 rows, X1 in this repo, a new test-assertion detector (T2). Nothing real
was dropped: right-sized items keep their finding and a smaller fix.

Not verified by this plan: GPU worker image scans (timed out in the coordinator's run; IM6); whether
Orpheus runs on the widened lock; whether the F5 language variants clear 0.4; Chrome's Local Network
Access effect on BE3; vLLM's listeners once loaded; `alembic check` behaviour with a `vector`
column and a `vchordrq` index; SQLite compiling the vector column in `SqliteApp`; the nginx template
mechanism for the +1 MB envelope; hadolint failing in CI (read, not run).
