"""Each model is listed after `download-models.sh` fetched it, and no other model with it.

The script's dry run gives the repositories and folders it fills; REPO_FILES gives what those
repositories hold, as seen in a real store.
"""

from __future__ import annotations

import fnmatch
import subprocess
from pathlib import Path

import pytest

from app.core import registry
from app.core.config import settings
from app.core.registry import get_registry
from tests.checkout import in_checkout
from tests.model_store import touch

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "download-models.sh"

_QWEN3 = ["config.json", "model.safetensors", "speech_tokenizer/model.safetensors"]
_QWEN_TEXT = ["merges.txt", "tokenizer.json", "tokenizer_config.json", "vocab.json"]
_ORPHEUS = [
    "config.json",
    "model-00001-of-00004.safetensors",
    "model.safetensors.index.json",
    "tokenizer.json",
]
_F5 = ["vocab.txt"]
_VIBEVOICE = ["config.json", "model.safetensors.index.json", "preprocessor_config.json"]
REPO_FILES = {
    "hexgrad/Kokoro-82M": ["config.json", "kokoro-v1_0.pth", "voices/af_heart.pt"],
    "microsoft/VibeVoice-Realtime-0.5B": ["config.json", "model.safetensors"],
    "microsoft/VibeVoice-1.5B": _VIBEVOICE,
    "vibevoice/VibeVoice-7B": _VIBEVOICE,
    "Qwen/Qwen2.5-0.5B": [*_QWEN_TEXT, "model.safetensors"],
    "Qwen/Qwen2.5-1.5B": [*_QWEN_TEXT, "model.safetensors"],
    "Qwen/Qwen2.5-7B": [*_QWEN_TEXT, "config.json"],
    "fishaudio/s2-pro": ["codec.pth", "config.json", "model.safetensors.index.json"],
    "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice": _QWEN3,
    "Qwen/Qwen3-TTS-12Hz-1.7B-Base": _QWEN3,
    "Qwen/Qwen3-TTS-12Hz-0.6B-Base": _QWEN3,
    "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign": _QWEN3,
    "SWivid/F5-TTS": ["F5TTS_v1_Base/model_1250000.safetensors", "F5TTS_v1_Base/vocab.txt"],
    "charactr/vocos-mel-24khz": ["config.yaml", "pytorch_model.bin"],
    "ResembleAI/chatterbox": [
        "Cangjie5_TC.json",
        "conds.pt",
        "grapheme_mtl_merged_expanded_v1.json",
        "s3gen.pt",
        "s3gen.safetensors",
        "t3_cfg.safetensors",
        "t3_mtl23ls_v2.safetensors",
        "tokenizer.json",
        "ve.pt",
        "ve.safetensors",
    ],
    "ResembleAI/chatterbox-turbo": ["s3gen_meanflow.safetensors", "t3_turbo_v1.safetensors"],
    "FunAudioLLM/CosyVoice2-0.5B": ["cosyvoice2.yaml", "flow.pt", "hift.pt", "llm.pt"],
    "parler-tts/parler-tts-mini-v1": ["config.json", "model.safetensors", "tokenizer.json"],
    "canopylabs/orpheus-3b-0.1-ft": _ORPHEUS,
    **{
        f"canopylabs/3b-{language}-ft-research_release": _ORPHEUS
        for language in ("fr", "de", "es_it", "zh", "ko", "hi")
    },
    "hubertsiuzdak/snac_24khz": ["config.json", "pytorch_model.bin"],
    "nari-labs/Dia-1.6B-0626": ["config.json", "pytorch_model.bin"],
    "RASPIAUDIO/F5-French-MixedSpeakers-reduced": [*_F5, "model_last_reduced.pt"],
    "hvoss-techfak/F5-TTS-German": [*_F5, "model_f5tts_german.pt"],
    "jpgallegoar/F5-Spanish": [*_F5, "model_1250000.safetensors"],
    "alien79/F5-TTS-italian": [*_F5, "model_159600.safetensors"],
    "hotstone228/F5-TTS-Russian": [*_F5, "model_last.safetensors"],
    "Jmica/F5TTS": ["JA_21999120/model_21999120.pt", "JA_21999120/vocab_japanese.txt"],
}
# The full Chatterbox repository also holds the multilingual weights.
ALSO_LISTED = {"chatterbox": {"chatterbox-multilingual"}}


def _download(model_id: str, store: Path) -> None:
    """Create the files the script would, from the commands its dry run prints."""
    output = subprocess.run(
        [
            "bash",
            str(in_checkout(SCRIPT)),
            "--dry-run",
            "--store-dir",
            str(store),
            "--models",
            model_id,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    for line in output.splitlines():
        words = line.split()
        if words[:2] == ["[dry-run]", "curl"]:
            touch(Path(words[words.index("-o") + 1]))
        if "download" not in words:
            continue
        repo, *args = words[words.index("download") + 1 :]
        if "--local-dir" in args:
            folder = Path(args[args.index("--local-dir") + 1])
        else:
            folder = store / "open_speakers/huggingface/hub"
            folder = folder / f"models--{repo.replace('/', '--')}" / "snapshots/abc"
        files = REPO_FILES[repo]
        if "--include" in args:
            globs = [args[i + 1] for i, word in enumerate(args) if word == "--include"]
            files = [f for f in files if any(fnmatch.fnmatch(f, glob) for glob in globs)]
        elif args and not args[0].startswith("--"):
            files = args
        for name in files:
            touch(folder / name)


@pytest.mark.parametrize("model_id", sorted(registry._all_specs()))
def test_downloading_a_model_lists_that_model(
    model_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "downloaded"
    _download(model_id, store)
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(store))
    assert set(get_registry()) == {model_id} | ALSO_LISTED.get(model_id, set())


def test_without_the_checkout_the_failure_says_where_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(globals(), "SCRIPT", tmp_path / "scripts" / "download-models.sh")
    with pytest.raises(pytest.fail.Exception, match="tier unit"):
        _download("kokoro", tmp_path / "store")
