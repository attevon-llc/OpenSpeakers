#!/usr/bin/env bash
# Move an install's PostgreSQL 17 data (0.2.0 and earlier: the volume `postgres_data`) to the
# PostgreSQL 18 image the compose files now run (volume `postgres18_data`), by dump and restore: a new
# major cannot read the old data folder.
#
#   scripts/db/upgrade-postgres-18.sh [--if-needed]
#
# --if-needed: a PostgreSQL 18 volume that already holds a database means the upgrade is done, exit 0
# (setup-openspeakers.sh runs it on every install). Without it that state is refused (exit 1).
#
# It stops the backend and the workers, dumps the old database with PostgreSQL 17's pg_dump (from the
# running 17 container, else a temporary one on the old volume), restores it into the new server with
# PostgreSQL 18's pg_restore (newer reads older), compares row counts, and starts the backend (which
# migrates) and the workers. The dump stays in backups/ and the old volume is never removed: the
# command to remove it is printed for the owner. Nothing to upgrade (no old volume) exits 0.
set -euo pipefail

if_needed=false
case "${1:-}" in
    "") ;;
    --if-needed) if_needed=true ;;
    *)
        echo "usage: $0 [--if-needed]" >&2
        exit 2
        ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
# shellcheck source=scripts/lib/env.sh
source scripts/lib/env.sh

# The image 0.2.0 ran, by digest; an offline install has it under its tag only.
PG17_IMAGE="postgres:17.12-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325"
PG17_TAG="postgres:17.12-alpine"
COUNTED="'voice_profiles','tts_jobs','model_settings','alembic_version'"
# One line per table that exists: "<table> <rows>", for any server version.
COUNT_SQL="SELECT table_name || ' ' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I', table_name), false, true, '')))[1]::text FROM information_schema.tables WHERE table_schema = 'public' AND table_name IN (${COUNTED}) ORDER BY 1"

log() { printf '[upgrade] %s\n' "$*"; }
fail() {
    printf '[upgrade] ERROR: %s\n' "$*" >&2
    exit 1
}

user="$(setting POSTGRES_USER openspeakers)"
database="$(setting POSTGRES_DB openspeakers)"

# The project name decides the volume names, and it follows the folder unless set (never guessed).
project="$(docker compose config --format json | sed -n 's/^  "name": "\(.*\)",$/\1/p' | head -n 1)"
[[ -n "$project" ]] || fail "could not read the compose project name (docker compose config)"

volume_of() {
    docker volume ls -q \
        --filter "label=com.docker.compose.project=${project}" \
        --filter "label=com.docker.compose.volume=$1"
}

old_volume="$(volume_of postgres_data)"
if [[ -z "$old_volume" ]]; then
    log "No PostgreSQL 17 volume for project ${project}: nothing to upgrade."
    exit 0
fi

pg17_image="$PG17_IMAGE"
if ! docker image inspect "$PG17_IMAGE" > /dev/null 2>&1 && docker image inspect "$PG17_TAG" > /dev/null 2>&1; then
    pg17_image="$PG17_TAG"
fi

new_volume="$(volume_of postgres18_data)"
if [[ -n "$new_volume" ]] \
    && docker run --rm --network none -v "${new_volume}:/new:ro" --entrypoint sh "$pg17_image" \
        -c 'test -e /new/18/docker/PG_VERSION'; then
    if [[ "$if_needed" == true ]]; then
        log "The PostgreSQL 18 volume ${new_volume} already holds a database: nothing to upgrade."
        exit 0
    fi
    log "The PostgreSQL 18 volume ${new_volume} already holds a database; nothing was changed."
    log "If it is an empty install started by mistake, remove it and run this again:"
    log "  docker compose stop postgres && docker compose rm -f postgres && docker volume rm ${new_volume}"
    exit 1
fi

# Writers stop first, so the dump is the last state.
writers=()
for service in $(docker compose ps --services --status running); do
    [[ "$service" == backend || "$service" == worker* ]] && writers+=("$service")
done
if [[ ${#writers[@]} -gt 0 ]]; then
    log "Stopping ${writers[*]}"
    docker compose stop "${writers[@]}"
fi

temp=""
cleanup() { [[ -z "$temp" ]] || docker rm -f "$temp" > /dev/null 2>&1 || true; }
trap cleanup EXIT

source_container="$(docker compose ps -q --status running postgres)"
running_version=""
[[ -z "$source_container" ]] || running_version="$(docker exec "$source_container" postgres --version)"
if [[ "$running_version" != *" 17."* ]]; then
    temp="${project}-pg17-upgrade"
    log "Starting PostgreSQL 17 on ${old_volume} (temporary, no published port)"
    docker run -d --rm --name "$temp" --network none \
        -v "${old_volume}:/var/lib/postgresql/data" "$pg17_image" > /dev/null
    source_container="$temp"
    ready=""
    for _ in $(seq 1 60); do
        if docker exec "$temp" pg_isready -q -U "$user"; then
            ready=yes
            break
        fi
        sleep 1
    done
    [[ -n "$ready" ]] || fail "PostgreSQL 17 on ${old_volume} did not start within 60 s"
fi

psql_source() { docker exec "$source_container" psql -X -tA -v ON_ERROR_STOP=1 -U "$user" -d "$database" -c "$1"; }

bytes="$(psql_source 'SELECT pg_database_size(current_database())')"
if [[ "$bytes" -gt 1000000000 ]]; then
    log "The database is $((bytes / 1000000000)) GB; the dump needs up to that much free space in backups/."
fi

mkdir -p backups
dump="backups/pg17-$(date +%Y%m%d_%H%M%S).dump"
log "Dumping ${database} to ${dump}"
docker exec "$source_container" pg_dump -Fc -U "$user" -d "$database" > "$dump"
source_counts="$(psql_source "$COUNT_SQL")"
cleanup
temp=""

log "Starting the PostgreSQL 18 service"
docker compose up -d --wait postgres
log "Restoring ${dump}"
docker compose exec -T postgres pg_restore --exit-on-error --no-owner -U "$user" -d "$database" < "$dump"
target_counts="$(docker compose exec -T postgres psql -X -tA -v ON_ERROR_STOP=1 -U "$user" -d "$database" -c "$COUNT_SQL")"

if [[ "$source_counts" != "$target_counts" ]]; then
    printf '[upgrade] Row counts differ. PostgreSQL 17:\n%s\n[upgrade] PostgreSQL 18:\n%s\n' \
        "$source_counts" "$target_counts" >&2
    fail "stopped; both volumes and ${dump} are kept, the backend and workers stay stopped"
fi
log "Row counts match:"
sed 's/^/  /' <<< "$source_counts"

log "Starting the backend (it applies the new migrations)"
docker compose up -d --wait backend
others=()
for service in "${writers[@]}"; do
    [[ "$service" == backend ]] || others+=("$service")
done
if [[ ${#others[@]} -gt 0 ]]; then
    docker compose up -d "${others[@]}"
fi

log "Done. The PostgreSQL 17 volume is kept; once the voices and history look right, remove it with:"
log "  docker volume rm ${old_volume}"
