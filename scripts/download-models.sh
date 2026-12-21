#!/usr/bin/env bash
# The only downloader: fills MODEL_STORE_DIR, which every container mounts read-only at /models and
# reads with HF_HUB_OFFLINE=1. Also clones the VibeVoice code and creates audio_output/.
#
# Usage:
#   ./scripts/download-models.sh [--models <ids>] [--store-dir <dir>] [--dry-run]
#
#   --models     comma-separated model ids (default: all): kokoro, vibevoice, vibevoice-1.5b,
#                fish-speech-s2, qwen3-tts, f5-tts, chatterbox, cosyvoice-2, parler-tts, orpheus-3b,
#                dia-1b, asr (reference transcription), scoring (speaker similarity)
#   --store-dir  default: $MODEL_STORE_DIR, then MODEL_STORE_DIR in .env, then ./model_store
#
# Needs the Hugging Face `hf` command, or `uvx` to run it. HF_TOKEN is read from the environment
# (required for orpheus-3b, which is gated).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# VibeVoice is not on PyPI and Microsoft removed the TTS code; this is the public community fork.
VIBEVOICE_GIT=https://github.com/vibevoice-community/VibeVoice.git
VIBEVOICE_COMMIT=7ee64ab809760e08344ef7eca3ce056553152198
DAC_URL=https://github.com/descriptinc/descript-audio-codec/releases/download/0.0.1/weights.pth
ALL_MODELS=kokoro,vibevoice,vibevoice-1.5b,fish-speech-s2,qwen3-tts,f5-tts,chatterbox,cosyvoice-2,parler-tts,orpheus-3b,dia-1b,asr,scoring

setting() { # name: the environment, else the last assignment in .env
    local value="${!1:-}"
    if [[ -z "$value" && -f "$REPO_DIR/.env" ]]; then
        value="$(sed -n "s/^$1=//p" "$REPO_DIR/.env" | tail -1)"
    fi
    printf '%s' "$value"
}

from_repo() { # path: relative paths are relative to the repository, as in compose
    case "$1" in
        /*) printf '%s' "$1" ;;
        *) printf '%s/%s' "$REPO_DIR" "${1#./}" ;;
    esac
}

models="$ALL_MODELS"
store=""
dry_run=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --models)
            models="$2"; shift 2
            ;;
        --store-dir)
            store="$2"; shift 2
            ;;
        --dry-run)
            dry_run=true; shift
            ;;
        -h | --help)
            sed -n '2,/^set -/{ /^set -/d; s/^# \{0,1\}//; p }' "$0"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2; exit 1
            ;;
    esac
done

[[ -n "$store" ]] || store="$(setting MODEL_STORE_DIR)"
store="$(from_repo "${store:-model_store}")"
vibevoice_code="$(setting VIBEVOICE_REPO_PATH)"
vibevoice_code="$(from_repo "${vibevoice_code:-vibevoice-repo}")"
audio="$(setting AUDIO_OUTPUT_DIR)"
audio="$(from_repo "${audio:-audio_output}")"
whisper="$(setting WHISPER_MODEL)"
whisper="${whisper:-large-v3-turbo}"

if command -v hf > /dev/null; then
    HF=(hf)
elif command -v uvx > /dev/null; then
    HF=(uvx --from 'huggingface_hub>=1,<2' hf)
elif [[ "$dry_run" == true ]]; then
    HF=(hf)
else
    echo "Install the Hugging Face CLI (pipx install huggingface_hub) or uv." >&2
    exit 1
fi

run() {
    if [[ "$dry_run" == true ]]; then
        echo "[dry-run] $*"
    else
        "$@"
    fi
}

# Into the shared Hugging Face cache.
cached() { run env HF_HOME="$store/open_speakers/huggingface" "${HF[@]}" download "$@"; }
# Into a plain directory that a model-path setting points at.
local_dir() { # repo, directory under the store
    run "${HF[@]}" download "$1" --local-dir "$store/$2"
}

vibevoice_code_clone() {
    if [[ -e "$vibevoice_code/vibevoice" ]]; then
        return
    fi
    run git clone --quiet "$VIBEVOICE_GIT" "$vibevoice_code"
    run git -C "$vibevoice_code" checkout --quiet "$VIBEVOICE_COMMIT"
}

download() {
    case "$1" in
        kokoro) cached hexgrad/Kokoro-82M ;;
        vibevoice)
            vibevoice_code_clone
            local_dir microsoft/VibeVoice-Realtime-0.5B vibevoice/VibeVoice-Realtime-0.5B
            cached Qwen/Qwen2.5-0.5B --include '*.json' --include '*.txt'
            ;;
        vibevoice-1.5b)
            vibevoice_code_clone
            local_dir microsoft/VibeVoice-1.5B vibevoice/VibeVoice-1.5B
            cached Qwen/Qwen2.5-1.5B --include '*.json' --include '*.txt'
            ;;
        fish-speech-s2) local_dir fishaudio/s2-pro fish-speech/s2-pro ;;
        qwen3-tts)
            cached Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice
            cached Qwen/Qwen3-TTS-12Hz-1.7B-Base
            ;;
        f5-tts)
            cached SWivid/F5-TTS
            cached charactr/vocos-mel-24khz
            ;;
        chatterbox) cached ResembleAI/chatterbox ;;
        cosyvoice-2) cached FunAudioLLM/CosyVoice2-0.5B ;;
        parler-tts) cached parler-tts/parler-tts-mini-v1 ;;
        orpheus-3b)
            # The repo also holds about 40 GB of training state that inference never reads.
            cached canopylabs/orpheus-3b-0.1-ft --exclude optimizer.bin --exclude pytorch_model_fsdp.bin \
                --exclude 'rng_state_*' --exclude scheduler.pt --exclude training_args.bin
            cached hubertsiuzdak/snac_24khz
            ;;
        dia-1b)
            cached nari-labs/Dia-1.6B-0626
            local dac="$store/open_speakers/dac/weights_44khz_8kbps_0.0.1.pth"
            if [[ ! -s "$dac" ]]; then
                run curl -fL --retry 3 -o "$dac" "$DAC_URL"
            fi
            ;;
        asr)
            case "$whisper" in
                large-v3-turbo) cached mobiuslabsgmbh/faster-whisper-large-v3-turbo ;;
                *) cached "Systran/faster-whisper-$whisper" ;;
            esac
            ;;
        scoring) cached speechbrain/spkrec-ecapa-voxceleb ;;
        *)
            echo "Unknown model id: $1" >&2; return 1
            ;;
    esac
}

echo "Model store: $store"
run mkdir -p "$store"/open_speakers/{huggingface,torch,dac} "$store"/{fish-speech,vibevoice} "$audio"

failed=()
IFS=',' read -ra selected <<< "$models"
for model in "${selected[@]}"; do
    echo "== $model"
    # A subshell keeps errexit inside one model; `download || ...` would switch it off.
    set +e
    (
        set -e
        download "$model"
    )
    status=$?
    set -e
    [[ $status -eq 0 ]] || failed+=("$model")
done

if [[ ${#failed[@]} -gt 0 ]]; then
    echo "Failed: ${failed[*]}" >&2
    exit 1
fi
