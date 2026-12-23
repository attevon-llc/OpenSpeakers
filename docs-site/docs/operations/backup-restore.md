---
description: Back up the database, the audio folder and your settings.
---

# Backup and restore

Three things hold your data:

| What | Where |
| --- | --- |
| Jobs, saved voices, voiceprints, model settings | PostgreSQL (Docker volume `postgres18_data`) |
| Generated audio and voice reference clips | `AUDIO_OUTPUT_DIR` (default `./audio_output`) |
| Configuration | `.env` |

Voiceprints, the speaker fingerprints used for the similarity score and for "Sounds like", are
stored in the database, so a database backup holds them. Model weights can be downloaded again.

## Back up

```bash
mkdir -p backups
docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > backups/openspeakers.dump
tar -czf backups/audio_output.tar.gz audio_output
cp .env backups/env.backup
```

In a source checkout, `./openspeakers.sh db backup` writes the same custom-format dump into
`backups/openspeakers_<time>.dump`. Use your own `AUDIO_OUTPUT_DIR` if you changed it. The `.env`
copy holds your database password and API token: protect it.

## Restore

A dump restores into the **openspeakers PostgreSQL image** (`docker/postgres`: PostgreSQL 18 with
pgvector and VectorChord). A plain PostgreSQL server lacks the `vector` type and the `vchord`
library, and the restore stops at the voiceprint tables.

In a source checkout:

```bash
./openspeakers.sh db restore backups/openspeakers_20261222_120000.dump
tar -xzf backups/audio_output.tar.gz
```

It asks before it replaces the database, stops the backend and the workers, restores with
`pg_restore --clean --if-exists --exit-on-error --no-owner`, and starts them again. On an error it
stops at once, exits non-zero, and leaves the backend and the workers stopped. An older `.sql`
backup (0.2.0 wrote those) goes into an emptied database with `psql -v ON_ERROR_STOP=1`; the backend
then applies the migrations since that version.

By hand:

```bash
docker compose stop backend $(docker compose ps --services | grep '^worker')
docker compose exec -T postgres sh -c \
  'pg_restore --clean --if-exists --exit-on-error --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backups/openspeakers.dump
tar -xzf backups/audio_output.tar.gz
docker compose up -d
```

The audio folder must be writable by uid 1000.

## Reset

`./openspeakers.sh db reset` asks first, then drops and recreates the database inside the running
server (no volume is removed) and starts the backend, which creates the tables again. Jobs, voices
and voiceprints are gone; the audio files stay.
