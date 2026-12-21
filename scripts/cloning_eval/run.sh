#!/bin/bash
# Full cloning evaluation: generation through the running API, scoring on CPU in its own venv.
# Arguments go to run.py (for example --models f5-tts, or --score-only). Output lands in the main
# checkout's .claude/work/clone-eval/.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
main_checkout="$(dirname "$(git -C "$repo" rev-parse --path-format=absolute --git-common-dir)")"
work="${CLONE_EVAL_DIR:-$main_checkout/.claude/work/clone-eval}"
venv="$work/venv"

mkdir -p "$work/cache"
if [[ ! -x "$venv/bin/python" ]]; then
    python3 -m venv "$venv"
fi
if ! cmp -s "$here/requirements.txt" "$venv/requirements.installed"; then
    "$venv/bin/pip" install --quiet -r "$here/requirements.txt"
    cp "$here/requirements.txt" "$venv/requirements.installed"
fi

# The local pyannote checkpoint, when this machine has it; otherwise the Hub id is downloaded.
if [[ -z "${PYANNOTE_EMBEDDING:-}" ]]; then
    hub="$HOME/.cache/huggingface/hub/models--pyannote--wespeaker-voxceleb-resnet34-LM"
    for checkpoint in "$hub"/snapshots/*/pytorch_model.bin; do
        if [[ -f "$checkpoint" ]]; then
            export PYANNOTE_EMBEDDING="$checkpoint"
        fi
    done
fi

export CUDA_VISIBLE_DEVICES="" PYANNOTE_METRICS_ENABLED=0 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$repo/backend:$repo/scripts" AUDIO_OUTPUT_DIR="$work/cache" HF_HOME="$work/cache/hf"
# Away from any .env, which app.core.config would otherwise read.
cd "$work"
exec "$venv/bin/python" "$here/run.py" --work "$work" "$@"
