"""Orpheus 3B TTS — Llama backbone, emotion/intonation tags, streaming.

Install: pip install orpheus-tts
HuggingFace: canopylabs/orpheus-3b-0.1-ft
"""

from __future__ import annotations

import contextlib
import io
import logging
import wave

from app.core.registry import model_spec
from app.gpu.inventory import explicit_device
from app.gpu.memory import memory_fraction, share_of_card
from app.models._threads import ending_on_error
from app.models.base import GenerateRequest, GenerateResult, TTSModelBase

logger = logging.getLogger(__name__)

# The README's voices (tara first) plus julia from the 0.1.0 package list, which omits tara and
# dan. generate_speech does not check the name. https://github.com/canopyai/Orpheus-TTS
ORPHEUS_VOICES = ["tara", "leah", "jess", "leo", "dan", "mia", "zac", "zoe", "julia"]
ORPHEUS_EMOTION_TAGS = [
    "<laugh>",
    "<chuckle>",
    "<sigh>",
    "<cough>",
    "<sniffle>",
    "<groan>",
    "<yawn>",
    "<gasp>",
]
DEFAULT_VOICE = "zoe"
SAMPLE_RATE = 24000


MAX_MODEL_LEN = 8192  # prompt plus max_tokens of audio codes
# The audio decoder and the CUDA context live on the same card, outside vLLM's share.
MAX_VLLM_SHARE = 0.9


def vllm_share(need_gb: float) -> float:
    """``gpu_memory_utilization``: the memory cap if one is set, else what the model needs.
    https://docs.vllm.ai/en/stable/configuration/engine_args.html
    """
    return memory_fraction() or min(share_of_card(need_gb) or MAX_VLLM_SHARE, MAX_VLLM_SHARE)


class OrpheusTTSModel(TTSModelBase):
    model_id = "orpheus-3b"
    model_name = "Orpheus 3B"
    description = "Canopy Labs Orpheus 3B — Llama-based, emotion tags, ~200ms latency"
    supports_voice_cloning = False
    supports_streaming = True
    supports_speed = False
    supported_languages = ["en"]
    hf_repo = "canopylabs/orpheus-3b-0.1-ft"
    help_text = (
        "Emotional speech with inline tags: <laugh>, <sigh>, <gasp>, <cough>. "
        "9 built-in voices. English only. "
        "Powered by vLLM — first load is slow but subsequent generations are fast."
    )

    def __init__(self) -> None:
        self._model = None
        self._stream_errors: list[BaseException] = []
        self.vram_gb_estimate = model_spec(self.model_id).vram_gb

    def load(self, device: str = "cuda") -> None:
        logger.info("Loading Orpheus 3B on %s", device)
        from orpheus_tts import OrpheusModel, decoder
        from orpheus_tts.engine_class import OrpheusModel as _OModel
        from vllm import AsyncEngineArgs, AsyncLLMEngine

        # vLLM would otherwise reserve most of the card, which other workers share.
        share = vllm_share(self.vram_gb_estimate)

        def _patched_setup_engine(self_inner):
            engine_args = AsyncEngineArgs(
                model=self_inner.model_name,
                dtype=self_inner.dtype,
                # The model's own 131k window needs ~14 GiB of KV cache; speech uses a fraction.
                max_model_len=MAX_MODEL_LEN,
                gpu_memory_utilization=share,
            )
            return AsyncLLMEngine.from_engine_args(engine_args)

        _OModel._setup_engine = _patched_setup_engine
        # The audio decoder runs on a thread of the library's own, where "cuda" is card 0.
        decoder.snac_device = explicit_device("cuda")
        decoder.model.to(decoder.snac_device)

        self._model = OrpheusModel(model_name=self.hf_repo)
        # generate_speech runs the engine and the decoder on threads that never end their
        # streams on an error, which would leave the job hanging with the GPU lease.
        engine = self._model.engine
        engine.generate = ending_on_error(engine.generate, self._stream_errors)
        decoder.tokens_decoder = ending_on_error(decoder.tokens_decoder, self._stream_errors)
        self._loaded = True
        logger.info("%s loaded with gpu_memory_utilization %.2f", self.model_name, share)

    def unload(self) -> None:
        if self._model is not None:
            with contextlib.suppress(Exception):
                # vLLM runs its engine in separate processes; shutdown() terminates them
                # so VRAM is freed immediately rather than waiting for GC.
                self._model.engine.shutdown()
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
            raise RuntimeError("Orpheus 3B is not loaded")

        all_pcm = b"".join(self._speak(request))
        num_samples = len(all_pcm) // 2
        duration = num_samples / SAMPLE_RATE

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(all_pcm)
        buf.seek(0)

        return GenerateResult(
            audio_bytes=buf.getvalue(),
            sample_rate=SAMPLE_RATE,
            duration_seconds=duration,
            format="wav",
        )

    def stream_generate(self, request: GenerateRequest):
        """Yield raw PCM16 chunks for streaming playback."""
        if not self._loaded or self._model is None:
            raise RuntimeError("Orpheus 3B is not loaded")

        yield from self._speak(request)

    def _voice(self, request: GenerateRequest) -> str | None:
        voice = request.voice_id or DEFAULT_VOICE
        return voice if voice in ORPHEUS_VOICES else DEFAULT_VOICE

    def _speak(self, request: GenerateRequest):
        voice = self._voice(request)
        self._stream_errors.clear()
        # Defaults of OrpheusModel.generate_tokens_sync in orpheus-speech 0.1.0.
        yield from self._model.generate_speech(
            prompt=request.text,
            voice=voice,
            temperature=float(request.extra.get("temperature", 0.6)),
            top_p=float(request.extra.get("top_p", 0.8)),
            repetition_penalty=float(request.extra.get("repetition_penalty", 1.3)),
            max_tokens=int(request.extra.get("max_tokens", 1200)),
        )
        if self._stream_errors:
            raise self._stream_errors[0]
