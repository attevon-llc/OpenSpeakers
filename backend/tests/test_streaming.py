"""CosyVoice, Parler and Fish hand out audio while they generate."""

from __future__ import annotations

import base64
import types
import wave
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest

from app.models import cosyvoice, fish_speech, parler_tts
from app.models.base import GenerateRequest
from app.tasks import synthesis
from tests.test_model_calls import _module, _Torch

ONE = np.full(100, 0.5, np.float32)
PCM = (ONE * 32767).astype(np.int16).tobytes()


class _Tensor:
    def __init__(self, samples: np.ndarray) -> None:
        self.samples = samples

    def cpu(self):
        return self

    def numpy(self):
        return self.samples


def test_the_stream_carries_the_models_own_sample_rate() -> None:
    class Model:
        supports_streaming = True
        stream_sample_rate = 44100

        def stream_generate(self, _request):
            yield b"\x00\x01" * 44100

    events: list[dict] = []
    audio, seconds, _format = synthesis.run(
        Model(),
        [synthesis.Call(0, GenerateRequest(text="a"))],
        publish=events.append,
        part_done=lambda *_a: None,
    )
    assert events[0]["sample_rate"] == 44100
    assert len(base64.b64decode(events[0]["chunk_data"])) == 88200
    assert seconds == 1.0
    with wave.open(BytesIO(audio)) as wav:
        assert wav.getframerate() == 44100


@pytest.mark.parametrize(("speed", "streamed"), [(1.0, True), (1.5, False)])
def test_cosyvoice_streams_unless_the_speed_changes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, speed: float, streamed: bool
) -> None:
    calls: list[dict] = []

    class Engine:
        def inference_zero_shot(self, _text, **kwargs):
            calls.append(kwargs)
            yield {"tts_speech": _Tensor(ONE[None, :])}

    _Torch(monkeypatch)
    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"x")
    monkeypatch.setattr(cosyvoice, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    model = cosyvoice.CosyVoice2Model()
    model._model, model._loaded = Engine(), True
    request = GenerateRequest(
        text="hi", voice_id=str(reference), speed=speed, extra={"ref_text": "hello"}
    )

    assert list(model.stream_generate(request)) == [PCM]
    assert calls[0]["stream"] is streamed
    assert model.stream_sample_rate == 24000


def test_fish_yields_each_segment_as_the_engine_finishes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list = []

    class Engine:
        def inference(self, request):
            requests.append(request)
            for code in ("header", "segment", "segment", "final"):
                audio = (44100, ONE)
                yield types.SimpleNamespace(code=code, audio=audio, error=None)

    _module(monkeypatch, "soundfile")
    _module(monkeypatch, "fish_speech")
    _module(monkeypatch, "fish_speech.utils")
    _module(monkeypatch, "fish_speech.utils.schema", ServeTTSRequest=types.SimpleNamespace)
    model = fish_speech.FishSpeechModel()
    model._engine, model._loaded = Engine(), True

    assert list(model.stream_generate(GenerateRequest(text="hi"))) == [PCM, PCM]
    assert requests[0].streaming is True
    assert model.stream_sample_rate == 44100


def _parler(monkeypatch: pytest.MonkeyPatch, generate):
    class Streamer:
        def __init__(self, _model, device, play_steps) -> None:
            self.chunks: list = []
            self.done = False
            assert (device, play_steps) == ("cpu", 43)

        def on_finalized_audio(self, audio, stream_end=False) -> None:
            self.chunks.append(audio)
            self.done = stream_end

        def __iter__(self):
            import time

            while not (self.done and not self.chunks):
                if self.chunks:
                    yield self.chunks.pop(0)
                else:
                    time.sleep(0.001)

    _module(monkeypatch, "parler_tts", ParlerTTSStreamer=Streamer)
    model = parler_tts.ParlerTTSModel()
    frames = types.SimpleNamespace(frame_rate=86)
    model._model = types.SimpleNamespace(
        generate=generate, audio_encoder=types.SimpleNamespace(config=frames)
    )
    ids = types.SimpleNamespace(to=lambda _device: "ids")
    model._tokenizer = lambda *_a, **_k: types.SimpleNamespace(input_ids=ids)
    model._loaded, model._device = True, "cpu"
    return model


def test_parler_streams_from_its_generation_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    def generate(**kwargs) -> None:
        kwargs["streamer"].on_finalized_audio(ONE)
        kwargs["streamer"].on_finalized_audio(ONE, stream_end=True)

    model = _parler(monkeypatch, generate)
    assert list(model.stream_generate(GenerateRequest(text="hi"))) == [PCM, PCM]


def test_parler_raises_what_the_generation_thread_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    def generate(**_kwargs) -> None:
        raise RuntimeError("out of memory")

    model = _parler(monkeypatch, generate)
    with pytest.raises(RuntimeError, match="out of memory"):
        list(model.stream_generate(GenerateRequest(text="hi")))


def test_the_registry_offers_streaming_for_all_three() -> None:
    from app.core.registry import get_registry

    models = get_registry()
    for model_id in ("cosyvoice-2", "parler-tts", "fish-speech-s2"):
        assert models[model_id].supports_streaming
