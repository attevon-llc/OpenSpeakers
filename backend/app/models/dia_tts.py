"""Dia 1.6B — multi-speaker dialogue TTS with [S1]/[S2] tags.

Unique capability: dialogue generation with alternating speakers.
Nonverbal sounds are listed in configs/models.yaml.
Install: pip install dia-tts  (or from git: nari-labs/dia)
HuggingFace: nari-labs/Dia-1.6B
"""

from __future__ import annotations

import io
import logging
import re
import wave
from dataclasses import replace

from app.models._pcm import pcm16
from app.models.base import GenerateRequest, GenerateResult, SpeakerVoice, TTSModelBase

logger = logging.getLogger(__name__)

SAMPLE_RATE = 44100


class DiaTTSModel(TTSModelBase):
    model_id = "dia-1b"
    model_name = "Dia 1.6B"
    description = (
        "Nari Labs Dia 1.6B — dialogue TTS with [S1]/[S2] speaker tags and nonverbal sounds"
    )
    supports_voice_cloning = True
    requires_transcript = True
    supports_streaming = False
    supports_speed = False
    supported_languages = ["en"]
    hf_repo = "nari-labs/Dia-1.6B-0626"
    vram_gb_estimate = 10.0
    supports_dialogue = True
    dialogue_format = "dia"
    help_text = (
        "Two-speaker dialogue with [S1]/[S2] tags and nonverbal sounds such as (laughs) and "
        "(sighs). "
        "Voice cloning requires a transcript of the reference audio. "
        "Slow generation (~30s). English only. ~10 GB VRAM."
    )

    def __init__(self) -> None:
        self._model = None

    def load(self, device: str = "cuda") -> None:
        logger.info("Loading Dia 1.6B on %s", device)
        # Dia's ``load_audio`` calls ``torchaudio.load(path)`` which on
        # torchaudio 2.10 routes through TorchCodec; the worker image doesn't
        # bundle TorchCodec so the call raises ImportError and kills every
        # voice-clone job. Monkey-patch the method to use soundfile directly.
        import io as _io
        from pathlib import Path as _Path

        import soundfile as _sf
        import torch as _torch
        from dia.model import Dia

        def _load_audio_patched(self_dia, audio_path):
            """soundfile-based replacement for Dia.load_audio.

            Mirrors the upstream method exactly except it reads with soundfile
            instead of ``torchaudio.load`` (which routes to TorchCodec on
            torchaudio 2.10+). Returns DAC codebook indices via ``self._encode``,
            shape (T, C).
            """
            if self_dia.dac_model is None:
                raise RuntimeError(
                    "DAC model is required for loading audio prompts but was not loaded."
                )
            target_sr = 44100  # Dia's DEFAULT_SAMPLE_RATE
            if isinstance(audio_path, (bytes, bytearray)):
                src = _io.BytesIO(audio_path)
            elif isinstance(audio_path, str) and not _Path(audio_path).exists():
                src = _io.BytesIO(audio_path.encode("latin1"))
            else:
                src = audio_path
            wav, sr = _sf.read(src, dtype="float32", always_2d=True)
            audio = _torch.from_numpy(wav.T)  # (channels, samples)
            if sr != target_sr:
                import torchaudio.functional as _F  # noqa: N812  # torchaudio convention

                audio = _F.resample(audio, sr, target_sr)
            if audio.shape[0] > 1:
                audio = audio.mean(dim=0, keepdim=True)
            return self_dia._encode(audio.to(self_dia.device))

        Dia.load_audio = _load_audio_patched

        self._model = Dia.from_pretrained("nari-labs/Dia-1.6B-0626", compute_dtype="float16")
        self._loaded = True
        logger.info("Dia 1.6B loaded")

    def unload(self) -> None:
        self._model = None
        self._loaded = False
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def generate_dialogue(
        self,
        turns: list[tuple[int, str]],
        voices: list[SpeakerVoice],
        request: GenerateRequest,
    ) -> GenerateResult:
        """Dia's own two-speaker form, unprompted or prompted by one clip of both speakers.
        Two different saved voices go turn by turn instead.
        """
        if len(voices) > 1:
            raise ValueError("Dia takes one reference clip per call")
        lines: list[str] = []
        previous = None
        for speaker, text in turns:
            # Upstream asks for alternating tags, so one speaker's turns are merged.
            lines.append(text if speaker == previous else f"[S{speaker + 1}] {text}")
            previous = speaker
        request = replace(request, text=" ".join(lines), voice_id=None)
        if voices:
            extra = {**request.extra, "ref_text": voices[0].ref_text}
            request = replace(request, voice_id=voices[0].voice_id, extra=extra)
        return self.generate(request)

    def generate(self, request: GenerateRequest) -> GenerateResult:
        if not self._loaded or self._model is None:
            raise RuntimeError("Dia 1.6B is not loaded")

        from pathlib import Path

        import numpy as np

        from app.models._ref_audio import prepare_reference_to_file

        # Cloning is requested when voice_id is a path to an existing audio file.
        voice_id = request.voice_id
        is_cloning = bool(voice_id and Path(voice_id).exists())

        # Sampler params (apply to both cloning and non-cloning paths).
        cfg_scale = float(request.extra.get("cfg_scale", 4.0))
        temperature = float(request.extra.get("temperature", 1.8))
        top_p = float(request.extra.get("top_p", 0.90))
        cfg_filter_top_k = int(request.extra.get("cfg_filter_top_k", 50))
        use_torch_compile = bool(request.extra.get("use_torch_compile", False))
        max_tokens = int(request.extra.get("max_tokens", 3072))
        # Without a seed an unprompted call invents new voices each time.
        if "seed" in request.extra:
            import torch

            torch.manual_seed(int(request.extra["seed"]))

        if is_cloning:
            ref_text = (request.extra.get("ref_text") or "").strip()
            if not ref_text:
                raise RuntimeError(
                    "Dia voice cloning requires a transcript of the reference audio. "
                    "Edit the voice profile and add 'reference_text'."
                )

            # Upstream: 5-10 s of reference audio gives the best results.
            cleaned_path = prepare_reference_to_file(voice_id, SAMPLE_RATE, max_seconds=10)

            # Per upstream example/voice_clone.py: prepend the transcript of the
            # reference audio (with speaker tag) before the new text, and pass
            # the reference WAV via audio_prompt=.
            prefix = ref_text if ref_text.startswith("[S") else f"[S1] {ref_text}"
            gen_text = (
                request.text if request.text.strip().startswith("[S") else f"[S1] {request.text}"
            )
            # Upstream README: end on the second-to-last speaker's tag, or the end suffers.
            last_tag = re.findall(r"\[S[12]\]", gen_text)[-1]
            closing_tag = "[S2]" if last_tag == "[S1]" else "[S1]"
            # Upstream README: tags must alternate. When the reference's speaker carries on,
            # repeating the tag loses the cloned voice in some calls.
            gen_text = gen_text.strip().removeprefix(re.findall(r"\[S[12]\]", prefix)[-1]).lstrip()
            full_text = f"{prefix} {gen_text} {closing_tag}"

            audio = self._model.generate(
                full_text,
                audio_prompt=str(cleaned_path),
                max_tokens=max_tokens,
                use_torch_compile=use_torch_compile,
                verbose=False,
                cfg_scale=cfg_scale,
                temperature=temperature,
                top_p=top_p,
                cfg_filter_top_k=cfg_filter_top_k,
            )
        else:
            text = request.text
            if not text.strip().startswith("[S"):
                text = f"[S1] {text}"

            audio = self._model.generate(
                text,
                max_tokens=max_tokens,
                use_torch_compile=use_torch_compile,
                verbose=False,
                cfg_scale=cfg_scale,
                temperature=temperature,
                top_p=top_p,
                cfg_filter_top_k=cfg_filter_top_k,
            )

        if hasattr(audio, "numpy"):
            audio = audio.numpy()

        # Upstream returns only the new speech, never the reference: nothing to cut off.
        sr = SAMPLE_RATE

        frames = audio.tobytes() if audio.dtype == np.int16 else pcm16(audio)

        duration = len(audio) / sr

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(frames)
        buf.seek(0)

        return GenerateResult(
            audio_bytes=buf.getvalue(),
            sample_rate=sr,
            duration_seconds=duration,
            format="wav",
        )

    def clone_voice(self, audio_path: str, name: str = "") -> dict:  # noqa: ARG002  # base class signature
        """Dia uses reference audio for voice conditioning."""
        from pathlib import Path

        if not Path(audio_path).exists():
            raise FileNotFoundError(f"Reference audio not found: {audio_path}")
        return {"reference_audio_path": audio_path, "model": self.model_id}
