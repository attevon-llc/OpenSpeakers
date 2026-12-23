#!/bin/bash
# Release check of a BUILT image (standards/08, "Runtime image contents"): it holds only what runs.
# Reading the Dockerfile is not enough: a broad COPY or a requirements file can ship tests and dev tools.
#
# usage: check_image_contents.sh IMAGE
# Fails on tests, requirements*, Dockerfile* or .dockerignore under /app, on /pyproject.toml or /VERSION,
# and on a dev tool in `pip list`. An image without /app or pip (nginx, PostgreSQL) has nothing to list.
# Exit: 0 clean, 1 forbidden content, 2 the image cannot be inspected (never reported as clean).
set -euo pipefail

image="${1:-}"
[[ -n "$image" ]] || {
    echo "usage: check_image_contents.sh IMAGE" >&2
    exit 2
}

# Runs inside the image. One line per thing found: "app NAME", "root NAME" or "pkg NAME==VERSION".
listing="$(
    cat << 'SH'
set -eu
if [ -d /app ]; then names=$(ls -A /app); for name in $names; do echo "app $name"; done; fi
for path in /pyproject.toml /VERSION; do if [ -e "$path" ]; then echo "root ${path##*/}"; fi; done
if command -v pip > /dev/null; then
    packages=$(pip list --format=freeze)
    for package in $packages; do echo "pkg $package"; done
fi
SH
)"

# --pull never: a missing image must not be fetched from a registry and checked in its place.
found="$(docker run --rm --pull never --entrypoint sh "$image" -c "$listing")" || {
    echo "check_image_contents: cannot inspect $image" >&2
    exit 2
}

status=0
while read -r kind name; do
    case "$kind $name" in
        "app tests" | "app requirements"* | "app Dockerfile"* | "app .dockerignore") problem="/app/$name" ;;
        "root "*) problem="/$name" ;;
        "pkg pytest=="* | "pkg pytest-asyncio=="* | "pkg ruff=="* | "pkg mypy=="*) problem="package ${name%%==*}" ;;
        *) continue ;;
    esac
    echo "check_image_contents: $image holds $problem" >&2
    status=1
done <<< "$found"
exit "$status"
