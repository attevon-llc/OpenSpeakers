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

# shellcheck source=scripts/lib/env.sh
. "$REPO_DIR/scripts/lib/env.sh"

store="$(setting MODEL_STORE_DIR ./model_store)"
vibevoice="$(setting VIBEVOICE_REPO_PATH ./vibevoice-repo)"

run mkdir -p "$output/images" "$output/configs" "$output/scripts/lib" "$output/audio_output" \
    "$output/model_store"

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

# The store folders the containers load: open_speakers/ (the app's own Hugging Face and torch caches
# and Dia's codec) and the first two parts of every `requires` glob in the model registry.
registered_folders() {
    echo open_speakers
    awk '
        /^    requires:/ { inside = 1; next }
        inside && /^      - / {
            sub(/^      - /, "")
            gsub(/"/, "")
            split($0, part, "/")
            if (part[1] != "open_speakers") print part[1] "/" part[2]
            next
        }
        { inside = 0 }
    ' configs/models.yaml | sort -u
}

if [[ "$copy_models" == true ]]; then
    # Only what the registry names: the store may hold many other models.
    registered="$(registered_folders)"
    mapfile -t folders <<< "$registered"
    for dir in "$store"/*/*/; do
        [[ -d "$dir" ]] || continue
        path="${dir#"$store"/}"
        path="${path%/}"
        if [[ "$path" != open_speakers/* ]] && ! grep -qxF "$path" <<< "$registered"; then
            echo "No registered model uses it, left out: $path" >&2
        fi
    done
    paths=()
    for path in "${folders[@]}"; do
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
# install.sh reads .env with it.
run cp scripts/lib/env.sh "$output/scripts/lib/"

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

# /v1, the OpenAI-compatible API, is open to anyone who reaches the port while API_TOKEN is empty.
# A value already set is never replaced.
# shellcheck source=/dev/null
. ./scripts/lib/env.sh
if [[ -z "$(env_file_value API_TOKEN)" ]]; then
    token="$(openssl rand -hex 32 2> /dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
    if grep -q '^API_TOKEN=' .env; then
        sed -i "s|^API_TOKEN=.*|API_TOKEN=${token}|" .env
    else
        printf '\nAPI_TOKEN=%s\n' "$token" >> .env
    fi
    echo "API_TOKEN generated: /v1 now requires it."
fi

mkdir -p audio_output
# The containers run as uid 1000 and write here.
if [[ "$(id -u)" != 1000 ]]; then
    docker run --rm --user 0 -v "$PWD/audio_output:/data" open_speakers-backend:latest \
        chown -R 1000:1000 /data
fi

docker compose up -d
docker compose ps
echo "Open WebUI and other /v1 clients need the API_TOKEN line of $PWD/.env as their API key."
INSTALL
    chmod +x "$output/install.sh"
fi

echo "Package: $output"
