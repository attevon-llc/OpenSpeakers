"""How much of the card Orpheus lets vLLM take."""

from __future__ import annotations

import sys
from dataclasses import replace
from types import ModuleType, SimpleNamespace

import pytest

from app.core.registry import model_spec
from app.gpu import memory
from app.models import orpheus
from app.models.orpheus import OrpheusTTSModel
from app.models.orpheus_languages import OrpheusFrench

CARD_BYTES = 48e9


def _load(model_class, monkeypatch: pytest.MonkeyPatch, *, cap_gb: float | None, card: float):
    """Load against stand-in libraries; returns the arguments vLLM's engine was given."""
    seen: dict = {}

    class Engine:
        def __init__(self) -> None:
            self.generate = lambda *_args: None

    class Model:
        def __init__(self, model_name: str) -> None:
            self.model_name, self.dtype = model_name, "auto"
            self.engine = self._setup_engine()

        def _setup_engine(self):
            raise AssertionError("load() replaces this")

    package = ModuleType("orpheus_tts")
    package.OrpheusModel = Model
    package.decoder = SimpleNamespace(
        model=SimpleNamespace(to=lambda _device: None), tokens_decoder=lambda *_args: None
    )
    engine_class = ModuleType("orpheus_tts.engine_class")
    engine_class.OrpheusModel = Model
    vllm = ModuleType("vllm")
    vllm.AsyncEngineArgs = lambda **kwargs: seen.update(kwargs)
    vllm.AsyncLLMEngine = SimpleNamespace(from_engine_args=lambda _args: Engine())
    torch = ModuleType("torch")
    torch.cuda = SimpleNamespace(
        is_available=lambda: True,
        current_device=lambda: 0,
        mem_get_info=lambda: (card, card),
    )
    for name, module in (
        ("orpheus_tts", package),
        ("orpheus_tts.engine_class", engine_class),
        ("vllm", vllm),
        ("torch", torch),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(memory, "_cap_gb", cap_gb)
    model_class().load()
    return seen


@pytest.mark.parametrize("model_class", [OrpheusTTSModel, OrpheusFrench])
def test_without_a_cap_vllm_takes_what_the_registry_says(model_class, monkeypatch) -> None:
    args = _load(model_class, monkeypatch, cap_gb=None, card=CARD_BYTES)
    need = model_spec(model_class.model_id).vram_gb
    assert args["gpu_memory_utilization"] == pytest.approx(need * 1e9 / CARD_BYTES)


def test_a_cap_sets_the_share(monkeypatch: pytest.MonkeyPatch) -> None:
    args = _load(OrpheusTTSModel, monkeypatch, cap_gb=24.0, card=CARD_BYTES)
    assert args["gpu_memory_utilization"] == pytest.approx(0.5)


def test_a_small_card_keeps_some_memory_free(monkeypatch: pytest.MonkeyPatch) -> None:
    args = _load(OrpheusTTSModel, monkeypatch, cap_gb=None, card=6e9)
    assert args["gpu_memory_utilization"] == pytest.approx(0.9)


@pytest.mark.parametrize("model_class", [OrpheusTTSModel, OrpheusFrench])
def test_the_reported_need_is_the_registrys(model_class, monkeypatch) -> None:
    changed = replace(model_spec(model_class.model_id), vram_gb=13.5)
    monkeypatch.setattr(orpheus, "model_spec", lambda _id: changed)
    assert model_class().get_info()["vram_gb_estimate"] == 13.5
