#!/usr/bin/env bash
# Regenerate the backend locks from their .txt files (resolve only, installs nothing):
# requirements.lock (the API image) and requirements-worker-*.lock. The images install the locks with
# --no-deps, so a lock is the whole environment. torch comes from the base image and is never in a lock.
#
# Every lock takes the newest releases up to CUTOFF, held back only by the constraints below. Orpheus is
# the exception: its in-process vLLM is old, so its whole environment stays as of that vLLM.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../backend"

CUTOFF=2026-12-20
# vllm 0.19.1 is the last release for torch 2.10 (0.20.0 requires torch 2.11 and CUDA 13:
# https://github.com/vllm-project/vllm/releases/tag/v0.20.0).
VLLM_ERA=2026-04-29
# The app layer (requirements-worker.txt) is current in the Orpheus lock too.
APP_PACKAGES=(alembic annotated-types billiard celery greenlet kombu
    mako nvidia-ml-py pgvector psycopg psycopg-binary pydantic pydantic-core pydantic-settings python-dotenv
    redis sqlalchemy typing-extensions typing-inspection vine
    amqp packaging tzdata click-repl click-didyoumean click-plugins)
# Also newer than the Orpheus era: packages with fixes for published vulnerabilities (yarl because the
# fixed aiohttp requires it). What vLLM still holds back is in scripts/release/trivy-allowlist.txt.
SECURITY_PACKAGES=(aiohttp anyio certifi cryptography dnspython fastapi filelock fsspec idna mcp multidict
    opentelemetry-api pillow pyjwt python-multipart starlette transformers urllib3 yarl)

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# Gradio is a demo-UI dependency of several model packages, and pre-commit a dev tool that s3tokenizer
# (chatterbox-tts) declares as a dependency; inference imports neither.
printf 'gradio\ngradio-client\npre-commit\n' > "$tmp/excludes"

exempt=()
for package in "${APP_PACKAGES[@]}" "${SECURITY_PACKAGES[@]}"; do
    exempt+=(--exclude-newer-package "$package=$CUTOFF")
done

for input in requirements.txt requirements-worker-*.txt; do
    name="${input#requirements-worker-}"
    name="${name%.txt}"
    [[ "$input" == requirements.txt ]] && name=api
    # torchcodec 0.10 is the build for torch 2.10; setuptools 81 dropped pkg_resources, which
    # resemble-perth and openai-whisper still import.
    printf 'torch==2.10.0\ntorchaudio==2.10.0\ntorchcodec==0.10.0\nsetuptools<81\n' > "$tmp/overrides"
    # librosa 1.0 and huggingface-hub 2.0 are new major lines that the model packages predate.
    printf 'librosa<1\nhuggingface-hub<2\n' > "$tmp/constraints"
    age=(--exclude-newer "$CUTOFF")
    case "$name" in
        # faster-whisper 1.2.1 cannot decode audio with PyAV 19
        # (https://github.com/SYSTRAN/faster-whisper/issues/1738); 18 fixes a resampler leak (#1761).
        asr) printf 'av>=18,<19\n' >> "$tmp/constraints" ;;
        # parler-tts pins transformers 4.46.1 and chatterbox-tts 0.1.6 pins 4.46.3; both run on 4.46.3.
        # chatterbox-tts 0.1.7 needs transformers 5.2.0, which parler-tts cannot use. 0.1.6 caps numpy
        # below 1.26, the first line with Python 3.12 wheels.
        f5)
            printf 'transformers==4.46.3\nnumpy>=2,<2.5\n' >> "$tmp/overrides"
            # Parler pulls descript-audiotools, whose protobuf cap (<5) would hold wandb (imported by
            # f5-tts) at 0.28, whose bundled Go service carries fixed CVEs. Overridden as for fish.
            printf 'protobuf>=6.33.6,<7\n' >> "$tmp/overrides"
            # CosyVoice's text frontend predates the wetext 0.2 line.
            printf 'wetext<0.2\n' >> "$tmp/constraints"
            ;;
        # descript-audiotools caps protobuf below 3.20; fish-speech upstream overrides it the same way.
        fish | dia) printf 'protobuf>=6.33.6,<7\n' >> "$tmp/overrides" ;;
        orpheus) age=(--exclude-newer "$VLLM_ERA" "${exempt[@]}") ;;
    esac
    echo "== $name"
    uv pip compile "$input" --upgrade \
        --python-version 3.12 --python-platform x86_64-manylinux_2_36 \
        "${age[@]}" \
        --overrides "$tmp/overrides" --constraints "$tmp/constraints" --excludes "$tmp/excludes" \
        --no-emit-package torch --no-emit-package torchaudio \
        --custom-compile-command scripts/lock-worker-requirements.sh \
        --no-annotate --output-file "${input%.txt}.lock" --quiet
done
