"""Models stay loaded, one GPU lease covers all workers, state is published."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from app.core.config import settings
from app.core.registry import model_spec
from app.gpu.lease import GpuBusyError, GpuLease, redis_lock_factory
from app.gpu.state import ModelStateStore
from app.models.manager import ModelManager
from tests.fakes import FakeLock, FakeRedis, fake_model_class


class Rig:
    """One worker process: its manager plus what it shares with the other workers."""

    def __init__(self, events, redis, gpu, ids=("f5-tts", "dia-1b", "kokoro", "orpheus-3b"), **kw):
        self.events = events
        self.redis = redis
        self.lock_log: list[str] = []
        self.exits: list[str] = []
        self.now = 1000.0
        classes = {i: kw.pop("classes", {}).get(i) or fake_model_class(i, events) for i in ids}
        self.manager = ModelManager(
            classes,
            store=ModelStateStore(redis),
            lease=GpuLease(lambda: FakeLock(gpu, self.lock_log), wait_seconds=0.2),
            evict_others=lambda hostname, _gpu: events.append(f"evict-others {hostname}"),
            wait_for_vram=lambda _gb: None,
            exit_process=lambda: self.exits.append("exit"),
            idle_timeout=300,
            clock=lambda: self.now,
            start_threads=False,
            **kw,
        )

    def run(self, model_id: str, keep_alive: int | None = None) -> None:
        with self.manager.session(model_id, hostname="me", keep_alive=keep_alive):
            pass

    def state(self, model_id: str) -> str:
        raw = self.redis.data.get(f"openspeakers:model-state:{model_id}")
        return json.loads(raw)["state"] if raw else "idle"


@pytest.fixture
def rig() -> Rig:
    return Rig([], FakeRedis(), threading.Lock())


def test_two_jobs_one_load(rig: Rig) -> None:
    rig.run("f5-tts")
    rig.run("f5-tts")
    assert rig.events.count("load f5-tts") == 1
    assert "unload f5-tts" not in rig.events
    assert rig.state("f5-tts") == "loaded"


def test_swap_evicts_other_workers_then_unloads_then_loads(rig: Rig) -> None:
    rig.run("f5-tts")
    rig.events.clear()
    rig.run("dia-1b")
    assert rig.events == ["evict-others me", "unload f5-tts", "load dia-1b"]
    assert rig.state("f5-tts") == "idle"
    assert rig.state("dia-1b") == "loaded"


def test_lease_is_held_over_the_session_and_released(rig: Rig) -> None:
    with rig.manager.session("f5-tts", hostname="me"):
        assert rig.lock_log == ["acquire"]
    assert rig.lock_log == ["acquire", "release"]


def test_standby_model_needs_no_lease_and_evicts_nobody(rig: Rig) -> None:
    rig.run("kokoro")
    assert rig.lock_log == []
    assert not any(e.startswith("evict") for e in rig.events)


def test_second_worker_waits_for_the_lease() -> None:
    gpu = threading.Lock()
    redis = FakeRedis()
    first, second = Rig([], redis, gpu), Rig([], redis, gpu)
    with first.manager.session("f5-tts", hostname="a"), pytest.raises(GpuBusyError):
        second.run("dia-1b")
    assert second.events == []
    second.run("dia-1b")
    assert "load dia-1b" in second.events


def test_lease_is_extended_while_held() -> None:
    log: list[str] = []
    lease = GpuLease(lambda: FakeLock(threading.Lock(), log), extend_every=0.01)
    with lease.hold():
        time.sleep(0.1)
    assert "extend" in log
    assert log[-1] == "release"


def test_redis_lock_can_be_extended_from_another_thread() -> None:
    created = {}

    class Client:
        def lock(self, name, **kwargs):
            created.update(name=name, **kwargs)

    redis_lock_factory(Client())()
    assert created == {"name": "openspeakers:gpu-lease:0", "timeout": 60, "thread_local": False}


def test_failed_load_leaves_nothing_loading() -> None:
    events: list[str] = []
    classes = {"f5-tts": fake_model_class("f5-tts", events, fail=True)}
    rig = Rig(events, FakeRedis(), threading.Lock(), classes=classes)
    with pytest.raises(RuntimeError, match="boom"):
        rig.run("f5-tts")
    assert rig.state("f5-tts") == "idle"
    assert rig.manager.loading_model_id is None
    assert rig.manager.current_model_id is None
    assert rig.lock_log == ["acquire", "release"]


def test_eviction_unloads_an_idle_model_but_not_standby_or_busy(rig: Rig) -> None:
    rig.run("f5-tts", keep_alive=-1)
    with rig.manager.session("f5-tts", hostname="me"):
        assert rig.manager.evict() is None
    assert rig.manager.evict() == "f5-tts"
    assert rig.state("f5-tts") == "idle"
    rig.run("kokoro")
    assert rig.manager.evict() is None


@pytest.mark.parametrize(
    ("keep_alive", "after", "unloaded"),
    [(None, 299, False), (None, 301, True), (30, 31, True), (600, 301, False), (-1, 9999, False)],
)
def test_idle_unload_follows_keep_alive(rig: Rig, keep_alive, after, unloaded) -> None:
    rig.run("f5-tts", keep_alive=keep_alive)
    rig.now += after
    rig.manager.unload_idle()
    assert ("unload f5-tts" in rig.events) is unloaded


def test_keep_alive_zero_unloads_after_the_job(rig: Rig) -> None:
    rig.run("f5-tts", keep_alive=0)
    assert rig.events[-1] == "unload f5-tts"


def test_a_model_that_keeps_vram_exits_the_worker_after_unload(rig: Rig) -> None:
    rig.run("orpheus-3b")
    assert rig.exits == []
    rig.manager.evict()
    assert rig.exits == ["exit"]


def test_heartbeat_republishes_with_an_expiry(rig: Rig) -> None:
    rig.run("f5-tts")
    rig.redis.data.clear()
    rig.manager.publish_heartbeat()
    assert rig.state("f5-tts") == "loaded"
    assert rig.redis.ttls["openspeakers:model-state:f5-tts"] > 0


def test_failed_generation_drops_the_model(rig: Rig) -> None:
    with pytest.raises(ValueError, match="bad"), rig.manager.session("f5-tts", hostname="me"):
        raise ValueError("bad")
    assert rig.events[-1] == "unload f5-tts"
    assert rig.state("f5-tts") == "idle"


def test_unloading_vibevoice_7b_restarts_its_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """torch keeps its ~18 GB segment after unload; only a new process gives it back."""
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(tmp_path))
    for pattern in model_spec("vibevoice-7b").requires:
        path = tmp_path / pattern.replace("*", "abc")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    rig = Rig([], FakeRedis(), threading.Lock(), ids=("vibevoice-7b",))

    rig.run("vibevoice-7b")
    assert rig.exits == []
    assert rig.manager.unload("vibevoice-7b")
    assert rig.exits == ["exit"]
