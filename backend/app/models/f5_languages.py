"""Community F5-TTS checkpoints for other languages (all F5TTS_Base architecture).

https://github.com/SWivid/F5-TTS/blob/1.2.0/src/f5_tts/infer/SHARED.md
"""

from __future__ import annotations

import logging

from app.models.base import GenerateRequest, GenerateResult
from app.models.f5_tts import F5TTSModel

logger = logging.getLogger(__name__)


class _F5LanguageModel(F5TTSModel):
    checkpoint = ""
    vocab = "vocab.txt"
    help_text = "F5-TTS cloning fine-tuned for one language. Needs a saved voice."

    def load(self, device: str = "cuda") -> None:
        from f5_tts.api import F5TTS
        from huggingface_hub import hf_hub_download

        logger.info("Loading %s on %s", self.model_name, device)
        self._device = device
        self._model = F5TTS(
            model="F5TTS_Base",
            ckpt_file=hf_hub_download(self.hf_repo, self.checkpoint),
            vocab_file=hf_hub_download(self.hf_repo, self.vocab),
            device=device,
        )
        self._loaded = True

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not request.voice_id:  # the bundled English example would be the wrong language
            raise RuntimeError(f"{self.model_name} needs a saved voice")
        return super().generate(request)


class F5French(_F5LanguageModel):
    model_id = "f5-tts-fr"
    model_name = "F5-TTS French"
    supported_languages = ["fr"]
    hf_repo = "RASPIAUDIO/F5-French-MixedSpeakers-reduced"
    checkpoint = "model_last_reduced.pt"


class F5German(_F5LanguageModel):
    model_id = "f5-tts-de"
    model_name = "F5-TTS German"
    supported_languages = ["de"]
    hf_repo = "hvoss-techfak/F5-TTS-German"
    checkpoint = "model_f5tts_german.pt"


class F5Spanish(_F5LanguageModel):
    model_id = "f5-tts-es"
    model_name = "F5-TTS Spanish"
    supported_languages = ["es"]
    hf_repo = "jpgallegoar/F5-Spanish"
    checkpoint = "model_1250000.safetensors"


class F5Italian(_F5LanguageModel):
    model_id = "f5-tts-it"
    model_name = "F5-TTS Italian"
    supported_languages = ["it"]
    hf_repo = "alien79/F5-TTS-italian"
    checkpoint = "model_159600.safetensors"


class F5Russian(_F5LanguageModel):
    model_id = "f5-tts-ru"
    model_name = "F5-TTS Russian"
    supported_languages = ["ru"]
    hf_repo = "hotstone228/F5-TTS-Russian"
    checkpoint = "model_last.safetensors"


class F5Japanese(_F5LanguageModel):
    model_id = "f5-tts-ja"
    model_name = "F5-TTS Japanese"
    supported_languages = ["ja"]
    hf_repo = "Jmica/F5TTS"
    checkpoint = "JA_21999120/model_21999120.pt"
    vocab = "JA_21999120/vocab_japanese.txt"
