#!/bin/bash
# A fresh install as a new user makes it, beside the running instance: setup-openspeakers.sh unattended,
# then health, the web page, the models listed from the store, the /v1 key, a Kokoro clip on the GPU, and
# removal. Once with the GPU, once without (a failing nvidia-smi first on PATH). An existing model store is
# mounted and never written to; nothing downloads weights.
#
# By default the files come from this commit (git archive, OPENSPEAKERS_ARCHIVE) and the images are the
# ones on this machine, tagged as the release (build them first: the round's images tier). With
# FRESH_PUBLISHED=1 it runs the one-line installer from GitHub against the published release and its
# Docker Hub images instead: the check after a release is out.
#
# usage: MODEL_STORE_DIR=/path GPU_DEVICE_ID=N [FRESH_MODES="gpu nogpu"] [FRESH_PUBLISHED=1] [FRESH_KEEP=1]
#        scripts/test/fresh_install.sh
# FRESH_KEEP=1 keeps a failed instance running for inspection instead of removing it.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
: "${MODEL_STORE_DIR:?set MODEL_STORE_DIR to an existing model store; this test never downloads models}"
[[ -d "$MODEL_STORE_DIR" ]] || {
    echo "no model store at $MODEL_STORE_DIR" >&2
    exit 2
}
MODES="${FRESH_MODES:-gpu nogpu}"
if [[ " $MODES " == *" gpu "* ]]; then
    : "${GPU_DEVICE_ID:?set GPU_DEVICE_ID to a free card for the gpu mode}"
fi
VERSION="$(sed 's/^v//' "$REPO/VERSION")"
HUB="${HUB_NAMESPACE:-davidamacey}"
ROOT="${FRESH_DIR:-$REPO/.claude/tmp/fresh}"
WEB_PORT=15200 API_PORT=18080
API="http://localhost:$API_PORT"
SETUP_URL="https://raw.githubusercontent.com/attevon-llc/OpenSpeakers/main/setup-openspeakers.sh"

current="" project=""
cleanup() {
    local status=$?
    if [[ -n "$current" && -f "$current/.env" ]]; then
        if [[ "$status" != 0 ]]; then
            (cd "$current" && docker compose ps -a && docker compose logs --no-color --timestamps) \
                > "$current.compose.log" 2>&1 || true
            echo "container logs: $current.compose.log" >&2
            if [[ "${FRESH_KEEP:-}" == 1 ]]; then
                echo "FRESH_KEEP=1: $current and its containers are kept (docker compose down -v there)" >&2
                return
            fi
        fi
        (cd "$current" && docker compose down -v --remove-orphans) > /dev/null 2>&1 || true
    fi
    [[ -z "$current" ]] || rm -rf "$current"
}
trap cleanup EXIT

step() { printf '\n== %s\n' "$*"; }
fail() {
    echo "FAIL: $*" >&2
    exit 1
}
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

wait_job() {
    local id="$1" status
    for _ in $(seq 1 300); do
        status="$(curl -sf "$API/api/tts/jobs/$id" | json 'd["status"]')"
        case "$status" in
            complete) return 0 ;;
            failed | cancelled) fail "job $id ended $status" ;;
        esac
        sleep 2
    done
    fail "job $id did not finish in 10 minutes"
}

# The local images under the names and tag the release's compose files run.
tag_local_images() {
    local name
    for name in postgres frontend backend worker worker-asr worker-fish worker-qwen3 worker-f5 \
        worker-dia worker-orpheus; do
        docker tag "open_speakers-$name:latest" "$HUB/openspeakers-$name:$VERSION" \
            || fail "no local image open_speakers-$name:latest; build the images first"
    done
}

run_mode() {
    local mode="$1" path="$PATH"
    local dir="$ROOT/$mode"
    project="osfresh-$mode"
    [[ ! -e "$dir" ]] || fail "$dir exists; remove it (and its instance) first"
    if [[ "$mode" == nogpu ]]; then
        mkdir -p "$ROOT/fakebin"
        printf '#!/bin/sh\necho "NVIDIA-SMI has failed" >&2\nexit 9\n' > "$ROOT/fakebin/nvidia-smi"
        chmod +x "$ROOT/fakebin/nvidia-smi"
        path="$ROOT/fakebin:$PATH"
    fi
    current="$dir"
    # The files the installer wrote to .env decide the stack, as for a new user, never the caller's.
    unset COMPOSE_FILE OPENWEBUI_NETWORK
    # Everything after setup reads these from the environment, so the instance keeps its own ports,
    # card and model store without its .env being edited.
    export GPU_DEVICE_ID="${GPU_DEVICE_ID:-0}"
    export COMPOSE_PROJECT_NAME="$project" MODEL_STORE_DIR ALLOWED_GPUS="$GPU_DEVICE_ID" \
        FRONTEND_PORT=$WEB_PORT BACKEND_PORT=$API_PORT POSTGRES_PORT=15432 REDIS_PORT=16379
    export OPENSPEAKERS_UNATTENDED=1 OPENSPEAKERS_DIR="$mode" OPENSPEAKERS_VERSION="$VERSION"

    step "$mode: install with the setup script"
    if [[ "${FRESH_PUBLISHED:-}" == 1 ]]; then
        (cd "$ROOT" && curl -fsSL "$SETUP_URL" | PATH="$path" bash)
    else
        (cd "$ROOT" && PATH="$path" OPENSPEAKERS_ARCHIVE="file://$ROOT/source.tar.gz" \
            bash "$REPO/setup-openspeakers.sh")
    fi
    cd "$dir"
    [[ -f .env ]] || fail "the installer left no .env"

    step "$mode: health, web page, models"
    timeout 180 bash -c "until curl -sf $API/health > /dev/null; do sleep 3; done" \
        || fail "the backend did not become healthy"
    [[ "$(curl -sf "http://localhost:$WEB_PORT/")" == *OpenSpeakers* ]] || fail "the web page does not load"
    local models
    models="$(curl -sf "$API/api/models" | json 'len(d if isinstance(d, list) else d["models"])')"
    [[ "$models" -gt 0 ]] || fail "no model is listed from $MODEL_STORE_DIR"
    echo "$models models listed"

    step "$mode: the /v1 key the installer generated"
    local token
    # shellcheck source=scripts/lib/env.sh
    token="$(. scripts/lib/env.sh && env_file_value API_TOKEN)"
    [[ -n "$token" ]] || fail "the installer generated no API_TOKEN"
    [[ "$(curl -s -o /dev/null -w '%{http_code}' "$API/v1/models")" == 401 ]] || fail "/v1 answers without the key"
    curl -sf -o /dev/null -H "Authorization: Bearer $token" "$API/v1/models" || fail "/v1 refuses the key"

    if [[ "$mode" == nogpu ]]; then
        [[ -z "$(docker compose ps -q worker-kokoro)" ]] || fail "a GPU worker started without a GPU"
    else
        step "$mode: a Kokoro clip"
        # Kokoro loads when its worker starts; until then a request gets 503, as it would for a user.
        local job state=""
        for _ in $(seq 1 150); do
            state="$(curl -sf "$API/api/models" \
                | json '[m["status"] for m in (d if isinstance(d, list) else d["models"]) if m["id"] == "kokoro"][0]')"
            [[ "$state" == "loaded" ]] && break
            sleep 2
        done
        [[ "$state" == "loaded" ]] || fail "Kokoro did not load within 300 s (status: $state)"
        job="$(curl -sf -H 'Content-Type: application/json' \
            -d '{"model_id": "kokoro", "text": "A fresh install speaks.", "language": "en", "voice_id": "af_heart"}' \
            "$API/api/tts/generate" | json 'd["job_id"]')"
        wait_job "$job"
        [[ "$(curl -sf "$API/api/tts/jobs/$job/audio" | wc -c)" -gt 10000 ]] || fail "the clip is empty"
    fi

    step "$mode: remove"
    docker compose down -v --remove-orphans
    [[ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")" ]] \
        || fail "containers of $project remain"
    [[ -z "$(docker volume ls -q --filter "label=com.docker.compose.project=$project")" ]] \
        || fail "volumes of $project remain"
    cd "$REPO"
    rm -rf "$dir"
    current=""
    echo "$mode: PASS"
}

mkdir -p "$ROOT"
if [[ "${FRESH_PUBLISHED:-}" != 1 ]]; then
    git -C "$REPO" archive --prefix="OpenSpeakers-$VERSION/" -o "$ROOT/source.tar.gz" HEAD
    tag_local_images
fi
marker="$ROOT/.started"
touch "$marker"
for mode in $MODES; do
    run_mode "$mode"
done
step "model store untouched"
[[ -z "$(find "$MODEL_STORE_DIR" -newer "$marker" -print -quit)" ]] || fail "something wrote to $MODEL_STORE_DIR"
rm -rf "$ROOT"
echo "fresh install: PASS ($MODES${FRESH_PUBLISHED:+, published release})"
