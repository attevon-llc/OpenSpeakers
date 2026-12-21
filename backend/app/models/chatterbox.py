"""Chatterbox TTS model — MIT license, emotion control, zero-shot cloning.

Install: pip install chatterbox-tts
HuggingFace: ResembleAI/chatterbox
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

from app.models import _ref_audio
from app.models.base import GenerateRequest, GenerateResult, TTSModelBase

logger = logging.getLogger(__name__)


class ChatterboxModel(TTSModelBase):
    model_id = "chatterbox"
    model_name = "Chatterbox"
    description = "Resemble AI Chatterbox — emotion control, zero-shot cloning, MIT license"
    supports_voice_cloning = True
    supports_streaming = False
    supports_speed = False
    supported_languages = ["en"]
    hf_repo = "ResembleAI/chatterbox"
    vram_gb_estimate = 5.0
    help_text = (
        "Expressive TTS with exaggeration and CFG weight controls. "
        "Voice cloning via reference audio. English. ~5 GB VRAM."
    )

    def __init__(self) -> None:
        self._model = None
        self._device = "cuda"
        self._default_conds = None

    def load(self, device: str = "cuda") -> None:
        logger.info("Loading Chatterbox on %s", device)
        self._device = device
        from chatterbox.tts import ChatterboxTTS

        self._model = ChatterboxTTS.from_pretrained(device=device)
        # A cloning call replaces ``conds``; keep the built-in voice to restore it.
        self._default_conds = self._model.conds
        self._loaded = True
        logger.info("Chatterbox loaded on %s", device)

    def unload(self) -> None:
        self._model = None
        self._loaded = False
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not self._loaded or self._model is None:
            raise RuntimeError("Chatterbox is not loaded")

        import torch

        cleaned_path = self._reference(request)

        # Optional deterministic seed.
        if "seed" in request.extra:
            torch.manual_seed(int(request.extra["seed"]))

        if cleaned_path is None:
            self._model.conds = self._default_conds

        wav = self._model.generate(
            request.text,
            audio_prompt_path=str(cleaned_path) if cleaned_path is not None else None,
            exaggeration=float(request.extra.get("exaggeration", 0.5)),
            cfg_weight=float(request.extra.get("cfg_weight", 0.5)),
            temperature=float(request.extra.get("temperature", 0.8)),
            repetition_penalty=float(request.extra.get("repetition_penalty", 1.2)),
            min_p=float(request.extra.get("min_p", 0.05)),
            top_p=float(request.extra.get("top_p", 1.0)),
        )

        return self._result(wav)

    def convert(self, source: str, target: str, request: GenerateRequest) -> GenerateResult:
        """Upstream's ChatterboxVC on the already loaded decoder."""
        del request  # upstream's conversion has no settings
        if not self._loaded or self._model is None:
            raise RuntimeError("Chatterbox is not loaded")
        from chatterbox.vc import ChatterboxVC

        source = str(_ref_audio.prepare_reference_to_file(source, 24000, trim_silence=False))
        _ref_audio.check_length(source)
        target = str(_ref_audio.prepare_reference_to_file(target, 24000, max_seconds=30))
        converter = ChatterboxVC(self._model.s3gen, self._device)
        return self._result(converter.generate(source, target_voice_path=target))

    def _reference(self, request: GenerateRequest, min_seconds: float = 1.0) -> Path | None:
        """The cleaned reference clip, or None for the model's own voice.

        Mono, 24 kHz, silence-trimmed, RMS-normalized, at most 30 s. Upstream's example uses
        10 s; a longer clip gives the speaker encoder more material.
        """
        if not request.voice_id:
            return None
        if not Path(request.voice_id).exists():
            logger.warning(
                "Voice reference %r not found, using the default voice", request.voice_id
            )
            return None
        try:
            return _ref_audio.prepare_reference_to_file(
                request.voice_id, 24000, max_seconds=30, min_seconds=min_seconds
            )
        except _ref_audio.ReferenceAudioError as exc:
            if min_seconds > 1.0:  # the model needs more: say so instead of another voice
                raise
            logger.warning(
                "Could not prepare %r (%s), using the default voice", request.voice_id, exc
            )
            return None

    def _result(self, wav) -> GenerateResult:
        import soundfile as sf

        sr = self._model.sr
        buf = io.BytesIO()
        sf.write(buf, wav.cpu().numpy().T, sr, format="WAV")
        return GenerateResult(buf.getvalue(), sr, wav.shape[-1] / sr, "wav")

    def clone_voice(self, audio_path: str, name: str = "") -> dict:  # noqa: ARG002  # base class signature
        if not Path(audio_path).exists():
            raise FileNotFoundError(f"Reference audio not found: {audio_path}")
        return {"reference_audio_path": audio_path, "model": self.model_id}
