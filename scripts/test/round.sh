#!/bin/bash
# Release round: every test tier of scripts/guards/tiers.toml, the image gate and a fresh install, on one
# pinned commit. It never tags or pushes. Skeleton: the release-round skill of the claude-setup kit, as
# OpenAudio's scripts/test/round.sh.
#
# usage: scripts/test/round.sh [--preflight] [--only t1,t2] [--expect-head SHA] [--out DIR]
#   --preflight        check tools, disk and the tree, run no tier
#   --only LIST        run only these tiers (a fix round reruns only the tiers the fixes touched)
#   --expect-head SHA  pin the commit: fail unless HEAD is SHA and the tree is clean
#   --out DIR          results: status.tsv (one row per tier) and verdict.txt (names the commit)
#
# Environment: MODEL_STORE_DIR (an existing model store; nothing downloads) and GPU_DEVICE_ID (a free card,
# also ALLOWED_GPUS) for the stack, smoke and fresh tiers; COMPOSE_FILE as the running instance uses it.
# The stack tier restarts the running instance on the images the images tier built; integration and smoke
# run against it. The images tier tags each image with the commit; a tier that runs images (stack,
# integration, smoke, fresh) is `blocked`, not run, unless every image was built from this commit. A red
# image scan alone blocks nothing. A red tier is never retried into green. Exit 0 only when every tier
# asked for ran and passed.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 2

PY=".venv/bin/python"
UNIT="cd backend && POSTGRES_HOST=db.invalid REDIS_HOST=redis.invalid SKIP_KOKORO_TESTS=1 ../$PY -m pytest tests -m 'not integration and not db' -q -p no:cacheprovider"
DEV="COMPOSE_FILE=\${COMPOSE_FILE:-docker-compose.yml:docker-compose.gpu.yml}:docker-compose.override.yml docker compose run --rm --no-deps -T --build"

# Tier name -> command. Keep the names in step with scripts/guards/tiers.toml.
declare -A TIER_CMD=(
    [precommit]=".venv/bin/pre-commit run --all-files && .venv/bin/pre-commit run --all-files --hook-stage pre-push"
    [unit]="$UNIT"
    [cloning - eval]="PYTHONPATH=scripts:scripts/cloning_eval $PY -m pytest scripts/cloning_eval -q -p no:cacheprovider"
    [frontend]="cd frontend && npm ci && npm run check && npm run lint && npm test && npm run build"
    [docs]="cd docs-site && npm ci && npm run typecheck && npm run build"
    [images]="build_images"
    [db]="db_tier"
    [stack]="start_stack"
    [integration]="$DEV backend python -m pytest tests -m integration -q -p no:cacheprovider"
    [smoke]="$PY scripts/test_all_models.py && $PY scripts/test_all_models.py --cloning"
    [fresh]="scripts/test/fresh_install.sh"
)
ORDER=(precommit unit cloning-eval frontend docs images db stack integration smoke fresh)
NEEDS_IMAGES=(stack integration smoke fresh)
REQUIRED_TOOLS=(git bash docker npm trivy curl)
MIN_FREE_GB=60
TIER_TIMEOUT="${TIER_TIMEOUT:-5400}"

only="" expect="" out="" preflight=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --preflight)
            preflight=1
            shift
            ;;
        --only)
            only="$2"
            shift 2
            ;;
        --expect-head)
            expect="$2"
            shift 2
            ;;
        --out)
            out="$2"
            shift 2
            ;;
        *)
            echo "unknown option: $1" >&2
            exit 2
            ;;
    esac
done

head="$(git rev-parse HEAD)" || exit 2
fail=0

# The images docker compose builds (open_speakers-<name>:latest) and scripts/docker_push.sh pushes.
export IMAGES="postgres frontend backend worker worker-asr worker-fish worker-qwen3 worker-f5 worker-dia worker-orpheus"
# The tag of an image built from this tree; a changed tree is not the commit.
ROUND_TAG="$(sed 's/^v//' VERSION)-g${head:0:12}"
[[ -z "$(git status --porcelain)" ]] || ROUND_TAG+="-dirty"
export ROUND_TAG

# Build every image as a release does, tag each with the commit, then gate each: contents, then Trivy.
# The tag is set before the gates, so an image carrying ROUND_TAG was built from this commit whether or
# not its gates passed.
build_images() {
    local name rc=0
    COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml OS_PACKAGES_REFRESH="$(date +%F)" \
        docker compose build || return 1
    for name in $IMAGES; do
        docker tag "open_speakers-$name:latest" "open_speakers-$name:$ROUND_TAG" || rc=1
    done
    for name in $IMAGES; do
        scripts/release/check_image_contents.sh "open_speakers-$name:latest" || rc=1
        scripts/release/trivy_gate.sh --ignore-unfixed image "open_speakers-$name:latest" || rc=1
    done
    scripts/release/trivy_gate.sh fs . || rc=1
    scripts/release/trivy_gate.sh config . || rc=1
    return "$rc"
}
export -f build_images

# Migrations, the image's extensions and the query plans on an empty server of the stack's own image.
db_tier() {
    local name="osround-db-$$" port rc
    docker run -d --name "$name" -p 127.0.0.1::5432 --shm-size 256m -e POSTGRES_DB=openspeakers \
        -e POSTGRES_USER=openspeakers -e POSTGRES_PASSWORD=openspeakers open_speakers-postgres:latest \
        > /dev/null || return 1
    port="$(docker port "$name" 5432/tcp | head -1 | sed 's/.*://')"
    timeout 60 bash -c "until docker exec $name pg_isready -q -h 127.0.0.1 -U openspeakers -d openspeakers; do sleep 1; done"
    (cd backend && POSTGRES_HOST=127.0.0.1 POSTGRES_PORT="$port" POSTGRES_USER=openspeakers \
        POSTGRES_PASSWORD=openspeakers REDIS_HOST=redis.invalid \
        "../$PY" -m pytest tests -m db -q -p no:cacheprovider)
    rc=$?
    docker rm -f "$name" > /dev/null
    return "$rc"
}
export -f db_tier
export PY

# The running instance on this commit's images, then its health.
start_stack() {
    : "${MODEL_STORE_DIR:?set MODEL_STORE_DIR to the model store}"
    docker compose up -d --no-build --remove-orphans || return 1
    timeout 300 bash -c 'until [[ -z "$(docker compose ps --format "{{.Status}}" | grep -E "starting|unhealthy")" ]]; do sleep 5; done' \
        || return 1
    curl -fsS --max-time 10 "http://localhost:${BACKEND_PORT:-8080}/health" > /dev/null
}
export -f start_stack

image_id() { docker image inspect --format '{{.Id}}' "$1" 2> /dev/null; }

# The images the stack would run that were not built from this commit; nothing when all were.
stale_images() {
    local name built stale=()
    for name in $IMAGES; do
        built="$(image_id "open_speakers-$name:$ROUND_TAG")"
        [[ -n "$built" && "$(image_id "open_speakers-$name:latest")" == "$built" ]] \
            || stale+=("open_speakers-$name")
    done
    echo "${stale[*]}"
}

check_preflight() {
    for tool in "${REQUIRED_TOOLS[@]}"; do
        command -v "$tool" > /dev/null || {
            echo "preflight: missing tool $tool" >&2
            fail=1
        }
    done
    [[ -x "$PY" && -x .venv/bin/pre-commit ]] || {
        echo "preflight: no .venv with pre-commit (see docs-site developer-guide/setup.md)" >&2
        fail=1
    }
    local free
    free="$(df -BG --output=avail . | tail -1 | tr -dc '0-9')"
    [[ "$free" -ge "$MIN_FREE_GB" ]] || {
        echo "preflight: only ${free} GB free (need $MIN_FREE_GB)" >&2
        fail=1
    }
    if [[ -n "$expect" ]]; then
        [[ "$head" == "$expect"* ]] || {
            echo "preflight: HEAD is $head, expected $expect" >&2
            fail=1
        }
        [[ -z "$(git status --porcelain)" ]] || {
            echo "preflight: the tree is not clean" >&2
            fail=1
        }
    fi
    if command -v gh > /dev/null; then
        gh auth status --active > /dev/null 2>&1 || echo "preflight: warning, no active gh account" >&2
    fi
    return "$fail"
}

wanted=("${ORDER[@]}")
[[ -n "$only" ]] && IFS=',' read -r -a wanted <<< "$only"
for tier in "${wanted[@]}"; do
    [[ -n "${TIER_CMD[$tier]+x}" ]] || {
        echo "unknown tier: $tier (one of ${ORDER[*]})" >&2
        exit 2
    }
done
check_preflight || exit 2
if [[ "$preflight" -eq 1 ]]; then
    echo "preflight ok at $head"
    exit 0
fi

out="${out:-.claude/tmp/round-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$out"
printf 'tier\tstatus\tseconds\tlog\n' > "$out/status.tsv"

record() { # tier status seconds
    printf '%s\t%s\t%d\t%s\n' "$1" "$2" "$3" "$out/$1.log" >> "$out/status.tsv"
}

ran=() skipped=() red=() blocked=()
for tier in "${ORDER[@]}"; do
    if [[ ! " ${wanted[*]} " =~ \ ${tier}\  ]]; then
        skipped+=("$tier")
        continue
    fi
    if [[ " ${NEEDS_IMAGES[*]} " =~ \ ${tier}\  ]]; then
        unbuilt="$(stale_images)"
        if [[ -n "$unbuilt" ]]; then
            echo "blocked: not built from $head: $unbuilt (run the images tier)" > "$out/$tier.log"
            record "$tier" blocked 0
            blocked+=("$tier")
            continue
        fi
    fi
    start=$SECONDS
    timeout "$TIER_TIMEOUT" bash -c "${TIER_CMD[$tier]}" > "$out/$tier.log" 2>&1
    rc=$?
    status=pass
    if [[ $rc -ne 0 ]]; then
        status=FAIL
        red+=("$tier")
    fi
    record "$tier" "$status" "$((SECONDS - start))"
    ran+=("$tier")
done

{
    echo "commit: $head"
    echo "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "tiers run: ${ran[*]:-none}"
    echo "tiers not run: ${skipped[*]:-none}"
    if [[ ${#red[@]} -eq 0 && ${#blocked[@]} -eq 0 ]]; then
        if [[ ${#skipped[@]} -eq 0 ]]; then
            echo "verdict: PASS"
        else
            echo "verdict: PASS (partial)"
        fi
    else
        echo "verdict: FAIL (${red[*]:-none red}${blocked[*]:+; blocked: ${blocked[*]}})"
    fi
} > "$out/verdict.txt"
cat "$out/verdict.txt"
[[ ${#red[@]} -eq 0 && ${#blocked[@]} -eq 0 ]]
