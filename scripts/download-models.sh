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
#                Optional (only when named): chatterbox-turbo, chatterbox-multilingual,
#                qwen3-tts-0.6b, qwen3-voice-design, vibevoice-7b, f5-tts-{fr,de,es,it,ru,ja},
#                orpheus-3b-{fr,de,es-it,zh,ko,hi} (gated)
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
whisper="${whisper:-small}"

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

f5_language() { # repo, checkpoint, vocabulary
    cached "$@"
    cached charactr/vocos-mel-24khz
}

orpheus_language() { # language part of the repository name
    cached "canopylabs/3b-$1-ft-research_release" --exclude optimizer.bin \
        --exclude pytorch_model_fsdp.bin --exclude 'rng_state_*' --exclude scheduler.pt \
        --exclude training_args.bin
    cached hubertsiuzdak/snac_24khz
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
        chatterbox-turbo) local_dir ResembleAI/chatterbox-turbo tts-candidates/chatterbox-turbo ;;
        chatterbox-multilingual)
            cached ResembleAI/chatterbox t3_mtl23ls_v2.safetensors s3gen.pt ve.pt conds.pt \
                grapheme_mtl_merged_expanded_v1.json Cangjie5_TC.json
            ;;
        qwen3-tts-0.6b)
            local_dir Qwen/Qwen3-TTS-12Hz-0.6B-Base tts-candidates/Qwen3-TTS-12Hz-0.6B-Base
            ;;
        qwen3-voice-design)
            local_dir Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign tts-candidates/Qwen3-TTS-12Hz-1.7B-VoiceDesign
            ;;
        vibevoice-7b)
            vibevoice_code_clone
            local_dir vibevoice/VibeVoice-7B vibevoice/VibeVoice-Large
            cached Qwen/Qwen2.5-7B --include '*.json' --include '*.txt'
            ;;
        f5-tts-fr) f5_language RASPIAUDIO/F5-French-MixedSpeakers-reduced model_last_reduced.pt vocab.txt ;;
        f5-tts-de) f5_language hvoss-techfak/F5-TTS-German model_f5tts_german.pt vocab.txt ;;
        f5-tts-es) f5_language jpgallegoar/F5-Spanish model_1250000.safetensors vocab.txt ;;
        f5-tts-it) f5_language alien79/F5-TTS-italian model_159600.safetensors vocab.txt ;;
        f5-tts-ru) f5_language hotstone228/F5-TTS-Russian model_last.safetensors vocab.txt ;;
        f5-tts-ja)
            f5_language Jmica/F5TTS JA_21999120/model_21999120.pt JA_21999120/vocab_japanese.txt
            ;;
        orpheus-3b-es-it) orpheus_language es_it ;;
        orpheus-3b-fr | orpheus-3b-de | orpheus-3b-zh | orpheus-3b-ko | orpheus-3b-hi)
            orpheus_language "${1##*-}"
            ;;
        *)
            echo "Unknown model id: $1" >&2; return 1
            ;;
    esac
}

echo "Model store: $store"
# Every folder compose mounts, created as this user: Docker would make a missing one root-owned.
run mkdir -p "$store"/open_speakers/{huggingface,torch,dac} "$store"/{fish-speech,vibevoice} "$audio" \
    "$vibevoice_code"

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
