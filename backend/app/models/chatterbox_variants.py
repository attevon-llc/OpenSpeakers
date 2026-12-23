"""Chatterbox Turbo and Multilingual, both in chatterbox-tts 0.1.6.

https://github.com/resemble-ai/chatterbox
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import settings
from app.core.registry import model_spec
from app.models.base import GenerateRequest, GenerateResult
from app.models.chatterbox import ChatterboxModel

logger = logging.getLogger(__name__)


def _seed(extra: dict) -> None:
    if "seed" in extra:
        import torch

        torch.manual_seed(int(extra["seed"]))


class ChatterboxTurboModel(ChatterboxModel):
    model_id = "chatterbox-turbo"
    model_name = "Chatterbox Turbo"
    hf_repo = "ResembleAI/chatterbox-turbo"
    help_text = (
        "Small and fast English cloning with tags such as [laugh] and [cough]. "
        "A reference clip needs at least 5.5 seconds of speech. ~4 GB VRAM."
    )

    def load(self, device: str = "cuda") -> None:
        from chatterbox.tts_turbo import ChatterboxTurboTTS

        folder = Path(settings.MODEL_STORE_ROOT) / "tts-candidates" / "chatterbox-turbo"
        logger.info("Loading Chatterbox Turbo from %s on %s", folder, device)
        self._device = device
        self._model = ChatterboxTurboTTS.from_local(folder, device=device)
        # chatterbox-tts 0.1.6 scales the reference by a NumPy float64 gain, which widens the
        # audio to float64 and fails with "expected scalar type Float but found Double".
        loudness = self._model.norm_loudness
        self._model.norm_loudness = lambda *a, **k: loudness(*a, **k).astype("float32")
        self._default_conds = self._model.conds
        self._loaded = True

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not self._loaded or self._model is None:
            raise RuntimeError("Chatterbox Turbo is not loaded")
        minimum = model_spec(self.model_id).reference_min_seconds
        cleaned = self._reference(request, min_seconds=minimum or 1.0)
        _seed(request.extra)
        if cleaned is None:
            self._model.conds = self._default_conds
        wav = self._model.generate(
            request.text,
            audio_prompt_path=str(cleaned) if cleaned else None,
            temperature=float(request.extra.get("temperature", 0.8)),
            top_p=float(request.extra.get("top_p", 0.95)),
            top_k=int(request.extra.get("top_k", 1000)),
            repetition_penalty=float(request.extra.get("repetition_penalty", 1.2)),
        )
        return self._result(wav)


class ChatterboxMultilingualModel(ChatterboxModel):
    model_id = "chatterbox-multilingual"
    model_name = "Chatterbox Multilingual"
    supported_languages = [
        "ar",
        "da",
        "de",
        "el",
        "en",
        "es",
        "fi",
        "fr",
        "he",
        "hi",
        "it",
        "ja",
        "ko",
        "ms",
        "nl",
        "no",
        "pl",
        "pt",
        "ru",
        "sv",
        "sw",
        "tr",
        "zh",
    ]
    help_text = "Zero-shot cloning in 23 languages with exaggeration control. ~6 GB VRAM."

    def load(self, device: str = "cuda") -> None:
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        logger.info("Loading Chatterbox Multilingual on %s", device)
        self._device = device
        self._model = ChatterboxMultilingualTTS.from_pretrained(device=device)
        self._default_conds = self._model.conds
        self._loaded = True

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not self._loaded or self._model is None:
            raise RuntimeError("Chatterbox Multilingual is not loaded")
        cleaned = self._reference(request)
        _seed(request.extra)
        if cleaned is None:
            self._model.conds = self._default_conds
        wav = self._model.generate(
            request.text,
            language_id=request.language,
            audio_prompt_path=str(cleaned) if cleaned else None,
            exaggeration=float(request.extra.get("exaggeration", 0.5)),
            cfg_weight=float(request.extra.get("cfg_weight", 0.5)),
            temperature=float(request.extra.get("temperature", 0.8)),
            repetition_penalty=float(request.extra.get("repetition_penalty", 2.0)),
            min_p=float(request.extra.get("min_p", 0.05)),
            top_p=float(request.extra.get("top_p", 1.0)),
        )
        return self._result(wav)
