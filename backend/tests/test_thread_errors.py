"""An engine that generates on its own thread must fail the job there too, not hang it.

The fakes keep the thread and queue structure of orpheus-speech 0.1.0 and of CosyVoice's
``CosyVoiceModel.tts``: neither ends its stream when the producing thread raises.
"""

from __future__ import annotations

import asyncio
import queue
import sys
import threading
import time
import types

import pytest

from app.models.base import GenerateRequest
from app.models.orpheus import OrpheusTTSModel
from tests.fakes import FakeRedis
from tests.test_residency import Rig


def _module(monkeypatch: pytest.MonkeyPatch, name: str, **attrs) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    monkeypatch.setitem(sys.modules, name, module)
    return module


def _threaded(agen_factory):
    """The library's bridge: a thread fills a queue, the caller drains it until None."""
    items: queue.Queue = queue.Queue()

    async def produce() -> None:
        async for item in agen_factory():
            items.put(item)
        items.put(None)

    threading.Thread(target=lambda: asyncio.run(produce()), daemon=True).start()
    while (item := items.get()) is not None:
        yield item


def _orpheus(monkeypatch: pytest.MonkeyPatch, *, broken: str) -> OrpheusTTSModel:
    async def engine_generate(**_kwargs):
        if broken == "engine":
            raise RuntimeError("engine broke")
        yield b"\0\0" * 240

    async def tokens_decoder(tokens):
        async for token in tokens:
            if broken == "decoder":
                raise RuntimeError("decoder broke")
            yield token

    decoder = types.SimpleNamespace(
        model=types.SimpleNamespace(to=lambda _device: None), tokens_decoder=tokens_decoder
    )

    class Engine:
        def __init__(self, **_kwargs) -> None:
            self.engine = types.SimpleNamespace(generate=engine_generate, shutdown=lambda: None)

        def generate_speech(self, **kwargs):
            def tokens():
                yield from _threaded(lambda: self.engine.generate(**kwargs))

            async def token_gen():
                for token in tokens():
                    yield token

            # Looked up at call time, as the library does with its module global.
            return _threaded(lambda: decoder.tokens_decoder(token_gen()))

    cuda = types.SimpleNamespace(is_available=lambda: False)
    _module(monkeypatch, "torch", cuda=cuda)
    _module(monkeypatch, "orpheus_tts", OrpheusModel=Engine, decoder=decoder)
    _module(monkeypatch, "orpheus_tts.engine_class", OrpheusModel=Engine)
    _module(monkeypatch, "vllm", AsyncEngineArgs=dict, AsyncLLMEngine=None)
    return OrpheusTTSModel()


def _error_of(monkeypatch: pytest.MonkeyPatch, call) -> BaseException | None:
    """What ``call`` raised; fails the test if it is still running after five seconds."""
    raised: list[BaseException] = []
    thread = threading.Thread(target=call, daemon=True)

    def note(args) -> None:
        if args.thread is thread:
            raised.append(args.exc_value)

    monkeypatch.setattr(threading, "excepthook", note)
    thread.start()
    thread.join(5)
    assert not thread.is_alive(), "generation hung"
    return raised[0] if raised else None


@pytest.mark.parametrize("broken", ["decoder", "engine"])
def test_orpheus_thread_error_fails_the_job_and_frees_the_gpu(
    monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    model = _orpheus(monkeypatch, broken=broken)
    rig = Rig(
        [],
        FakeRedis(),
        threading.Lock(),
        ids=("orpheus-3b",),
        classes={"orpheus-3b": lambda: model},
    )

    def job() -> None:
        with rig.manager.session("orpheus-3b", hostname="me") as loaded:
            loaded.generate(GenerateRequest(text="hi"))

    assert str(_error_of(monkeypatch, job)) == f"{broken} broke"
    assert rig.lock_log == ["acquire", "release"]


def test_orpheus_after_a_failure_generates_again(monkeypatch: pytest.MonkeyPatch) -> None:
    failing = _orpheus(monkeypatch, broken="decoder")
    failing.load()
    assert _error_of(monkeypatch, lambda: failing.generate(GenerateRequest(text="hi")))

    working = _orpheus(monkeypatch, broken="")
    working.load()
    assert _error_of(monkeypatch, lambda: working.generate(GenerateRequest(text="hi"))) is None


class _CosyVoiceCore:
    """``tts`` polls for tokens until ``llm_job`` sets the end flag."""

    def __init__(self) -> None:
        self.llm_end_dict: dict[str, bool] = {}

    def llm_job(self, _uuid: str) -> None:
        raise RuntimeError("llm broke")

    def tts(self):
        self.llm_end_dict["u"] = False
        threading.Thread(target=self.llm_job, args=("u",), daemon=True).start()
        while not self.llm_end_dict["u"]:
            time.sleep(0.01)
        yield {"tts_speech": None}


def test_cosyvoice_llm_thread_error_fails_the_job(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from app.models import cosyvoice

    class Engine:
        def __init__(self, _path: str) -> None:
            self.model = _CosyVoiceCore()

        def inference_cross_lingual(self, *_args, **_kwargs):
            return self.model.tts()

    _module(monkeypatch, "torch", cuda=types.SimpleNamespace(is_available=lambda: False))
    _module(monkeypatch, "cosyvoice")
    _module(monkeypatch, "cosyvoice.cli")
    _module(monkeypatch, "cosyvoice.cli.cosyvoice", CosyVoice2=Engine)
    monkeypatch.setattr(cosyvoice, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    reference = tmp_path / "ref.wav"
    reference.write_bytes(b"x")
    model = cosyvoice.CosyVoice2Model()
    model._resolve_model_path = lambda: "model"
    model.load()
    request = GenerateRequest(text="hi", voice_id=str(reference), extra={"cross_lingual": True})

    assert (
        str(_error_of(monkeypatch, lambda: list(model._speak(request, stream=True)))) == "llm broke"
    )
