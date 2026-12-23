"""What each model class hands to its library, with the library faked."""

from __future__ import annotations

import io
import pickle
import sys
import types
import wave
from pathlib import Path

import numpy as np
import pytest

from app.models import cosyvoice, dia_tts, f5_tts, qwen3_tts, vibevoice
from app.models._pcm import pcm16
from app.models.base import GenerateRequest


def _module(monkeypatch: pytest.MonkeyPatch, name: str, **attrs) -> None:
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    monkeypatch.setitem(sys.modules, name, module)


class _Torch:
    """The few torch calls the classes make."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.seeds: list[int] = []
        _module(
            monkeypatch,
            "torch",
            manual_seed=self.seeds.append,
            cuda=types.SimpleNamespace(is_available=lambda: False),
            cat=lambda parts, dim: np.concatenate(parts, axis=dim),
            Tensor=type("Tensor", (), {}),
        )


class _Wave:
    """A tensor as far as saving it goes."""

    def __init__(self, samples: np.ndarray) -> None:
        self.shape = samples.shape

    def cpu(self):
        return self

    def numpy(self) -> np.ndarray:
        return np.zeros(self.shape, dtype=np.float32)


def test_f5_remove_silence_goes_through_the_library(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import soundfile as sf

    calls: list[dict] = []

    class Engine:
        def infer(self, **kwargs):
            calls.append(kwargs)
            samples = np.zeros(24000, dtype=np.float32)
            if kwargs.get("file_wave"):
                # Upstream writes the file and cuts the silence out of it, not out of ``samples``.
                sf.write(kwargs["file_wave"], samples[:2400], 24000)
            return samples, 24000, None

    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"x")
    monkeypatch.setattr(f5_tts, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    model = f5_tts.F5TTSModel()
    model._model, model._loaded = Engine(), True

    result = model.generate(
        GenerateRequest(text="hi", voice_id=str(reference), extra={"remove_silence": True})
    )

    assert result.duration_seconds == pytest.approx(0.1)
    assert calls[0]["remove_silence"] is True


def _cosyvoice(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    calls: list[tuple[str, tuple, dict]] = []

    class Engine:
        sample_rate = 24000

        def __getattr__(self, name: str):
            def call(*args, **kwargs):
                calls.append((name, args, kwargs))
                yield {"tts_speech": np.zeros((1, 240), dtype=np.float32)}

            return call

    _Torch(monkeypatch)
    _module(monkeypatch, "torch", cat=lambda _parts, **_kwargs: _Wave(np.zeros((1, 240))))
    _module(monkeypatch, "torchaudio", save=lambda *_a, **_k: None)
    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"x")
    monkeypatch.setattr(cosyvoice, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    model = cosyvoice.CosyVoice2Model()
    model._model, model._loaded = Engine(), True
    return model, str(reference), calls


def test_cosyvoice_instruction_ends_the_prompt_and_speed_is_passed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model, reference, calls = _cosyvoice(monkeypatch, tmp_path)

    model.generate(
        GenerateRequest(text="hi", voice_id=reference, speed=1.5, extra={"instruct": "softly"})
    )

    name, args, kwargs = calls[0]
    assert (name, args[1], kwargs["speed"]) == ("inference_instruct2", "softly<|endofprompt|>", 1.5)


def test_cosyvoice_cross_lingual_needs_no_transcript(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model, reference, calls = _cosyvoice(monkeypatch, tmp_path)
    extra = {"cross_lingual": True, "ref_text": "words"}

    model.generate(GenerateRequest(text="hi", voice_id=reference, extra=extra))

    assert [name for name, _, _ in calls] == ["inference_cross_lingual"]


def test_qwen3_passes_sampling_settings_and_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def speak(**kwargs):
        seen.update(kwargs)
        return [np.zeros(240, dtype=np.float32)], 24000

    torch = _Torch(monkeypatch)
    model = qwen3_tts.Qwen3TTSModel()
    model._custom_voice_model = types.SimpleNamespace(generate_custom_voice=speak)
    model._loaded = True
    extra = {"temperature": 0.5, "top_p": 0.9, "top_k": 20, "auto_language": True, "seed": 7}

    model.generate(GenerateRequest(text="hi", voice_id="Ryan", extra=extra))

    assert (seen["temperature"], seen["top_p"], seen["top_k"]) == (0.5, 0.9, 20)
    assert seen["language"] == "Auto"
    assert "max_new_tokens" not in seen  # unset settings keep the model's own
    assert torch.seeds == [7]


def test_orpheus_speaks_tara_with_the_chosen_limits() -> None:
    from app.models.orpheus import OrpheusTTSModel

    seen: dict = {}

    def speak(**kwargs):
        seen.update(kwargs)
        return [b"\0\0" * 240]

    model = OrpheusTTSModel()
    model._model, model._loaded = types.SimpleNamespace(generate_speech=speak), True
    extra = {"repetition_penalty": 1.5, "max_tokens": 600}

    model.generate(GenerateRequest(text="hi", voice_id="tara", extra=extra))

    assert (seen["voice"], seen["repetition_penalty"], seen["max_tokens"]) == ("tara", 1.5, 600)
    assert seen["top_p"] == 0.8


def test_orpheus_engine_fits_under_a_memory_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.models.orpheus import MAX_MODEL_LEN, OrpheusTTSModel

    seen: dict = {}

    class Engine:
        def __init__(self, **_kwargs) -> None:
            self.model_name, self.dtype = "m", "bfloat16"
            self._setup_engine()
            self.engine = types.SimpleNamespace(generate=None)

    moved: list[str] = []
    decoder = types.SimpleNamespace(
        model=types.SimpleNamespace(to=moved.append), tokens_decoder=None
    )
    cuda = types.SimpleNamespace(
        is_available=lambda: True, current_device=lambda: 1, mem_get_info=lambda: (0, 1)
    )
    _module(monkeypatch, "torch", cuda=cuda)
    _module(monkeypatch, "orpheus_tts", OrpheusModel=Engine, decoder=decoder)
    _module(monkeypatch, "orpheus_tts.engine_class", OrpheusModel=Engine)
    _module(
        monkeypatch,
        "vllm",
        AsyncEngineArgs=lambda **kwargs: seen.update(kwargs),
        AsyncLLMEngine=types.SimpleNamespace(from_engine_args=lambda _args: None),
    )

    OrpheusTTSModel().load()

    assert seen["max_model_len"] == MAX_MODEL_LEN == 8192
    # The decoder thread must be told the card by number: "cuda" there means card 0.
    assert moved == [decoder.snac_device] == ["cuda:1"]


@pytest.mark.parametrize(
    ("voice", "extra", "lang_code", "spoken"),
    [
        ("bm_george", {}, "b", "bm_george"),
        ("en-female-2", {}, "b", "bf_emma"),
        ("af_heart", {"blend_voice": "af_bella"}, "a", "af_heart,af_bella"),
    ],
)
def test_kokoro_accent_and_blend(
    monkeypatch: pytest.MonkeyPatch, voice: str, extra: dict, lang_code: str, spoken: str
) -> None:
    from app.models.kokoro import KokoroModel

    used: list[tuple[str, str]] = []

    class Pipeline:
        model = None

        def __init__(self, lang_code: str, **_kwargs) -> None:
            self.lang_code = lang_code

        def __call__(self, _text, voice: str, **_kwargs):
            used.append((self.lang_code, voice))
            yield "", "", np.zeros(240, dtype=np.float32)

    _module(monkeypatch, "kokoro", KPipeline=Pipeline)
    model = KokoroModel()
    model._pipelines, model._loaded = {"a": Pipeline("a")}, True

    model.generate(GenerateRequest(text="hi", voice_id=voice, extra=extra))

    assert used == [(lang_code, spoken)]


def test_parler_named_speaker_becomes_its_description() -> None:
    from app.models.parler_tts import describe_voice

    assert describe_voice("Jon").startswith("Jon's voice")
    assert describe_voice("warm-female").startswith("A warm")
    assert describe_voice("a gruff old sailor") == "a gruff old sailor"


def test_dia_passes_the_length_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.models.dia_tts import DiaTTSModel

    seen: dict = {}

    def speak(_text, **kwargs):
        seen.update(kwargs)
        return np.zeros(441, dtype=np.float32)

    _Torch(monkeypatch)
    model = DiaTTSModel()
    model._model, model._loaded = types.SimpleNamespace(generate=speak), True

    model.generate(GenerateRequest(text="hi", extra={"max_tokens": 1000}))

    assert seen["max_tokens"] == 1000


def _dia_clone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, output: np.ndarray):
    """Run one cloning request against a fake Dia; returns (text it was given, result)."""
    import soundfile as sf

    from app.models import _ref_audio
    from app.models.dia_tts import DiaTTSModel

    seen: list[str] = []

    def speak(full_text, **_kwargs):
        seen.append(full_text)
        return output

    reference = tmp_path / "ref.wav"
    sf.write(reference, np.zeros(44100 * 2, dtype=np.float32), 44100)
    monkeypatch.setattr(_ref_audio, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    _Torch(monkeypatch)
    model = DiaTTSModel()
    model._model, model._loaded = types.SimpleNamespace(generate=speak), True
    result = model.generate(
        GenerateRequest(text=text, voice_id=str(reference), extra={"ref_text": "Old words."})
    )
    return seen[0], result


def test_dia_clone_keeps_all_the_new_speech(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Dia already leaves the reference out of what it returns.
    _, result = _dia_clone(monkeypatch, tmp_path, "New words.", np.zeros(441000, dtype=np.float32))

    assert result.duration_seconds == pytest.approx(10.0)


@pytest.mark.parametrize(
    ("text", "sent"),
    [
        ("New words.", "[S1] Old words. New words. [S2]"),
        ("[S1] Hi. [S2] Yes.", "[S1] Old words. Hi. [S2] Yes. [S1]"),
        ("[S2] Hi.", "[S1] Old words. [S2] Hi. [S1]"),
    ],
)
def test_dia_clone_ends_with_the_other_speakers_tag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str, sent: str
) -> None:
    given, _ = _dia_clone(monkeypatch, tmp_path, text, np.zeros(441, dtype=np.float32))

    assert given == sent


def _samples(wav: bytes) -> list[int]:
    with wave.open(io.BytesIO(wav)) as clip:
        return np.frombuffer(clip.readframes(clip.getnframes()), dtype="<i2").tolist()


OVER_RANGE = np.array([1.3, -1.2, 0.5, -0.5], dtype=np.float32)
CLIPPED = [32767, -32767, 16383, -16383]


def test_pcm16_clips_instead_of_wrapping() -> None:
    assert np.frombuffer(pcm16(OVER_RANGE), dtype="<i2").tolist() == CLIPPED


def test_dia_output_over_full_scale_does_not_flip_sign() -> None:
    model = dia_tts.DiaTTSModel()
    model._model = types.SimpleNamespace(generate=lambda *_a, **_k: OVER_RANGE)
    model._loaded = True

    result = model.generate(GenerateRequest(text="hi"))

    assert _samples(result.audio_bytes) == CLIPPED


def test_f5_output_over_full_scale_does_not_flip_sign(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"x")
    monkeypatch.setattr(f5_tts, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    model = f5_tts.F5TTSModel()
    model._model = types.SimpleNamespace(infer=lambda **_k: (OVER_RANGE, 24000, None))
    model._loaded = True

    result = model.generate(
        GenerateRequest(text="hi", voice_id=str(reference), extra={"ref_text": "words"})
    )

    assert _samples(result.audio_bytes) == CLIPPED


class _Planted:
    """Unpickling this writes a file: what a hostile .pt would do."""

    def __init__(self, marker: Path) -> None:
        self.marker = marker

    def __reduce__(self):
        return (Path.write_text, (self.marker, "ran"))


def _unpickling_torch(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    loaded: list[Path] = []

    def load(path, **_kwargs):
        loaded.append(Path(path))
        with open(path, "rb") as file:
            return pickle.load(file)

    _module(monkeypatch, "torch", load=load)
    return loaded


def test_vibevoice_loads_no_file_a_voice_id_points_at(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    marker, planted = tmp_path / "marker", tmp_path / "x.pt"
    planted.write_bytes(pickle.dumps(_Planted(marker)))
    monkeypatch.setattr(vibevoice, "VIBEVOICE_VOICES_DIR", tmp_path / "presets")
    loaded = _unpickling_torch(monkeypatch)
    model = vibevoice.VibeVoiceModel()
    model._device = "cpu"

    for voice_id in (str(planted), str(tmp_path / "x")):
        assert model._resolve_voice(voice_id) is None

    assert loaded == []
    assert not marker.exists()


def test_vibevoice_every_builtin_voice_loads_its_preset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(vibevoice, "VIBEVOICE_VOICES_DIR", tmp_path)
    for name in vibevoice.BUILTIN_VOICES.values():
        (tmp_path / f"{name}.pt").write_bytes(pickle.dumps(name))
    _unpickling_torch(monkeypatch)
    model = vibevoice.VibeVoiceModel()
    model._device = "cpu"

    for voice_id, name in vibevoice.BUILTIN_VOICES.items():
        assert model._resolve_voice(voice_id) == name
