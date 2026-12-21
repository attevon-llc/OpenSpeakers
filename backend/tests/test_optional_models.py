"""Models with ``requires`` are listed only when their weights are in the store."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from app.core import registry
from app.core.config import settings
from app.core.registry import get_registry

OPTIONAL = {model_id: spec for model_id, spec in registry._all_specs().items() if spec.requires}


def _install(root: Path, patterns: list[str]) -> None:
    for pattern in patterns:
        path = root / pattern.replace("*", "abc")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def test_the_new_variants_are_hidden_without_their_weights() -> None:
    assert {"chatterbox-turbo", "qwen3-voice-design", "vibevoice-7b", "f5-tts-fr"} <= set(OPTIONAL)
    assert not set(OPTIONAL) & set(get_registry())


def test_a_model_appears_once_its_weights_are_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(tmp_path))
    _install(tmp_path, OPTIONAL["qwen3-voice-design"].requires)
    listed = set(get_registry())
    assert "qwen3-voice-design" in listed
    assert "qwen3-tts-0.6b" not in listed


@pytest.mark.parametrize("model_id", sorted(OPTIONAL))
def test_optional_class_matches_the_registry(model_id: str) -> None:
    spec = OPTIONAL[model_id]
    module, _, name = spec.class_path.rpartition(".")
    cls = getattr(importlib.import_module(module), name)
    assert cls.model_id == model_id
    assert cls.supports_voice_cloning == spec.supports_cloning
    assert cls.supports_streaming == spec.supports_streaming
    assert sorted(cls.supported_languages) == sorted(spec.languages)
