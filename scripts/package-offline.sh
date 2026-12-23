#!/usr/bin/env bash
# Package a built checkout for an air-gapped machine: images, model store, VibeVoice code, compose
# files and an install.sh.
#
# Usage: ./scripts/package-offline.sh [-o <dir>] [--no-models] [--dry-run]
#
# First run: ./scripts/download-models.sh && docker compose build
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

output="$REPO_DIR/dist/openspeakers-offline-$(date +%Y%m%d)"
copy_models=true
dry_run=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        -o | --output)
            output="$2"; shift 2
            ;;
        --no-models)
            copy_models=false; shift
            ;;
        --dry-run)
            dry_run=true; shift
            ;;
        -h | --help)
            sed -n '2,/^set -/{ /^set -/d; s/^# \{0,1\}//; p }' "$0"; exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2; exit 1
            ;;
    esac
done

run() {
    if [[ "$dry_run" == true ]]; then
        echo "[dry-run] $*"
    else
        "$@"
    fi
}

setting() { # name, default: the environment, else .env, else the default
    local value="${!1:-}"
    if [[ -z "$value" && -f .env ]]; then
        value="$(sed -n "s/^$1=//p" .env | tail -1)"
    fi
    printf '%s' "${value:-$2}"
}

store="$(setting MODEL_STORE_DIR ./model_store)"
vibevoice="$(setting VIBEVOICE_REPO_PATH ./vibevoice-repo)"

run mkdir -p "$output/images" "$output/configs" "$output/audio_output" "$output/model_store"

# The image list comes from the compose files, so it cannot drift from them.
images="$(docker compose -f docker-compose.yml -f docker-compose.offline.yml config --images | sort -u)"
while IFS= read -r image; do
    # Third-party images are built from digest pins; save them under the tag the offline overlay names.
    pinned="$(docker compose -f docker-compose.yml config --images | grep -F "$image@" | head -1 || true)"
    if [[ -n "$pinned" ]]; then
        run docker pull "$pinned"
        run docker tag "$pinned" "$image"
    elif ! docker image inspect "$image" > /dev/null 2>&1; then
        echo "Image $image is not built. Run: docker compose build" >&2
        exit 1
    fi
    file="$output/images/$(printf '%s' "$image" | tr '/:' '__').tar.gz"
    echo "Saving $image"
    if [[ "$dry_run" == false ]]; then
        docker save "$image" | gzip -1 > "$file"
    fi
done <<< "$images"

if [[ "$copy_models" == true ]]; then
    # Only what the containers load: the store may hold many other models.
    paths=()
    for path in open_speakers fish-speech/s2-pro vibevoice/VibeVoice-Realtime-0.5B vibevoice/VibeVoice-1.5B; do
        if [[ -e "$store/$path" ]]; then
            paths+=("$store/./$path")
        else
            echo "Not in the model store, left out: $path" >&2
        fi
    done
    [[ ${#paths[@]} -gt 0 ]] || {
        echo "No models in $store" >&2; exit 1
    }
    run rsync -a --relative --info=progress2 --exclude='*.lock' --exclude=optimizer.bin \
        --exclude=pytorch_model_fsdp.bin --exclude='rng_state_*' "${paths[@]}" "$output/model_store/"
fi
# demo/ holds the built-in VibeVoice voice presets.
run rsync -a --exclude=.git --exclude=__pycache__ --exclude='*.egg-info' "$vibevoice/" "$output/vibevoice-repo/"

run cp docker-compose.yml docker-compose.gpu.yml docker-compose.offline.yml docker-compose.openwebui.yml \
    docker-compose.multigpu.yml \
    .env.example "$output/"
run rsync -a configs/ "$output/configs/"

if [[ "$dry_run" == false ]]; then
    cat > "$output/install.sh" << 'INSTALL'
#!/usr/bin/env bash
# Offline installer. Run from the package directory.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

command -v docker > /dev/null || { echo "Docker is not installed." >&2; exit 1; }
docker compose version > /dev/null || { echo "The Docker Compose v2 plugin is not installed." >&2; exit 1; }

for tarball in images/*.tar.gz; do
    docker load < "$tarball"
done

if [[ ! -f .env ]]; then
    sed -e 's|^COMPOSE_FILE=.*|COMPOSE_FILE=docker-compose.yml:docker-compose.offline.yml:docker-compose.gpu.yml|' \
        -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')|" \
        .env.example > .env
    echo "Created .env; review it (POSTGRES_PASSWORD, MODEL_STORE_DIR, API_BIND_ADDRESS)."
fi

mkdir -p audio_output
# The containers run as uid 1000 and write here.
if [[ "$(id -u)" != 1000 ]]; then
    docker run --rm --user 0 -v "$PWD/audio_output:/data" open_speakers-backend:latest \
        chown -R 1000:1000 /data
fi

docker compose up -d
docker compose ps
INSTALL
    chmod +x "$output/install.sh"
fi

echo "Package: $output"
