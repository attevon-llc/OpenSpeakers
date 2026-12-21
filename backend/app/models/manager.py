"""Model Manager: the GPU residency of one worker process.

A worker holds one model. Loaded models stay until their keep_alive or the idle timeout runs
out, or another worker needs the GPU. Non-standby models load and generate under one lease per GPU,
shared by the workers placed on it; the holder evicts the others on that GPU before loading. State is published to Redis
for the API.

Usage (inside a Celery task):
    with ModelManager.get_instance().session("f5-tts", hostname=self.request.hostname) as model:
        model.generate(request)
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import signal
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime

import redis

from app.core.config import settings
from app.core.registry import get_registry, gpu_for
from app.gpu import memory
from app.gpu.control import evict_other_workers
from app.gpu.lease import GpuLease, redis_lock_factory
from app.gpu.state import ModelStateStore, get_state_store
from app.models.base import TTSModelBase

logger = logging.getLogger(__name__)

_TICK_SECONDS = 5


def _exit_for_restart() -> None:
    """Warm shutdown; Compose restarts the worker with a clean GPU."""
    logger.warning("Exiting the worker to give back its VRAM")
    threading.Timer(1.0, os.kill, (os.getpid(), signal.SIGTERM)).start()


def _kill_process() -> None:
    """A hung generation blocks a warm shutdown, so leave at once; Compose restarts the worker."""
    os._exit(1)


def _installed_classes() -> dict[str, type[TTSModelBase]]:
    """Every enabled model whose dependencies this worker image has."""
    classes = {}
    for model_id, spec in get_registry().items():
        try:
            classes[model_id] = spec.load_class()
        except ImportError:
            logger.debug("Dependencies of %s not installed", model_id)
    return classes


class ModelManager:
    _instance: ModelManager | None = None
    _singleton_lock = threading.Lock()

    def __init__(
        self,
        classes: dict[str, type[TTSModelBase]] | None = None,
        *,
        store: ModelStateStore | None = None,
        lease: GpuLease | None = None,
        evict_others: Callable[[str, int], None] | None = None,
        wait_for_vram: Callable[[float], None] = memory.wait_for_free_vram,
        exit_process: Callable[[], None] = _exit_for_restart,
        idle_timeout: int | None = None,
        clock: Callable[[], float] = time.monotonic,
        start_threads: bool = True,
    ) -> None:
        self._classes = _installed_classes() if classes is None else classes
        self._specs = get_registry()
        self._store = store or get_state_store()
        self._lease_override = lease
        self._leases: dict[int, GpuLease] = {}
        self._evict_others = evict_others
        self._kill_process = _kill_process
        self.max_session_seconds = settings.MAX_GENERATION_SECONDS
        self._wait_for_vram = wait_for_vram
        self._exit_process = exit_process
        self._idle_timeout = settings.MODEL_IDLE_TIMEOUT if idle_timeout is None else idle_timeout
        self._clock = clock

        self._load_lock = threading.RLock()
        self.current_model_id: str | None = None
        self.current_model: TTSModelBase | None = None
        self.loading_model_id: str | None = None
        self._state_lock = threading.RLock()  # published state; never held during a load
        self._in_use = 0  # >0 while a session is open: nothing may unload
        self._session_started: float | None = None
        self._on_timeout: Callable[[], None] | None = None
        self._since: dict[str, tuple[str, int]] = {}  # model id -> (state, epoch seconds)
        self._last_used = clock()
        self._last_used_at: str | None = None
        self._keep_until: float | None = None  # keep_alive deadline; None = idle timeout
        self._published: dict[str, str] = {}  # model id -> state, republished by the heartbeat
        if start_threads:
            threading.Thread(target=self._tick, daemon=True, name="model-residency").start()

    @classmethod
    def get_instance(cls) -> ModelManager:
        if cls._instance is None:
            with cls._singleton_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def existing(cls) -> ModelManager | None:
        return cls._instance

    @property
    def registered_ids(self) -> list[str]:
        return list(self._classes)

    def _lease_for(self, gpu: int) -> GpuLease:
        if self._lease_override:
            return self._lease_override
        if gpu not in self._leases:
            client = redis.Redis.from_url(settings.CELERY_BROKER_URL)
            self._leases[gpu] = GpuLease(redis_lock_factory(client, gpu))
        return self._leases[gpu]

    # -- Sessions -------------------------------------------------------------

    @contextlib.contextmanager
    def session(
        self,
        model_id: str,
        *,
        hostname: str = "",
        keep_alive: int | None = None,
        on_timeout: Callable[[], None] | None = None,
    ) -> Iterator[TTSModelBase]:
        """Load ``model_id`` and keep the GPU for the duration of the block.

        keep_alive (Ollama semantics): None = idle timeout, 0 = unload afterwards,
        -1 = keep until evicted, >0 = keep for that many seconds.
        on_timeout runs before the worker is killed for exceeding max_session_seconds.
        """
        if model_id not in self._classes:
            raise ValueError(f"Unknown model: {model_id!r}. Available: {list(self._classes)}")
        spec = self._specs[model_id]
        lease = contextlib.nullcontext() if spec.standby else self._lease_for(gpu_for(spec)).hold()
        with lease:
            with self._load_lock:
                self._in_use += 1
                self._session_started, self._on_timeout = self._clock(), on_timeout
            failed = True
            try:
                yield self._load(model_id, hostname)
                failed = False
            finally:
                self._end_session(model_id, keep_alive, failed)

    def _end_session(self, model_id: str, keep_alive: int | None, failed: bool) -> None:
        with self._load_lock:
            self._in_use -= 1
            self._session_started = self._on_timeout = None
            self._touch()
            if self.current_model_id != model_id:
                return
            # A failed generation may leave the model broken, so it is not reused.
            if failed or keep_alive == 0:
                self._unload_current()
                return
            self._set_keep_alive(keep_alive)
            self._publish(model_id, "loaded")

    def _set_keep_alive(self, seconds: int | None) -> None:
        if seconds is None:
            if self._keep_until != math.inf:
                self._keep_until = None
        else:
            self._keep_until = math.inf if seconds < 0 else self._clock() + seconds

    def _touch(self) -> None:
        self._last_used = self._clock()
        self._last_used_at = datetime.now(UTC).isoformat()

    # -- Load and unload ------------------------------------------------------

    def _load(self, model_id: str, hostname: str) -> TTSModelBase:
        with self._load_lock:
            if self.current_model_id == model_id and self.current_model is not None:
                return self.current_model
        spec = self._specs[model_id]
        if not spec.standby:
            # Outside the lock: the other workers answer while we wait.
            if self._evict_others:
                self._evict_others(hostname, gpu_for(spec))
            else:
                evict_other_workers(hostname, gpu_for(spec))
        with self._load_lock:
            self._unload_current()
            self.loading_model_id = model_id
            self._publish(model_id, "loading")
            model = None
            try:
                if not spec.standby:
                    self._wait_for_vram(spec.vram_gb)
                memory.apply_memory_limit()
                model = self._classes[model_id]()
                model.load(device=settings.GPU_DEVICE)
            except BaseException:
                self._discard(model_id, model)
                raise
            finally:
                self.loading_model_id = None
            self.current_model, self.current_model_id = model, model_id
            self._keep_until = None
            self._touch()
            self._publish(model_id, "loaded")
            return model

    def _discard(self, model_id: str, model: TTSModelBase | None) -> None:
        """Free what a model holds and drop its published state."""
        try:
            if model is not None:
                model.unload()
        except Exception:
            logger.exception("Error unloading model %s", model_id)
        finally:
            memory.release_cache()
            with self._state_lock:
                self._published.pop(model_id, None)
                self._since.pop(model_id, None)
                self._store.clear(model_id)
            if self._specs[model_id].exit_on_unload:
                self._exit_process()

    def _unload_current(self) -> None:
        if self.current_model is None:
            return
        model, model_id = self.current_model, self.current_model_id
        logger.info("Unloading model %s", model_id)
        self._publish(model_id, "unloading")
        self.current_model = self.current_model_id = self._keep_until = None
        self._discard(model_id, model)

    def unload(self, model_id: str) -> bool:
        """Unload ``model_id`` on request, standby or not. False if it was not loaded."""
        with self._load_lock:
            if self.current_model_id != model_id or self._in_use:
                return False
            self._unload_current()
            return True

    def evict(self, gpu: int | None = None) -> str | None:
        """Give ``gpu`` (None = any) to another worker. Standby and busy models stay.

        Runs on the worker's control thread, so it must not wait for a load it will not undo.
        """
        model_id = self.loading_model_id or self.current_model_id
        if model_id is None:
            return None
        spec = self._specs[model_id]
        if spec.standby or (gpu is not None and gpu_for(spec) != gpu):
            return None
        with self._load_lock:
            model_id = self.current_model_id
            if model_id is None or self._in_use or self._specs[model_id].standby:
                return None
            self._unload_current()
            return model_id

    def unload_idle(self) -> None:
        with self._load_lock:
            model_id = self.current_model_id
            if model_id is None or self._in_use or self._specs[model_id].standby:
                return
            deadline = self._keep_until
            if deadline is None:
                if self._idle_timeout <= 0:
                    return
                deadline = self._last_used + self._idle_timeout
            if self._clock() >= deadline:
                self._unload_current()

    # -- Published state ------------------------------------------------------

    def _publish(self, model_id: str, state: str) -> None:
        with self._state_lock:
            self._published[model_id] = state
            if self._since.get(model_id, ("",))[0] != state:
                self._since[model_id] = (state, int(time.time()))
            keep = self._keep_until
            if keep is not None:
                keep = -1 if keep == math.inf else max(0.0, keep - self._clock())
            self._store.publish(
                model_id,
                {
                    "state": state,
                    "gpu": gpu_for(self._specs[model_id]),
                    "busy": self._in_use > 0,
                    "since": self._since[model_id][1],
                    "vram_used_gb": memory.reserved_gb(),
                    "last_used_at": self._last_used_at,
                    "keep_alive_seconds_remaining": keep,
                },
            )

    def publish_heartbeat(self) -> None:
        # No load lock: a load can take minutes and its "loading" state must not expire.
        with self._state_lock:
            for model_id, state in list(self._published.items()):
                self._publish(model_id, state)

    def still_working(self) -> None:
        """A part of a long job finished: the hang limit applies to the next one."""
        if self._session_started is not None:
            self._session_started = self._clock()

    def check_hung(self) -> None:
        started, on_timeout = self._session_started, self._on_timeout
        if started is None or self._clock() - started <= self.max_session_seconds:
            return
        logger.critical("A session ran over %s s; killing the worker", self.max_session_seconds)
        self._session_started = None
        try:
            if on_timeout:
                on_timeout()
        finally:
            self._kill_process()

    def _tick(self) -> None:
        while True:
            time.sleep(_TICK_SECONDS)
            try:
                self.check_hung()
                self.publish_heartbeat()
                self.unload_idle()
            except Exception:
                logger.exception("Model residency tick failed")
