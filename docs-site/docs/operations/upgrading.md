---
description: Move to a newer version.
---

# Upgrading

[Back up](backup-restore.md) first. Database migrations run when the new backend starts.

## Source checkout

```bash
git pull
docker compose build
./scripts/db/upgrade-postgres-18.sh --if-needed   # moves a 0.2.0 database; otherwise does nothing
docker compose up -d
```

Compare `.env.example` with your `.env` for new settings, and run `download-models.sh` again for
the models you use; it fetches only what is missing. The
[changelog](https://github.com/attevon-llc/OpenSpeakers/blob/main/CHANGELOG.md) lists what changed.

## Published images

Run the setup script again from the folder above your install folder. It keeps your `.env`, fetches
the release's compose files, sets `VERSION` to that release, pulls the images and moves a 0.2.0
database to PostgreSQL 18 before it starts the stack. If `COMPOSE_FILE`
no longer fits the files or the machine, it shows the new line and asks before writing it.

## Coming from 0.2.0

- 0.3.0 runs PostgreSQL 18 in a new volume, `postgres18_data`, which the old data folder cannot be
  read into. `scripts/db/upgrade-postgres-18.sh` dumps the 0.2.0 database, restores it there and
  compares the row counts; the setup script runs it for you. The old `postgres_data` volume and the
  dump in `backups/` are kept: remove them once your voices and history look right (the script
  prints the command). If the stack was started on 0.3.0 before the move, the voice library is
  empty and the script stops; it names the command that removes the empty new volume, after which
  it runs.
- The MODEL_CACHE_DIR setting is gone. Weights now come from `MODEL_STORE_DIR`, mounted read-only, and the
  containers no longer download models on first use.
- To avoid downloading again, move your old `huggingface` and `torch` cache folders into
  `MODEL_STORE_DIR/open_speakers/`, make them readable by uid 1000, and run
  `download-models.sh` for the ids you use.
- See [Model store](../configuration/model-store.md) for the layout.
- [Upgrading from 0.2.0](../getting-started/install.md#upgrading-from-020) lists the changed
  settings and the commands.
