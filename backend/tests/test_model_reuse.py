"""A model that stays loaded must not carry one job's voice into the next."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import numpy as np
import pytest

from app.models import _ref_audio
from app.models.base import GenerateRequest
from app.models.chatterbox import ChatterboxModel
from app.models.qwen3_tts import Qwen3TTSModel


def _module(monkeypatch: pytest.MonkeyPatch, name: str, **attrs) -> None:
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    monkeypatch.setitem(sys.modules, name, module)


class _Wav:
    shape = (1, 2400)

    def cpu(self):
        return self

    def numpy(self) -> np.ndarray:
        return np.zeros(self.shape, dtype=np.float32)


class _Chatterbox:
    sr = 24000

    def __init__(self) -> None:
        self.conds = "built-in voice"
        self.used: list[str] = []

    def generate(self, _text, audio_prompt_path=None, **_kwargs):
        if audio_prompt_path:
            self.conds = "cloned voice"
        self.used.append(self.conds)
        return _Wav()


def test_chatterbox_default_voice_after_a_clone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    engine = _Chatterbox()
    loader = types.SimpleNamespace(from_pretrained=lambda **_kwargs: engine)
    _module(monkeypatch, "torch", cuda=types.SimpleNamespace(is_available=lambda: False))
    _module(monkeypatch, "torchaudio", save=lambda *_a, **_k: None)
    _module(monkeypatch, "chatterbox")
    _module(monkeypatch, "chatterbox.tts", ChatterboxTTS=loader)
    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"x")
    monkeypatch.setattr(_ref_audio, "prepare_reference_to_file", lambda path, *_a, **_k: path)

    model = ChatterboxModel()
    model.load(device="cpu")
    model.generate(GenerateRequest(text="one", voice_id=str(reference)))
    model.generate(GenerateRequest(text="two"))

    assert engine.used == ["cloned voice", "built-in voice"]


def test_qwen3_built_in_speaker_after_a_clone(monkeypatch: pytest.MonkeyPatch) -> None:
    speaker = types.SimpleNamespace(
        generate_custom_voice=lambda **_kwargs: ([np.zeros(240, dtype=np.float32)], 24000)
    )
    loader = types.SimpleNamespace(from_pretrained=lambda *_a, **_k: speaker)
    _module(monkeypatch, "torch", bfloat16="bf16", Tensor=_Wav)
    _module(monkeypatch, "qwen_tts", Qwen3TTSModel=loader)
    _module(monkeypatch, "huggingface_hub", snapshot_download=lambda *_a, **_k: "/models/qwen")

    model = Qwen3TTSModel()
    model._loaded = True
    model._clone_model = object()  # the state a cloning job leaves behind

    result = model.generate(GenerateRequest(text="hello", voice_id="Ryan"))

    assert result.sample_rate == 24000
    assert model._clone_model is None
