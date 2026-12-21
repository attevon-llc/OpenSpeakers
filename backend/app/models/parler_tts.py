"""Parler TTS Mini — text-description-controlled voice synthesis.

Unique capability: specify voice characteristics via natural language.
Install: pip install parler-tts
HuggingFace: parler-tts/parler-tts-mini-v1
"""

from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor

from app.gpu.inventory import on_this_gpu
from app.models._pcm import pcm16
from app.models.base import GenerateRequest, GenerateResult, TTSModelBase

logger = logging.getLogger(__name__)

DEFAULT_DESCRIPTION = (
    "A female speaker with a slightly expressive voice delivers a clear, "
    "engaging speech at a moderate pace in a quiet room."
)

PARLER_EXAMPLE_VOICES = {
    "default-female": DEFAULT_DESCRIPTION,
    "warm-female": (
        "A warm, friendly female voice speaks in a natural, conversational tone "
        "at a comfortable pace in a quiet studio."
    ),
    "authoritative-male": (
        "A deep male voice with a serious, authoritative tone speaks slowly and "
        "clearly in a professional setting."
    ),
    "excited": (
        "An enthusiastic, energetic female speaker with high pitch and expressiveness "
        "delivers text with excitement and animation."
    ),
    "whisper": (
        "A hushed, intimate whisper from a female voice, speaking softly and "
        "quietly as if sharing a secret."
    ),
    "elderly-male": (
        "An elderly male voice, slightly gravelly and warm, speaking at a measured "
        "pace with gentle authority."
    ),
}


# Speakers the checkpoint knows by name; naming one keeps the voice the same between calls.
# https://github.com/huggingface/parler-tts/blob/main/INFERENCE.md#speaker-consistency
PARLER_SPEAKERS = frozenset(
    [
        "Laura",
        "Gary",
        "Jon",
        "Lea",
        "Karen",
        "Rick",
        "Brenda",
        "David",
        "Eileen",
        "Jordan",
        "Mike",
        "Yann",
        "Joy",
        "James",
        "Eric",
        "Lauren",
        "Rose",
        "Will",
        "Jason",
        "Aaron",
        "Naomie",
        "Alisa",
        "Patrick",
        "Jerry",
        "Tina",
        "Jenna",
        "Bill",
        "Tom",
        "Carol",
        "Barbara",
        "Rebecca",
        "Anna",
        "Bruce",
        "Emily",
    ]
)


def describe_voice(voice_id: str | None) -> str:
    """The description for a preset, a named speaker, or text that already is one."""
    if not voice_id or voice_id.endswith((".wav", ".mp3", ".flac")):
        return DEFAULT_DESCRIPTION
    if voice_id in PARLER_SPEAKERS:
        return (
            f"{voice_id}'s voice is clear, with a moderate speed and pitch, in a very close "
            "recording that almost has no background noise."
        )
    return PARLER_EXAMPLE_VOICES.get(voice_id, voice_id)


class ParlerTTSModel(TTSModelBase):
    model_id = "parler-tts"
    model_name = "Parler TTS Mini"
    description = (
        "Parler TTS Mini — generate any voice from a text description (no reference audio needed)"
    )
    supports_voice_cloning = False  # uses text description instead
    supports_streaming = True
    stream_sample_rate = 44100
    supports_speed = False
    supported_languages = ["en"]
    hf_repo = "parler-tts/parler-tts-mini-v1"
    vram_gb_estimate = 3.0
    help_text = (
        "Generate any voice from a text description — no reference audio needed. "
        "Describe the speaker (age, gender, tone, pace) and it creates a matching voice. "
        "English only. ~3 GB VRAM."
    )

    def __init__(self) -> None:
        self._model = None
        self._tokenizer = None
        self._device = "cuda"

    def load(self, device: str = "cuda") -> None:
        import torch

        # Fall back to CPU if CUDA unavailable
        if device == "cuda" and not torch.cuda.is_available():
            logger.warning("CUDA not available — falling back to CPU for Parler TTS")
            device = "cpu"

        logger.info("Loading Parler TTS on %s", device)
        self._device = device

        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer

        self._model = ParlerTTSForConditionalGeneration.from_pretrained(
            "parler-tts/parler-tts-mini-v1"
        ).to(device)
        self._tokenizer = AutoTokenizer.from_pretrained("parler-tts/parler-tts-mini-v1")
        self.stream_sample_rate = self._model.config.sampling_rate
        self._loaded = True
        logger.info("Parler TTS loaded on %s", device)

    def unload(self) -> None:
        self._model = None
        self._tokenizer = None
        self._loaded = False
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not self._loaded or self._model is None:
            raise RuntimeError("Parler TTS is not loaded")

        import io as _io

        import soundfile as sf

        generation = self._model.generate(**self._inputs(request))
        audio_arr = generation.cpu().numpy().squeeze()
        sr = self._model.config.sampling_rate
        duration = len(audio_arr) / sr

        buf = _io.BytesIO()
        sf.write(buf, audio_arr, sr, format="WAV")
        buf.seek(0)

        return GenerateResult(
            audio_bytes=buf.getvalue(),
            sample_rate=sr,
            duration_seconds=duration,
            format="wav",
        )

    def _inputs(self, request: GenerateRequest) -> dict:
        """The arguments of ``generate``, with the seed applied."""
        description = request.extra.get("description") or describe_voice(request.voice_id)
        input_ids = self._tokenizer(description, return_tensors="pt").input_ids.to(self._device)
        prompt_ids = self._tokenizer(request.text, return_tensors="pt").input_ids.to(self._device)
        # The description only loosely fixes the voice; a seed keeps the parts alike.
        if "seed" in request.extra:
            import torch

            torch.manual_seed(int(request.extra["seed"]))
        return {
            "input_ids": input_ids,
            "prompt_input_ids": prompt_ids,
            "do_sample": True,
            "temperature": float(request.extra.get("temperature", 1.0)),
        }

    def stream_generate(self, request: GenerateRequest):
        """The library's streamer, fed by ``generate`` on a thread, half a second at a time.
        https://github.com/huggingface/parler-tts/blob/main/INFERENCE.md#streaming
        """
        if not self._loaded or self._model is None:
            raise RuntimeError("Parler TTS is not loaded")

        import numpy as np
        from parler_tts import ParlerTTSStreamer

        play_steps = int(self._model.audio_encoder.config.frame_rate * 0.5)
        streamer = ParlerTTSStreamer(self._model, device=self._device, play_steps=play_steps)
        inputs = self._inputs(request)

        def unblock(run: Future) -> None:
            if run.exception():  # otherwise the loop below would wait forever
                streamer.on_finalized_audio(np.zeros(0), stream_end=True)

        with ThreadPoolExecutor(max_workers=1) as pool:
            run = pool.submit(on_this_gpu(self._model.generate), **inputs, streamer=streamer)
            run.add_done_callback(unblock)
            for chunk in streamer:
                if chunk.size:
                    yield pcm16(chunk)
        run.result()  # raises what generation raised

    @classmethod
    def get_example_voices(cls) -> dict[str, str]:
        return PARLER_EXAMPLE_VOICES
