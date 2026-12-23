"""A crashed, hung or busy worker must not leave the GPU or the published state stuck."""

from __future__ import annotations

import threading

from tests.fakes import FakeRedis, fake_model_class
from tests.test_residency import Rig


def _rig(**kw) -> Rig:
    return Rig([], FakeRedis(), threading.Lock(), **kw)


def test_heartbeat_does_not_resurrect_an_unloaded_model() -> None:
    rig = _rig()
    rig.run("f5-tts")
    original, unloader = rig.redis.set, []

    def set_while_unloading(key, value, ex=None):
        if not unloader:
            unloader.append(threading.Thread(target=rig.manager.unload, args=("f5-tts",)))
            unloader[0].start()
            unloader[0].join(0.2)  # lands between the heartbeat's snapshot and its write
        original(key, value, ex)

    rig.redis.set = set_while_unloading
    rig.manager.publish_heartbeat()
    unloader[0].join(2)
    rig.redis.set = original
    rig.manager.publish_heartbeat()
    assert rig.state("f5-tts") == "idle"


def test_eviction_answers_while_a_standby_model_is_loading() -> None:
    started, release = threading.Event(), threading.Event()

    class Slow(fake_model_class("kokoro", [])):
        def load(self, **_kwargs) -> None:
            started.set()
            release.wait(5)

    rig = _rig(ids=("kokoro",), classes={"kokoro": Slow})
    loader = threading.Thread(target=rig.run, args=("kokoro",))
    loader.start()
    assert started.wait(2)
    reply: list = []
    command = threading.Thread(target=lambda: reply.append(rig.manager.evict()))
    command.start()
    command.join(1)
    answered = list(reply)
    release.set()
    loader.join(2)
    command.join(2)
    assert answered == [None]


def test_a_hung_session_fails_its_job_and_kills_the_worker() -> None:
    rig = _rig()
    calls: list[str] = []
    rig.manager._kill_process = lambda: calls.append("kill")
    with rig.manager.session("f5-tts", on_timeout=lambda: calls.append("fail job")):
        rig.now += rig.manager.max_session_seconds - 1
        rig.manager.check_hung()
        assert calls == []
        rig.now += 2
        rig.manager.check_hung()
    assert calls == ["fail job", "kill"]


def test_a_finished_session_is_never_hung() -> None:
    rig = _rig()
    calls: list[str] = []
    rig.manager._kill_process = lambda: calls.append("kill")
    rig.run("f5-tts")
    rig.now += 10_000
    rig.manager.check_hung()
    assert calls == []


def test_a_long_job_that_keeps_finishing_parts_is_not_hung() -> None:
    rig = _rig()
    calls: list[str] = []
    rig.manager._kill_process = lambda: calls.append("kill")
    with rig.manager.session("f5-tts"):
        for _part in range(3):
            rig.now += rig.manager.max_session_seconds - 1
            rig.manager.check_hung()
            rig.manager.still_working()
    assert calls == []


def test_a_load_that_never_returns_is_still_caught_by_the_hang_check() -> None:
    # Fish's loader waits for ever when its loading thread fails (CUDA out of memory). The tick
    # used to wait for the load lock the hung load held, so the hang check never ran again.
    started, release = threading.Event(), threading.Event()

    class Hangs(fake_model_class("f5-tts", [])):
        def load(self, **_kwargs) -> None:
            started.set()
            release.wait(10)

    rig = _rig(classes={"f5-tts": Hangs})
    calls: list[str] = []
    rig.manager._kill_process = lambda: calls.append("kill")
    loader = threading.Thread(target=rig.run, args=("f5-tts",))
    loader.start()
    assert started.wait(2)

    rig.now += rig.manager.max_session_seconds + 1
    tick = threading.Thread(target=rig.manager.tick_once)
    tick.start()
    tick.join(2)
    finished = not tick.is_alive()
    release.set()
    loader.join(5)
    tick.join(5)

    assert finished
    assert calls == ["kill"]


def test_a_tick_without_a_load_still_unloads_an_idle_model() -> None:
    rig = _rig()
    rig.run("f5-tts")
    rig.now += 10_000

    rig.manager.tick_once()

    assert rig.manager.current_model_id is None
