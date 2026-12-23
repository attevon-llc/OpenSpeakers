---
description: The release round, then the tag, the images and the GitHub release.
---

# Releasing

A release is one commit that passed the release round, then four steps in this order. The round never
tags or pushes; nothing is published until it passes.

## 1. The release round

`scripts/test/round.sh` runs every test tier, the image gate and a fresh install on one pinned commit,
and writes `status.tsv` and `verdict.txt` (which names the commit) to `.claude/tmp/round-<time>/`.

```bash
MODEL_STORE_DIR=/path/to/models GPU_DEVICE_ID=0 ALLOWED_GPUS=0 \
COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml \
  scripts/test/round.sh --expect-head "$(git rev-parse HEAD)"
```

| Option | Meaning |
| --- | --- |
| `--preflight` | Check tools, disk and the tree only. |
| `--only t1,t2` | Run only these tiers (a fix round reruns the tiers its fixes touched). |
| `--expect-head SHA` | Fail unless `HEAD` is that commit and the tree is clean. |
| `--out DIR` | Where to write `status.tsv`, the logs and `verdict.txt`. |

The tiers run in this order: hooks (both stages, every file), unit, cloning-eval, frontend, docs, images,
db, stack, integration, smoke and fresh install.

- **images** builds every image as a release does, then checks each one's contents
  (`scripts/release/check_image_contents.sh`) and scans it with Trivy (`scripts/release/trivy_gate.sh`),
  then scans the tree's dependency files and configuration.
- **db** runs the migration, extension and query-plan tests on an empty server of the stack's own
  PostgreSQL image.
- **stack** restarts the running instance (`COMPOSE_FILE` as it uses it) on the new images. **integration**
  and **smoke** (every model, then every cloning model) run against it.
- **fresh** is `scripts/test/fresh_install.sh`: the setup script installs this commit
  (`OPENSPEAKERS_ARCHIVE`) beside the running instance on ports 15200, 18080, 15432 and 16379, once with the
  GPU and once without. It checks health, the web page, the models listed from the store, the `/v1` key
  and a Kokoro clip, then removes the instance and checks that the model store was not written to.

A tier that runs images is `blocked`, not run, unless every image was built from the commit under test. A
red tier is not retried until it passes; fix the cause and rerun it with `--only`.

It needs Docker, Trivy, an existing model store (nothing downloads weights), a free GPU and about 60 GB
of free disk.

## 2. Version and changelog

In one `chore(release): X.Y.Z` commit: `VERSION` (`vX.Y.Z`), `pyproject.toml`,
`backend/app/__init__.py`, and the `version` of `frontend/` and `docs-site/` (their `package.json` and the
top of their lock files). Move the changelog's `Unreleased` section under `[X.Y.Z] - date` and add its
compare link. `backend/tests/test_version.py` keeps the version files equal. Run the round on this commit.

## 3. Tag and images

```bash
git tag -a vX.Y.Z -m "OpenSpeakers X.Y.Z"
git push origin main vX.Y.Z
scripts/docker_push.sh X.Y.Z
```

`scripts/docker_push.sh` tags the images the round built as `davidamacey/openspeakers-<name>:X.Y.Z` and
`:latest`. It checks every image's contents and scans every image with Trivy first, and pushes nothing
unless all of them pass.

## 4. The GitHub release

Publish it last: the setup script installs the latest release, so the release must not exist before its
images do.

```bash
gh release create vX.Y.Z --title "OpenSpeakers X.Y.Z" --notes-file <the X.Y.Z section of CHANGELOG.md>
```

## 5. Check the published release

```bash
FRESH_PUBLISHED=1 MODEL_STORE_DIR=/path/to/models GPU_DEVICE_ID=0 scripts/test/fresh_install.sh
```

This runs the one-line installer from GitHub, as a new user does, against the release and its Docker Hub
images.
