"""Qwen3 TTS checkpoints besides the 1.7B CustomVoice/Base pair.

https://github.com/QwenLM/Qwen3-TTS (qwen-tts 0.1.1)
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import settings
from app.models.base import GenerateRequest, GenerateResult
from app.models.qwen3_tts import LANG_CODE_MAP, Qwen3TTSModel, _sampling, _seed

logger = logging.getLogger(__name__)

DEFAULT_DESCRIPTION = "A calm, clear adult voice speaking at a moderate pace."


def _checkpoint(name: str) -> str:
    return str(Path(settings.MODEL_STORE_ROOT) / "tts-candidates" / name)


def _language(request: GenerateRequest) -> str:
    if request.extra.get("auto_language"):
        return "Auto"
    return LANG_CODE_MAP.get(request.language, "English")


class Qwen3SmallCloneModel(Qwen3TTSModel):
    """0.6B Base: cloning only."""

    model_id = "qwen3-tts-0.6b"
    model_name = "Qwen3 TTS 0.6B"
    hf_repo = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
    help_text = "The smaller, faster Qwen3 cloning model. Needs a saved voice. ~5 GB VRAM."

    def _clone_checkpoint(self) -> str:
        return _checkpoint("Qwen3-TTS-12Hz-0.6B-Base")

    def load(self, device: str = "cuda") -> None:
        self._device = device
        self._clone_model = self._load_checkpoint(self._clone_checkpoint())
        self._loaded = True

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not self._loaded:
            raise RuntimeError(f"{self.model_name} is not loaded")
        if not (request.voice_id and self._is_audio_file(request.voice_id)):
            raise RuntimeError(f"{self.model_name} needs a saved voice")
        return self._generate_clone(request, _language(request))


class Qwen3VoiceDesignModel(Qwen3TTSModel):
    """1.7B VoiceDesign: the voice comes from a written description."""

    model_id = "qwen3-voice-design"
    model_name = "Qwen3 Voice Design"
    hf_repo = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
    supports_voice_cloning = False
    help_text = (
        "Describe a voice in words and hear it say your text. Save a result to the voice "
        "library to reuse that voice with a cloning model. ~10 GB VRAM."
    )

    def load(self, device: str = "cuda") -> None:
        self._device = device
        self._design_model = self._load_checkpoint(_checkpoint("Qwen3-TTS-12Hz-1.7B-VoiceDesign"))
        self._loaded = True

    def unload(self) -> None:
        self._design_model = None
        super().unload()

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not self._loaded:
            raise RuntimeError(f"{self.model_name} is not loaded")
        _seed(request.extra)
        wavs, sample_rate = self._design_model.generate_voice_design(
            text=request.text,
            language=_language(request),
            instruct=request.extra.get("instruct") or DEFAULT_DESCRIPTION,
            **_sampling(request.extra),
        )
        return self._result(wavs, sample_rate)
