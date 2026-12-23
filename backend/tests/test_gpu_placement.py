"""Workers may sit on different GPUs: placement, lease, eviction and status are per GPU."""

from __future__ import annotations

import sys
import threading
import types

import pytest

from app.core.config import settings
from app.core.registry import get_registry
from app.gpu import inventory
from app.gpu.lease import redis_lock_factory
from app.models.manager import ModelManager
from app.services.model_settings import choose_gpu
from tests.fakes import FakeRedis, fake_model_class
from tests.test_residency import Rig


@pytest.fixture(autouse=True)
def _two_allowed_cards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOWED_GPUS", "0,1")


def test_each_worker_group_takes_its_own_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GPU_DEVICE_ID_F5", "1")
    monkeypatch.setenv("GPU_DEVICE_ID_KOKORO", "")  # compose passes unset values as empty
    registry = get_registry()
    assert choose_gpu(registry["f5-tts"], None, []) == 1
    assert choose_gpu(registry["kokoro"], None, []) == 0
    assert choose_gpu(registry["vibevoice"], None, []) == 0


def test_every_queue_has_its_own_env_name() -> None:
    from app.core.registry import gpu_env_name, queue_names

    assert {gpu_env_name(q) for q in queue_names()} == {
        f"GPU_DEVICE_ID_{g}" for g in ["MAIN", "KOKORO", "FISH", "QWEN3", "F5", "ORPHEUS", "DIA"]
    }


def test_lease_is_per_gpu() -> None:
    names: list[str] = []

    class Client:
        def lock(self, name, **_kwargs):
            names.append(name)

    redis_lock_factory(Client(), 1)()
    assert names == ["openspeakers:gpu-lease:1"]


def test_a_holder_evicts_only_its_own_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GPU_DEVICE_ID_F5", "1")
    rig = Rig([], FakeRedis(), threading.Lock())
    rig.run("f5-tts")
    assert rig.manager.evict(gpu=0) is None
    assert rig.manager.evict(gpu=1) == "f5-tts"


def test_eviction_for_another_gpu_does_not_wait_for_a_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GPU_DEVICE_ID_F5", "1")
    started, release = threading.Event(), threading.Event()

    class Slow(fake_model_class("f5-tts", [])):
        def load(self, **_kwargs) -> None:
            started.set()
            release.wait(5)

    rig = Rig([], FakeRedis(), threading.Lock(), classes={"f5-tts": Slow})
    loader = threading.Thread(target=rig.run, args=("f5-tts",))
    loader.start()
    assert started.wait(2)
    command = threading.Thread(target=rig.manager.evict, kwargs={"gpu": 0})
    command.start()
    command.join(1)
    blocked = command.is_alive()
    release.set()
    loader.join(2)
    assert not blocked


def test_state_names_its_gpu_and_whether_it_is_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GPU_DEVICE_ID_F5", "1")
    rig = Rig([], FakeRedis(), threading.Lock())
    store = rig.manager._store
    with rig.manager.session("f5-tts", hostname="me"):
        busy = store.read(["f5-tts"])["f5-tts"]
    idle = store.read(["f5-tts"])["f5-tts"]
    assert (busy["gpu"], busy["busy"], idle["busy"]) == (1, True, False)
    assert isinstance(idle["since"], int)


def test_default_eviction_targets_the_models_gpu(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.models import manager as module

    monkeypatch.setenv("GPU_DEVICE_ID_F5", "1")
    asked: list = []
    monkeypatch.setattr(module, "evict_other_workers", lambda host, gpu: asked.append((host, gpu)))
    rig = Rig([], FakeRedis(), threading.Lock())
    manager = ModelManager(
        {"f5-tts": fake_model_class("f5-tts", [])},
        store=rig.manager._store,
        lease=rig.manager._lease_override,
        wait_for_vram=lambda _gb: None,
        start_threads=False,
    )
    with manager.session("f5-tts", hostname="me"):
        pass
    assert asked == [("me", 1)]


def _two_card_torch(monkeypatch: pytest.MonkeyPatch) -> threading.local:
    """torch's current card is per thread and starts at 0 in a new one."""
    current = threading.local()
    cuda = types.SimpleNamespace(
        is_available=lambda: True,
        current_device=lambda: getattr(current, "card", 0),
        set_device=lambda card: setattr(current, "card", card),
    )
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(cuda=cuda))
    cuda.set_device(1)
    return current


def test_a_thread_started_for_a_model_stays_on_its_card(monkeypatch: pytest.MonkeyPatch) -> None:
    current = _two_card_torch(monkeypatch)
    seen: list[int] = []
    run = inventory.on_this_gpu(lambda: seen.append(getattr(current, "card", 0)))
    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    assert seen == [1]


def test_a_library_with_its_own_thread_is_given_the_card(monkeypatch: pytest.MonkeyPatch) -> None:
    _two_card_torch(monkeypatch)
    assert inventory.explicit_device("cuda") == "cuda:1"
    assert inventory.explicit_device("cpu") == "cpu"
