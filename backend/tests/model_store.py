"""Stand-in model stores: empty files where a registry entry's ``requires`` look."""

from __future__ import annotations

from pathlib import Path

from app.core import registry

# What `scripts/download-models.sh` fetches when no --models is given.
DEFAULT_MODELS = {
    "kokoro",
    "vibevoice",
    "vibevoice-1.5b",
    "fish-speech-s2",
    "qwen3-tts",
    "f5-tts",
    "chatterbox",
    "orpheus-3b",
    "cosyvoice-2",
    "parler-tts",
    "dia-1b",
}


def touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def install(root: Path, model_id: str) -> None:
    for pattern in registry._all_specs()[model_id].requires:
        touch(root / pattern.replace("*", "abc"))
