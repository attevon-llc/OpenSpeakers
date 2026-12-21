#!/usr/bin/env bash
# Regenerate backend/requirements-worker-*.lock from the matching .txt files (resolve only, installs
# nothing). The images install the locks with --no-deps, so a lock is the whole environment.
#
# ML packages resolve as of ML_CUTOFF, the last date the app was known to work. The app layer is newer;
# its packages are exempted below. torch comes from the base image and is never in a lock.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../backend"

ML_CUTOFF=2026-04-29
APP_CUTOFF=2026-12-20
APP_PACKAGES=(alembic annotated-types billiard celery greenlet kombu
    mako nvidia-ml-py psycopg psycopg-binary pydantic pydantic-core pydantic-settings python-dotenv
    redis sqlalchemy typing-extensions typing-inspection vine
    amqp packaging tzdata click-repl click-didyoumean click-plugins)

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# Gradio is a demo-UI dependency of several model packages; inference does not import it.
printf 'gradio\ngradio-client\n' > "$tmp/excludes"

exempt=()
for package in "${APP_PACKAGES[@]}"; do
    exempt+=(--exclude-newer-package "$package=$APP_CUTOFF")
done

for input in requirements-worker-*.txt; do
    name="${input#requirements-worker-}"
    name="${name%.txt}"
    # torchcodec 0.10 is the build for torch 2.10; setuptools 81 dropped pkg_resources, which
    # resemble-perth and openai-whisper still import.
    printf 'torch==2.10.0\ntorchaudio==2.10.0\ntorchcodec==0.10.0\nsetuptools<81\n' > "$tmp/overrides"
    case "$name" in
        # parler-tts pins 4.46.1 and chatterbox 4.46.3; both run on 4.46.3. chatterbox 0.1.6 caps
        # numpy below 1.26, the first line with Python 3.12 wheels.
        f5) printf 'transformers==4.46.3\nnumpy==1.26.4\n' >> "$tmp/overrides" ;;
        # descript-audiotools caps protobuf below 3.20; fish-speech upstream overrides it the same way.
        fish | dia) printf 'protobuf>=4.25,<6\n' >> "$tmp/overrides" ;;
    esac
    echo "== $name"
    uv pip compile "$input" \
        --python-version 3.12 --python-platform x86_64-manylinux_2_36 \
        --exclude-newer "$ML_CUTOFF" "${exempt[@]}" \
        --overrides "$tmp/overrides" --excludes "$tmp/excludes" \
        --no-emit-package torch --no-emit-package torchaudio \
        --custom-compile-command scripts/lock-worker-requirements.sh \
        --no-annotate --output-file "requirements-worker-$name.lock" --quiet
done
