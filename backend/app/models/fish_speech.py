"""Fish Speech TTS model implementation.

Model: fishaudio/fish-speech-1.5
  - DAC codec + DualAR LLM + decoder
  - Voice cloning from 3-10 second reference clips (zero-shot)
  - Multi-language, high quality

Fish Speech v2.0 API:
  - TTSInferenceEngine.inference(ServeTTSRequest) -> Generator[InferenceResult]
  - InferenceResult: code="header"|"segment"|"final"|"error", audio=(sr, np.ndarray)
  - launch_thread_safe_queue for the LLM backend
  - load_model from fish_speech.models.dac.inference for the DAC decoder

References:
  https://github.com/fishaudio/fish-speech
"""

from __future__ import annotations

import contextlib
import gc
import io
import logging
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import settings
from app.gpu.inventory import explicit_device
from app.models._pcm import pcm16
from app.models._ref_audio import prepare_reference_to_file
from app.models.base import GenerateRequest, GenerateResult, SpeakerVoice, TTSModelBase

logger = logging.getLogger(__name__)

# Decoder checkpoint filenames to search (fish-speech model naming changed across versions)
_DECODER_CANDIDATES = [
    "codec.pth",
    "firefly-gan-vq-fsq-8x1024-21hz-generator.pth",
]


# https://huggingface.co/fishaudio/s2-pro
_LANGUAGE_CODES = (
    "en zh ja ko es pt ar ru fr de sv it tr no nl cy eu ca da gl ta hu fi pl et hi la ur th "
    "vi jw bn yo xsl cs sw nn he ms uk id kk bg lv my tl sk ne fa af el bo hr ro sn mi yi am "
    "be km is az sd br sq ps mn ht ml sr sa te ka bs pa lt kn si hy mr as gu fo"
)


class FishSpeechModel(TTSModelBase):
    """Fish Speech — zero-shot voice cloning TTS (v2.0 API)."""

    model_id = "fish-speech-s2"
    model_name = "Fish Audio S2-Pro"
    description = "Fish Audio S2-Pro — zero-shot voice cloning, emotion tags, 80+ languages"
    supports_voice_cloning = True
    requires_transcript = True
    supports_streaming = True
    stream_sample_rate = 44100
    supports_speed = True  # post-processed via librosa.effects.time_stretch
    supported_languages = _LANGUAGE_CODES.split()
    hf_repo = "fishaudio/s2-pro"
    vram_gb_estimate = 22.0
    help_text = (
        "High-quality multilingual TTS (80+ languages). Free-form tags such as [whisper]. "
        "Zero-shot voice cloning. Large model (~22 GB VRAM). Non-commercial license."
    )

    def __init__(self) -> None:
        self._engine: Any = None
        self._llama_queue: Any = None
        self._decoder_model: Any = None
        self._device: str = "cuda"
        self._model_path: str = ""

    def load(self, device: str = "cuda") -> None:
        import torch
        import torchaudio

        # Patch for torchaudio 2.10+ which removed list_audio_backends.
        if not hasattr(torchaudio, "list_audio_backends"):
            torchaudio.list_audio_backends = lambda: ["soundfile"]

        # Monkey-patch ReferenceLoader.__init__ to work around a Python scoping bug
        # in fish_speech's reference_loader.py.  The except block in __init__ does
        #   import torchaudio.io._load_audio_fileobj
        # which makes 'torchaudio' a local variable for the entire function, causing
        # an UnboundLocalError on the earlier `torchaudio.list_audio_backends()` call.
        #
        # IMPORTANT: do NOT assign to ``self_ref.encode_reference`` or
        # ``self_ref.decoder_model`` here. Those names are *type annotations* in
        # upstream's __init__ (no runtime assignment) — the actual values come
        # from ``VQManager`` (method) and from the engine's __init__ (attribute).
        # Setting them to ``None`` shadows the real method/attribute on the
        # instance and produces ``TypeError: 'NoneType' object is not callable``
        # the moment a reference clip is encoded — which silently broke voice
        # cloning for every job that supplied a reference.
        from fish_speech.inference_engine import reference_loader as _ref_loader

        def _patched_init(self_ref):
            self_ref.ref_by_id = {}
            self_ref.ref_by_hash = {}
            # Determine backend safely using module-level torchaudio
            _ta = torchaudio
            if hasattr(_ta, "list_audio_backends"):
                try:
                    backends = _ta.list_audio_backends()
                    self_ref.backend = "ffmpeg" if "ffmpeg" in backends else "soundfile"
                except Exception:
                    self_ref.backend = "soundfile"
            else:
                self_ref.backend = "soundfile"

        _ref_loader.ReferenceLoader.__init__ = _patched_init

        # Replace ReferenceLoader.load_audio: upstream calls
        # ``torchaudio.load(path, backend=self.backend)`` which on torchaudio
        # 2.10 routes through the new TorchCodec dispatcher. TorchCodec isn't
        # installed in this image and the call raises ImportError, killing
        # voice-clone jobs at the prompt-encoding step. soundfile + manual
        # resampling reproduces the exact behaviour without that dependency.
        import io as _io

        import soundfile as _sf

        def _patched_load_audio(self_ref, reference_audio, sr):  # noqa: ARG001  # upstream signature
            if isinstance(reference_audio, (bytes, bytearray)):
                src = _io.BytesIO(reference_audio)
            elif isinstance(reference_audio, str) and (
                len(reference_audio) > 255 or not Path(reference_audio).exists()
            ):
                src = _io.BytesIO(reference_audio.encode("latin1"))
            else:
                src = reference_audio
            wav, original_sr = _sf.read(src, dtype="float32", always_2d=True)
            # (samples, channels) -> mono (channels-first like torchaudio.load)
            audio = wav.mean(axis=1).astype(np.float32)
            if original_sr != sr:
                import torchaudio.functional as _F  # noqa: N812  # torchaudio convention

                tensor = torch.from_numpy(audio).unsqueeze(0)
                audio = _F.resample(tensor, original_sr, sr).squeeze(0).numpy()
            return audio

        _ref_loader.ReferenceLoader.load_audio = _patched_load_audio

        from fish_speech.inference_engine import TTSInferenceEngine
        from fish_speech.models.dac.inference import load_model as load_decoder_model
        from fish_speech.models.text2semantic.inference import launch_thread_safe_queue

        self._device = device
        self._model_path = settings.FISH_SPEECH_MODEL_PATH
        logger.info("Loading Fish Speech from %s on %s", self._model_path, device)

        # If the configured path is a HuggingFace Hub ID (no local path separator),
        # resolve it to a local snapshot via huggingface_hub. This handles first-run
        # downloads automatically.
        checkpoint_path = self._model_path
        if not Path(checkpoint_path).exists():
            from huggingface_hub import snapshot_download

            logger.info("Downloading Fish Speech model from HuggingFace Hub: %s", checkpoint_path)
            checkpoint_path = snapshot_download(
                repo_id=checkpoint_path,
                repo_type="model",
                ignore_patterns=["*.md", "*.txt"],
            )
            logger.info("Fish Speech model downloaded to: %s", checkpoint_path)

        # Find the decoder .pth file — filename changed between model versions
        decoder_path = None
        for candidate in _DECODER_CANDIDATES:
            p = Path(checkpoint_path) / candidate
            if p.exists():
                decoder_path = str(p)
                break
        if decoder_path is None:
            raise FileNotFoundError(
                f"Could not find Fish Speech decoder in {checkpoint_path}. "
                f"Tried: {_DECODER_CANDIDATES}"
            )

        logger.info("Launching Fish Speech LLM queue...")
        self._llama_queue = launch_thread_safe_queue(
            checkpoint_path=checkpoint_path,
            device=explicit_device(device),
            precision=torch.float16,
            compile=False,
        )

        logger.info("Loading Fish Speech DAC decoder from %s...", decoder_path)
        self._decoder_model = load_decoder_model(
            config_name="modded_dac_vq",
            checkpoint_path=decoder_path,
            device=device,
        )

        self._engine = TTSInferenceEngine(
            llama_queue=self._llama_queue,
            decoder_model=self._decoder_model,
            precision=torch.float16,
            compile=False,
        )

        self._loaded = True
        logger.info("Fish Speech loaded (%.1f GB VRAM estimate)", self.vram_gb_estimate)

    def unload(self) -> None:
        # Signal the background LLM thread to stop (it exits on None sentinel)
        if self._llama_queue is not None:
            with contextlib.suppress(Exception):
                self._llama_queue.put(None)
        del self._engine
        del self._llama_queue
        del self._decoder_model
        self._engine = None
        self._llama_queue = None
        self._decoder_model = None
        self._loaded = False
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def generate(self, request: GenerateRequest) -> GenerateResult:
        """Synthesize speech using Fish Speech TTSInferenceEngine."""
        return self._render(request.text, self._references(request), request)

    def stream_generate(self, request: GenerateRequest):
        """One chunk per ``chunk_length`` batch of text, as the engine finishes it."""
        references = self._references(request)
        for result in self._infer(request.text, references, request, streaming=True):
            if result.code == "segment" and result.audio:
                self.stream_sample_rate, audio = result.audio
                yield pcm16(self._at_speed(np.asarray(audio, np.float32), request.speed))

    def _references(self, request: GenerateRequest) -> list:
        references: list = []
        if request.voice_id and Path(request.voice_id).exists():
            ref_text = request.extra.get("ref_text", "")
            clips = [(request.voice_id, ref_text), *request.extra.get("extra_references", ())]
            references = self._clip_references(clips, speaker=0)
            if not ref_text:
                # CRITICAL: ``generate_long`` in fish_speech sets
                # ``use_prompt = bool(prompt_text) and bool(prompt_tokens)``.
                # An empty transcript silently disables prompt-conditioned
                # cloning — the prompt VQ tokens are dropped entirely and
                # the LLM samples a fresh speaker. Surface this loudly.
                logger.warning(
                    "Fish Speech: voice_id %s has no reference transcript — "
                    "voice cloning is silently disabled by upstream "
                    "(prompt_text required). Provide a reference_text on "
                    "the VoiceProfile.",
                    request.voice_id,
                )
        return references

    def generate_dialogue(
        self,
        turns: list[tuple[int, str]],
        voices: list[SpeakerVoice],
        request: GenerateRequest,
    ) -> GenerateResult:
        """``<|speaker:n|>`` turns; upstream tags reference ``n`` as speaker ``n``.
        https://github.com/fishaudio/fish-speech (generate_long)
        """
        if not all(v.ref_text for v in voices):
            raise RuntimeError("Every speaker's saved voice needs a transcript")
        text = "".join(f"<|speaker:{speaker}|>{line}" for speaker, line in turns)
        references = [
            reference
            for speaker, v in enumerate(voices)
            for reference in self._clip_references(
                [(v.voice_id, v.ref_text), *v.extra_clips], speaker
            )
        ]
        return self._render(text, references, request)

    def _clip_references(self, clips: list, speaker: int) -> list:
        """Upstream tags untagged reference ``n`` as speaker ``n``, so further clips of one
        speaker need the tag written out.
        """
        if len(clips) == 1 and speaker == 0:
            return [self._reference(*clips[0])]
        return [self._reference(path, f"<|speaker:{speaker}|>{text}") for path, text in clips]

    def _reference(self, path: str, ref_text: str):
        """Upstream's reference entry for one clip and its transcript."""
        from fish_speech.utils.schema import ServeReferenceAudio

        # Pre-clean the reference but skip loudness normalization — Fish's DAC encoder is
        # amplitude-aware and forcing an arbitrary RMS target appears to flatten subtle
        # timbre cues. Upstream's webui tooltip recommends 5-10 s of reference; cap at
        # 15 s so we have headroom without spending the LLM's prompt budget.
        cleaned_path = prepare_reference_to_file(
            Path(path), 44100, max_seconds=15, normalize_loudness=False
        )
        return ServeReferenceAudio(audio=cleaned_path.read_bytes(), text=ref_text)

    def _infer(self, text: str, references: list, request: GenerateRequest, *, streaming: bool):
        """The engine's results for this request; errors are raised."""
        from fish_speech.utils.schema import ServeTTSRequest

        if not self._loaded or self._engine is None:
            raise RuntimeError("Fish Speech is not loaded")

        # Defaults aligned with upstream Fish webui (tools/webui/__init__.py):
        # chunk_length=300, top_p=0.8, repetition_penalty=1.1, temperature=0.8.
        # Our previous temperature=0.7 fell outside the upstream slider range
        # (0.7-1.0) and the default chunk_length=200 produces shorter
        # iterative-prompt chunks (more boundary stitching), both of which can
        # erode speaker similarity on S2-Pro.
        tts_kwargs: dict[str, Any] = {
            "text": text,
            "references": references,
            "chunk_length": int(request.extra.get("chunk_length", 300)),
            "max_new_tokens": int(request.extra.get("max_new_tokens", 1024)),
            "temperature": float(request.extra.get("temperature", 0.8)),
            "top_p": float(request.extra.get("top_p", 0.8)),
            "repetition_penalty": float(request.extra.get("repetition_penalty", 1.1)),
            "format": "wav",
            "streaming": streaming,
            "use_memory_cache": "on",
        }
        seed = request.extra.get("seed")
        if seed is not None:
            tts_kwargs["seed"] = int(seed)

        for result in self._engine.inference(ServeTTSRequest(**tts_kwargs)):
            if result.code == "error":
                raise RuntimeError(f"Fish Speech generation error: {result.error}")
            yield result

    @staticmethod
    def _at_speed(audio: np.ndarray, speed: float) -> np.ndarray:
        """The engine has no speed setting, so the audio is time-stretched."""
        if not speed or abs(speed - 1.0) <= 1e-3:
            return audio
        import librosa

        return librosa.effects.time_stretch(audio, rate=speed)

    def _render(self, text: str, references: list, request: GenerateRequest) -> GenerateResult:
        import soundfile as sf

        # Collect audio segments from the generator
        # InferenceResult: code="header"|"segment"|"final"|"error"
        #                  audio=(sample_rate, np.ndarray) or None
        audio_segments: list[np.ndarray] = []
        sample_rate = 44100

        for result in self._infer(text, references, request, streaming=False):
            if result.code == "header" and result.audio:
                sample_rate = result.audio[0]
            elif result.code in ("segment", "final") and result.audio:
                sr, audio_data = result.audio
                sample_rate = sr
                if isinstance(audio_data, np.ndarray) and audio_data.size > 0:
                    audio_segments.append(audio_data)

        if not audio_segments:
            raise RuntimeError("Fish Speech generated no audio output")

        # Concatenate all segments
        full_audio = np.concatenate(audio_segments)
        if full_audio.dtype != np.float32:
            full_audio = full_audio.astype(np.float32)

        full_audio = self._at_speed(full_audio, request.speed)

        duration = len(full_audio) / sample_rate

        buf = io.BytesIO()
        sf.write(buf, full_audio, sample_rate, format="WAV")
        audio_bytes = buf.getvalue()

        return GenerateResult(
            audio_bytes=audio_bytes,
            sample_rate=sample_rate,
            duration_seconds=duration,
            format="wav",
        )

    def clone_voice(self, audio_path: str, name: str = "") -> dict:  # noqa: ARG002  # base class signature
        """Fish Speech performs zero-shot cloning at inference time.

        No separate embedding extraction needed — the reference audio path
        is stored and passed at generation time.
        """
        ref_path = Path(audio_path)
        if not ref_path.exists():
            raise FileNotFoundError(f"Reference audio not found: {audio_path}")

        return {
            "model_id": self.model_id,
            "reference_audio_path": audio_path,
            "cloning_method": "zero_shot",
        }
