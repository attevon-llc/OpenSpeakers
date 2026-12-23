#!/bin/bash
# Release check of a BUILT image (standards/08, "Runtime image contents"): it holds only what runs.
# Reading the Dockerfile is not enough: a broad COPY, a git checkout or a requirements file can ship
# tests and dev tools.
#
# usage: check_image_contents.sh IMAGE
# Fails on, anywhere in the image's filesystem:
#   - requirements*.txt, openapi.json, .env and .env.*, .git, node_modules
#   - *.lock, except under /etc and inside installed packages (site-packages, dist-packages)
#   - pyproject.toml, except inside installed packages and under /usr
#   - a tests/ or docs/ folder, except inside installed packages and under /usr/share/doc
#   - requirements*, tests, Dockerfile* or .dockerignore under /app, and /VERSION
#   - a dev tool in `pip list`
#   - a root USER (empty, root or 0)
# Exit: 0 clean, 1 forbidden content, 2 the image cannot be inspected (never reported as clean).
set -euo pipefail

image="${1:-}"
[[ -n "$image" ]] || {
    echo "usage: check_image_contents.sh IMAGE" >&2
    exit 2
}

cannot_inspect() {
    echo "check_image_contents: cannot inspect $image" >&2
    exit 2
}

user="$(docker image inspect --format '{{.Config.User}}' "$image")" || cannot_inspect

# Runs inside the image. A "@section" line, then what `find` or `pip` prints for it.
listing="$(
    cat << 'SH'
set -eu
cd /
echo @folders
find . -xdev -type d \( -name tests -o -name docs \)
echo @names
find . -xdev \( -name .git -o -name node_modules -o -name .env -o -name '.env.*' \
    -o -name 'requirements*' -o -name '*.lock' -o -name pyproject.toml -o -name openapi.json \
    -o -name 'Dockerfile*' -o -name .dockerignore -o -name VERSION -o -path ./app/tests \)
echo @packages
if command -v pip > /dev/null; then pip list --no-cache-dir --disable-pip-version-check --format=freeze; fi
SH
)"

# --pull never: a missing image must not be fetched from a registry and checked in its place.
# --user 0: a folder the image's own user cannot read would otherwise go unchecked.
found="$(docker run --rm --pull never --network none --user 0 --entrypoint sh "$image" -c "$listing")" \
    || cannot_inspect

status=0
fail() {
    echo "check_image_contents: $image holds $1" >&2
    status=1
}

installed_package() { [[ "$1" == */site-packages/* || "$1" == */dist-packages/* ]]; }

# $1: a path without its leading "./".
check_folder() {
    installed_package "$1" || [[ "$1" == usr/share/doc/* ]] || fail "/$1"
}

check_name() {
    local path="$1" name="${1##*/}"
    case "$path" in
        app/tests | app/requirements* | app/Dockerfile* | app/.dockerignore | VERSION) fail "/$path" ;;
        *)
            case "$name" in
                .git | node_modules | .env | .env.* | openapi.json | requirements*.txt) fail "/$path" ;;
                *.lock) installed_package "$path" || [[ "$path" == etc/* ]] || fail "/$path" ;;
                pyproject.toml) installed_package "$path" || [[ "$path" == usr/* ]] || fail "/$path" ;;
            esac
            ;;
    esac
}

check_package() {
    case "${1%%==*}" in
        pytest | pytest-asyncio | ruff | mypy | pre-commit | pre_commit | black | flake8 | pylint | isort | pyright)
            fail "package ${1%%==*}"
            ;;
    esac
}

section=""
while IFS= read -r line; do
    case "$line" in
        @*) section="$line" ;;
        "") ;;
        *)
            case "$section" in
                @folders) check_folder "${line#./}" ;;
                @names) check_name "${line#./}" ;;
                @packages) check_package "$line" ;;
            esac
            ;;
    esac
done <<< "$found"

case "${user%%:*}" in
    "" | root | 0) fail "a root USER" ;;
esac
exit "$status"
