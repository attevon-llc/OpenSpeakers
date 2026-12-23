#!/usr/bin/env bash
#
# Tag and push every OpenSpeakers worker + service image to Docker Hub, the PostgreSQL image
# (docker/postgres: pgvector + VectorChord) included.
#
# Usage:
#   scripts/docker_push.sh                 # push current VERSION + :latest
#   scripts/docker_push.sh 0.3.0           # override version tag
#   HUB_NAMESPACE=otheruser scripts/docker_push.sh 0.3.0
#   SKIP_LATEST=1 scripts/docker_push.sh   # only push the version tag
#   ONLY=backend,frontend scripts/docker_push.sh   # subset push
#
# Defaults pull the version from the repo's VERSION file (e.g. v0.2.0 -> 0.2.0).
# The Docker Hub namespace defaults to `davidamacey` per CLAUDE.md.
#
# The build-only base image (`open_speakers-gpu-base`) is not pushed.
#
# IMPORTANT: this script does NOT build images. Build them first with the date as the package refresh,
# so the frontend and postgres images re-run their OS security upgrade past a warm build cache:
#   OS_PACKAGES_REFRESH=$(date +%F) docker compose -f docker-compose.yml build
# Not with the development overlay, which builds a dev-server frontend under the :dev tag.
# Every image must pass scripts/release/check_image_contents.sh and the Trivy gate (trivy on PATH)
# before anything is pushed.

set -uo pipefail

cd "$(dirname "$0")/.." || exit 1

VERSION="${1:-$(cat VERSION 2> /dev/null | sed 's/^v//' || echo "")}"
HUB="${HUB_NAMESPACE:-davidamacey}"
ONLY="${ONLY:-}"
SKIP_LATEST="${SKIP_LATEST:-0}"

if [[ -z "$VERSION" ]]; then
    echo "ERR: could not determine version. Pass it as the first argument or populate VERSION." >&2
    exit 2
fi

# Mapping: <local-image-name>:<hub-image-name>
# Order is smallest -> largest so progress is visible quickly.
ALL_IMAGES=(
    "open_speakers-postgres:openspeakers-postgres"
    "open_speakers-frontend:openspeakers-frontend"
    "open_speakers-backend:openspeakers-backend"
    "open_speakers-worker-asr:openspeakers-worker-asr"
    "open_speakers-worker-fish:openspeakers-worker-fish"
    "open_speakers-worker-qwen3:openspeakers-worker-qwen3"
    "open_speakers-worker:openspeakers-worker"
    "open_speakers-worker-f5:openspeakers-worker-f5"
    "open_speakers-worker-dia:openspeakers-worker-dia"
    "open_speakers-worker-orpheus:openspeakers-worker-orpheus"
)

# Optional ONLY filter (comma-separated short names that match either side).
filter() {
    local entry="$1"
    if [[ -z "$ONLY" ]]; then return 0; fi
    IFS=',' read -ra wanted <<< "$ONLY"
    for w in "${wanted[@]}"; do
        if [[ "$entry" == *"$w"* ]]; then return 0; fi
    done
    return 1
}

# `docker info`'s "Username:" line is only set by an interactive `docker login`.
# Stored auth tokens in ~/.docker/config.json work for pushes without it, so we
# skip the precheck and let the first push surface a real "denied" error if
# auth is missing.

echo "Docker Hub namespace: $HUB"
echo "Version tag:          $VERSION"
echo "Also tag :latest:     $([[ "$SKIP_LATEST" == "1" ]] && echo no || echo yes)"
echo "Images to push:"
for entry in "${ALL_IMAGES[@]}"; do
    if filter "$entry"; then
        IFS=':' read -r local_name hub_name <<< "$entry"
        src="${local_name}:latest"
        if docker image inspect "$src" > /dev/null 2>&1; then
            size=$(docker image inspect "$src" --format '{{.Size}}' | numfmt --to=iec)
            echo "   ✓ $local_name ($size)"
        else
            echo "   ✗ $local_name (NOT BUILT — will skip)"
        fi
    fi
done
echo

# Nothing is pushed unless every selected image holds only what runs (no tests, no dev tools).
for entry in "${ALL_IMAGES[@]}"; do
    if ! filter "$entry"; then continue; fi
    IFS=':' read -r local_name _ <<< "$entry"
    if docker image inspect "${local_name}:latest" > /dev/null 2>&1 \
        && ! scripts/release/check_image_contents.sh "${local_name}:latest"; then
        echo "ERR: ${local_name}:latest failed the image contents check; nothing was pushed." >&2
        exit 3
    fi
done

# Nor unless each passes the vulnerability gate: no HIGH or CRITICAL finding that a rebuild or a pin
# can fix, apart from the reasoned allowlist (scripts/release/trivy-allowlist.txt).
for entry in "${ALL_IMAGES[@]}"; do
    if ! filter "$entry"; then continue; fi
    IFS=':' read -r local_name _ <<< "$entry"
    if docker image inspect "${local_name}:latest" > /dev/null 2>&1 \
        && ! scripts/release/trivy_gate.sh --ignore-unfixed image "${local_name}:latest"; then
        echo "ERR: ${local_name}:latest failed the vulnerability gate; nothing was pushed." >&2
        exit 4
    fi
done

start_total=$(date +%s)
pushed=0
skipped=0
failed=0

for entry in "${ALL_IMAGES[@]}"; do
    if ! filter "$entry"; then continue; fi
    IFS=':' read -r local_name hub_name <<< "$entry"
    src="${local_name}:latest"
    dst_v="${HUB}/${hub_name}:${VERSION}"
    dst_l="${HUB}/${hub_name}:latest"

    if ! docker image inspect "$src" > /dev/null 2>&1; then
        echo "[skip] $src not built"
        skipped=$((skipped + 1))
        continue
    fi

    echo
    echo "============================================================"
    echo "  $src ($(docker image inspect "$src" --format '{{.Size}}' | numfmt --to=iec))"
    echo "  -> $dst_v"
    [[ "$SKIP_LATEST" != "1" ]] && echo "  -> $dst_l"
    echo "============================================================"
    start=$(date +%s)

    if ! docker tag "$src" "$dst_v"; then
        echo "[fail] tag $src -> $dst_v"
        failed=$((failed + 1))
        continue
    fi
    if [[ "$SKIP_LATEST" != "1" ]] && ! docker tag "$src" "$dst_l"; then
        echo "[fail] tag $src -> $dst_l"
        failed=$((failed + 1))
        continue
    fi

    echo "[$(date +%T)] pushing $dst_v..."
    if ! docker push "$dst_v"; then
        echo "[fail] push $dst_v"
        failed=$((failed + 1))
        continue
    fi

    if [[ "$SKIP_LATEST" != "1" ]]; then
        echo "[$(date +%T)] pushing $dst_l..."
        if ! docker push "$dst_l"; then
            echo "[fail] push $dst_l"
            failed=$((failed + 1))
            continue
        fi
    fi

    end=$(date +%s)
    echo "  done in $((end - start))s"
    pushed=$((pushed + 1))
done

end_total=$(date +%s)
elapsed=$((end_total - start_total))
echo
echo "============================================================"
echo "  pushed:  $pushed"
echo "  skipped: $skipped"
echo "  failed:  $failed"
echo "  elapsed: $((elapsed / 60))m $((elapsed % 60))s"
echo "============================================================"

[[ "$failed" -eq 0 ]] || exit 4
