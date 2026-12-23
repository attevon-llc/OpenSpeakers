---
description: Back up the database, the audio folder and your settings.
---

# Backup and restore

Three things hold your data:

| What | Where |
| --- | --- |
| Jobs, saved voices, model settings | PostgreSQL (Docker volume) |
| Generated audio and voice reference clips | `AUDIO_OUTPUT_DIR` (default `./audio_output`) |
| Configuration | `.env` |

Model weights can be downloaded again.

## Back up

```bash
mkdir -p backups
docker compose exec -T postgres pg_dump -U openspeakers openspeakers > backups/openspeakers.sql
tar -czf backups/audio_output.tar.gz audio_output
cp .env backups/env.backup
```

In a source checkout, `./openspeakers.sh db backup` writes a timestamped dump into `backups/`. Use
your own values if you changed `POSTGRES_USER`, `POSTGRES_DB` or `AUDIO_OUTPUT_DIR`. The `.env`
copy holds your database password and API token: protect it.

## Restore

The dump restores into an **empty** database. This replaces the current database:

```bash
docker compose down                      # stops everything; the database volume stays
docker compose up -d postgres
docker compose exec -T postgres dropdb -U openspeakers openspeakers
docker compose exec -T postgres createdb -U openspeakers openspeakers
docker compose exec -T postgres psql -U openspeakers openspeakers < backups/openspeakers.sql
tar -xzf backups/audio_output.tar.gz
docker compose up -d
```

Wait for `docker compose ps` to show `postgres` as healthy before running `dropdb`. The audio folder
must be writable by uid 1000.
