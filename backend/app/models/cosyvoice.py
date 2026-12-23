"""CosyVoice 2.0 — 150ms latency, MOS 5.53, multi-mode TTS.

Install: pip install cosyvoice2  (or clone FunAudioLLM/CosyVoice repo)
HuggingFace: FunAudioLLM/CosyVoice2-0.5B
"""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

from app.models._pcm import pcm16
from app.models._ref_audio import check_length, prepare_reference_to_file
from app.models.base import GenerateRequest, GenerateResult, TTSModelBase

logger = logging.getLogger(__name__)


class CosyVoice2Model(TTSModelBase):
    model_id = "cosyvoice-2"
    model_name = "CosyVoice 2.0"
    description = "FunAudioLLM CosyVoice 2.0 — zero-shot cloning, style instructions"
    supports_voice_cloning = True
    supports_streaming = True
    supports_speed = True
    supported_languages = ["en", "zh", "ja", "ko", "fr", "de", "es", "it", "ru"]
    hf_repo = "FunAudioLLM/CosyVoice2-0.5B"
    vram_gb_estimate = 5.0
    help_text = (
        "Zero-shot cloning from a reference clip, with style instructions and tags such as "
        "[laughter] and <strong>. Multilingual, also across languages. ~5 GB VRAM."
    )

    def __init__(self) -> None:
        self._model: Any = None
        # Cache of voice_id -> bool, populated on first generation for that
        # profile when no ref_text is available. Keyed by stable id (the
        # voice_id path is effectively the profile id). Cleared on unload().
        self._zero_shot_spk_cache: dict[str, bool] = {}
        self._llm_errors: list[Exception] = []

    _HF_MODEL_ID = "FunAudioLLM/CosyVoice2-0.5B"

    def _resolve_model_path(self) -> str:
        """Resolve model to a local directory path (HF hub cache or explicit override).

        CosyVoice2.__init__ skips snapshot_download when os.path.exists(model_dir)
        is True, so passing the resolved local path avoids any network call.
        """
        import os

        override = os.environ.get("COSYVOICE_MODEL_PATH")
        if override and Path(override).is_dir():
            return override

        # Find the model in the HF hub cache
        try:
            from huggingface_hub import snapshot_download

            return snapshot_download(self._HF_MODEL_ID)
        except Exception:
            pass

        return self._HF_MODEL_ID

    def load(self, device: str = "cuda") -> None:
        logger.info("Loading CosyVoice 2.0 on %s", device)

        # Resolve to local HF cache path so CosyVoice2 skips its modelscope download
        # (CosyVoice2.__init__ only calls snapshot_download if the path doesn't exist)
        model_path = self._resolve_model_path()
        logger.info("CosyVoice 2.0 model path: %s", model_path)

        from cosyvoice.cli.cosyvoice import CosyVoice2

        self._model = CosyVoice2(model_path)
        self._end_stream_on_llm_error(self._model.model)
        self._loaded = True
        logger.info("CosyVoice 2.0 loaded from %s", model_path)

    def _end_stream_on_llm_error(self, core) -> None:
        """Upstream runs the LLM on a thread and polls until that sets the end flag, which an
        error skips: the streaming loop would then spin forever with the GPU lease held."""
        llm_job = core.llm_job

        def guarded(*args, **kwargs) -> None:
            try:
                llm_job(*args, **kwargs)
            except Exception as exc:
                self._llm_errors.append(exc)
                core.llm_end_dict[args[-1]] = True  # the job's uuid comes last
                raise

        core.llm_job = guarded

    def unload(self) -> None:
        self._model = None
        self._loaded = False
        # Cached zero-shot speakers reference state inside the model object —
        # invalidate so the next load doesn't think they're still registered.
        self._zero_shot_spk_cache.clear()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    # Bundled reference audio (from CosyVoice repo clone)
    _DEFAULT_ZERO_SHOT_REF = "/opt/cosyvoice/asset/zero_shot_prompt.wav"

    def generate(self, request: GenerateRequest) -> GenerateResult:
        return self._result([chunk["tts_speech"] for chunk in self._speak(request, stream=False)])

    def stream_generate(self, request: GenerateRequest):
        """Upstream can only change the speed of a whole utterance, so that one is not streamed."""
        for chunk in self._speak(request, stream=request.speed == 1.0):
            yield pcm16(chunk["tts_speech"].cpu().numpy())

    def _speak(self, request: GenerateRequest, *, stream: bool):
        """Upstream's chunks for this request."""
        if not self._loaded or self._model is None:
            raise RuntimeError("CosyVoice 2.0 is not loaded")

        import torch

        ref_audio = None
        if request.voice_id and Path(request.voice_id).exists():
            ref_audio = request.voice_id
        elif Path(self._DEFAULT_ZERO_SHOT_REF).exists():
            ref_audio = self._DEFAULT_ZERO_SHOT_REF

        if not ref_audio:
            raise RuntimeError(
                "CosyVoice 2.0 requires a reference audio file. "
                "Pass voice_id pointing to a WAV/MP3 file, or use a cloned voice profile."
            )

        ref_text = (request.extra.get("ref_text") or "").strip()
        instruct_text = request.extra.get("instruct", "")

        # Pre-clean prompt and write a cleaned WAV to disk. CosyVoice's frontend
        # internally calls load_wav(path, 24000) inside _extract_speech_feat, so
        # the prompt MUST be a path-like, not a tensor (passing a tensor here
        # produces "Invalid file: tensor(...)"). We clean at 24 kHz to match
        # the highest internal target rate — cleaning at 16 kHz first (an old
        # bug) silently band-limited the prompt to 8 kHz before the speech-feat
        # extractor up-sampled it back to 24 kHz, destroying timbre. ECAPA
        # cosine vs human ref jumped from 0.04 → 0.70 by raising this to 24 kHz.
        # max_seconds=30: CosyVoice2 zero-shot inference accepts long prompts;
        # upstream examples pass clips up to ~30 s without truncation.
        prompt_wav_path = str(prepare_reference_to_file(ref_audio, 24000, max_seconds=30))

        if "seed" in request.extra:
            torch.manual_seed(int(request.extra["seed"]))
        self._llm_errors.clear()
        try:
            yield from self._infer(
                request, ref_text, instruct_text, prompt_wav_path, ref_audio, stream=stream
            )
        finally:
            # Also over whatever upstream made of the tokens the failed thread left.
            if self._llm_errors:
                raise self._llm_errors[0]

    def _result(self, chunks: list) -> GenerateResult:
        import soundfile as sf
        import torch

        audio = torch.cat(chunks, dim=-1)
        # CosyVoice 2.0 emits at 24 kHz — read the model's own property rather
        # than hardcoding 22050 (was a ~9% pitch-shift bug).
        sr = int(self._model.sample_rate)
        buf = io.BytesIO()
        sf.write(buf, audio.cpu().numpy().T, sr, format="WAV")
        return GenerateResult(buf.getvalue(), sr, audio.shape[-1] / sr, "wav")

    def convert(self, source: str, target: str, request: GenerateRequest) -> GenerateResult:
        """Upstream's inference_vc: the recording's words and timing, the target's voice."""
        if not self._loaded or self._model is None:
            raise RuntimeError("CosyVoice 2.0 is not loaded")
        source = str(prepare_reference_to_file(source, 24000, trim_silence=False))
        check_length(source)  # the speech tokenizer stops at 30 s
        target = str(prepare_reference_to_file(target, 24000, max_seconds=30))
        chunks = self._model.inference_vc(source, target, stream=False, speed=request.speed)
        return self._result([chunk["tts_speech"] for chunk in chunks])

    def _infer(
        self,
        request: GenerateRequest,
        ref_text: str,
        instruct_text: str,
        prompt_wav_path: str,
        ref_audio: str,
        *,
        stream: bool,
    ):
        """The inference mode the request calls for, as upstream's chunk generator."""
        speed = request.speed
        if request.extra.get("cross_lingual") and not instruct_text:
            yield from self._model.inference_cross_lingual(
                request.text, prompt_wav_path, stream=stream, speed=speed
            )
        elif instruct_text:
            # Voice-design mode: shape voice with a natural-language instruction.
            # The instruct path always takes the cleaned prompt directly.
            # Upstream's example ends the instruction with this token.
            if not instruct_text.endswith("<|endofprompt|>"):
                instruct_text += "<|endofprompt|>"
            yield from self._model.inference_instruct2(
                request.text, instruct_text, prompt_wav_path, stream=stream, speed=speed
            )
        elif ref_text:
            # Zero-shot cloning with the user's reference transcript — the
            # default upstream path.
            yield from self._model.inference_zero_shot(
                request.text,
                prompt_text=ref_text,
                prompt_wav=prompt_wav_path,
                stream=stream,
                speed=speed,
            )
        else:
            # No transcript available: use the upstream "saved zero-shot speaker"
            # trick from cosyvoice2_example(). We register the speaker once per
            # voice_id, then call inference_zero_shot with empty text fields and
            # the cached speaker id. If add_zero_shot_spk rejects the empty
            # prompt_text, fall back to passing the prompt_wav directly.
            spk_id = str(request.voice_id or ref_audio)
            registered = False
            if not self._zero_shot_spk_cache.get(spk_id):
                try:
                    self._model.add_zero_shot_spk(
                        prompt_text="",
                        prompt_wav=prompt_wav_path,
                        zero_shot_spk_id=spk_id,
                    )
                    self._zero_shot_spk_cache[spk_id] = True
                    registered = True
                except Exception as exc:  # noqa: BLE001 — we have a fallback path
                    logger.warning(
                        "CosyVoice add_zero_shot_spk failed (%s); falling back to "
                        "direct prompt_wav with empty prompt_text.",
                        exc,
                    )
            else:
                registered = True

            if registered:
                yield from self._model.inference_zero_shot(
                    request.text,
                    "",
                    "",
                    zero_shot_spk_id=spk_id,
                    stream=stream,
                    speed=speed,
                )
            else:
                yield from self._model.inference_zero_shot(
                    request.text,
                    prompt_text="",
                    prompt_wav=prompt_wav_path,
                    stream=stream,
                    speed=speed,
                )

    def clone_voice(self, audio_path: str, name: str = "") -> dict:  # noqa: ARG002  # base class signature
        if not Path(audio_path).exists():
            raise FileNotFoundError(f"Reference audio not found: {audio_path}")
        return {"reference_audio_path": audio_path, "model": self.model_id}
