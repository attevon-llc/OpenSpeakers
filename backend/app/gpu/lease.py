"""One lease per GPU across all workers: a redis-py Lock held over load and generate.

https://redis.io/docs/latest/develop/clients/patterns/distributed-locks/
The lock expires if its holder dies, and is extended while the holder lives.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Callable, Iterator

import redis

logger = logging.getLogger(__name__)

LEASE_PREFIX = "openspeakers:gpu-lease:"
LEASE_TIMEOUT_SECONDS = 60


class GpuBusyError(RuntimeError):
    """The lease did not come free within the wait limit."""


def redis_lock_factory(client, gpu: int = 0) -> Callable:
    # thread_local=False: the extending thread must see the token the task thread took.
    return lambda: client.lock(
        f"{LEASE_PREFIX}{gpu}", timeout=LEASE_TIMEOUT_SECONDS, thread_local=False
    )


class GpuLease:
    def __init__(
        self,
        lock_factory: Callable,
        wait_seconds: float = 3 * 3600,  # a long script on the same GPU can take an hour
        extend_every: float = LEASE_TIMEOUT_SECONDS / 3,
    ) -> None:
        self._lock_factory = lock_factory
        self._wait = wait_seconds
        self._extend_every = extend_every

    @contextlib.contextmanager
    def hold(self) -> Iterator[None]:
        lock = self._lock_factory()
        if not lock.acquire(blocking=True, blocking_timeout=self._wait):
            raise GpuBusyError(f"The GPU stayed busy for {self._wait} s")
        done = threading.Event()

        def extend() -> None:
            while not done.wait(self._extend_every):
                try:
                    lock.reacquire()
                except redis.RedisError as exc:  # LockError is a RedisError
                    logger.error("Could not extend the GPU lease: %s", exc)

        extender = threading.Thread(target=extend, daemon=True, name="gpu-lease")
        extender.start()
        try:
            yield
        finally:
            done.set()
            extender.join()
            try:
                lock.release()
            except redis.RedisError as exc:
                logger.error("Could not release the GPU lease: %s", exc)
