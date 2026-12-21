"""Fake Redis, lease lock and models for unit tests that need no server or GPU."""

from __future__ import annotations

import threading
import time

from app.models.base import GenerateRequest, GenerateResult, TTSModelBase


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = ex

    def mget(self, keys: list[str]) -> list[str | None]:
        return [self.data.get(k) for k in keys]

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


class FakeLock:
    """Stands in for redis-py's Lock; ``shared`` is the one GPU all locks contend for."""

    def __init__(self, shared: threading.Lock, log: list[str]) -> None:
        self.shared = shared
        self.log = log

    def acquire(self, blocking: bool = True, blocking_timeout: float | None = None) -> bool:
        ok = self.shared.acquire(blocking, -1 if blocking_timeout is None else blocking_timeout)
        if ok:
            self.log.append("acquire")
        return ok

    def reacquire(self) -> bool:
        self.log.append("extend")
        return True

    def release(self) -> None:
        self.log.append("release")
        self.shared.release()


def fake_model_class(model_id: str, events: list[str], *, fail: bool = False, delay: float = 0):
    class Fake(TTSModelBase):
        def load(self, **_kwargs) -> None:
            events.append(f"load {model_id}")
            time.sleep(delay)
            if fail:
                raise RuntimeError("boom")
            self._loaded = True

        def unload(self) -> None:
            events.append(f"unload {model_id}")
            self._loaded = False

        def generate(self, _request: GenerateRequest) -> GenerateResult:
            return GenerateResult(audio_bytes=b"", sample_rate=24000, duration_seconds=0.0)

    Fake.model_id = model_id
    return Fake
