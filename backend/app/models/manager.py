"""Model Manager: the GPU residency of one worker process.

A worker holds one model. Loaded models stay until their keep_alive or the idle timeout runs
out, or another worker needs the GPU; the card, the timeout, the cap and whether a model is kept
come from its stored settings, read before every load. Non-standby models load and generate under one lease per GPU,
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
from app.core.registry import get_registry
from app.gpu import inventory, memory
from app.gpu.control import evict_other_workers
from app.gpu.lease import GpuLease, redis_lock_factory
from app.gpu.state import ModelStateStore, get_state_store
from app.models.base import TTSModelBase
from app.services.model_settings import (
    DoesNotFitError,
    ModelDisabledError,
    Resolved,
    choose_gpu,
    fit_error,
    read_overrides,
    resolve,
)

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


_NOTHING_LOADED = Resolved(  # replaced by every load; nothing here is kept or capped
    enabled=True, gpu=None, keep_loaded=False, idle_unload_seconds=None, memory_cap_gb=None
)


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
        self._resolved: Resolved = _NOTHING_LOADED  # settings of the current or loading model
        self._gpu = self._loading_gpu = settings.default_gpu  # host indexes
        self._ordinal: int | None = None  # torch's index of the bound card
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
        wanted = resolve(spec, read_overrides())
        if not wanted.enabled:
            raise ModelDisabledError(model_id)
        cards = inventory.visible_gpus()
        with self._load_lock:
            current = self._gpu if self.current_model_id == model_id else None
        gpu = choose_gpu(spec, wanted.gpu, cards, current=current)
        card = next((c for c in cards if c.index == gpu), None)
        # A standby model that is kept loaded shares the card without waiting for it.
        pinned = spec.standby and wanted.keep_loaded
        lease = contextlib.nullcontext() if pinned else self._lease_for(gpu).hold()
        with lease:
            with self._load_lock:
                self._in_use += 1
                self._session_started, self._on_timeout = self._clock(), on_timeout
            failed = True
            try:
                yield self._load(model_id, hostname, gpu, card, wanted)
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

    def _load(
        self,
        model_id: str,
        hostname: str,
        gpu: int,
        card: inventory.GpuInfo | None,
        wanted: Resolved,
    ) -> TTSModelBase:
        spec = self._specs[model_id]
        with self._load_lock:
            if (
                self.current_model_id == model_id
                and self.current_model is not None
                and self._gpu == gpu
                and self._resolved.memory_cap_gb == wanted.memory_cap_gb
            ):
                self._resolved = wanted
                self._bind(card, spec)
                return self.current_model
        problem = fit_error(spec, wanted.memory_cap_gb, card)
        if problem:
            raise DoesNotFitError(f"{model_id}: {problem}")
        pinned = spec.standby and wanted.keep_loaded
        if not pinned:
            # Outside the lock: the other workers answer while we wait.
            if self._evict_others:
                self._evict_others(hostname, gpu)
            else:
                evict_other_workers(hostname, gpu)
        with self._load_lock:
            self._unload_current()
            self.loading_model_id, self._loading_gpu = model_id, gpu
            self._resolved = wanted
            self._publish(model_id, "loading")
            model = None
            try:
                self._bind(card, spec)
                if not pinned:
                    self._wait_for_vram(spec.vram_gb)
                memory.apply_memory_limit(wanted.memory_cap_gb)
                model = self._classes[model_id]()
                model.load(device=settings.GPU_DEVICE)
            except BaseException:
                self._discard(model_id, model)
                raise
            finally:
                self.loading_model_id = None
            self.current_model, self.current_model_id, self._gpu = model, model_id, gpu
            self._keep_until = None
            self._touch()
            self._publish(model_id, "loaded")
            return model

    def _bind(self, card: inventory.GpuInfo | None, spec) -> None:
        # torch's current device is per thread, so every session binds again.
        self._ordinal = inventory.bind(card, spec)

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
        model, model_id = self.current_model, self.current_model_id
        if model is None or model_id is None:
            return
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
        """Give ``gpu`` (None = any) to another worker. Kept and busy models stay.

        Runs on the worker's control thread, so it must not wait for a load it will not undo.
        """
        loading = self.loading_model_id
        model_id = loading or self.current_model_id
        if model_id is None or self._resolved.keep_loaded:
            return None
        if gpu is not None and (self._loading_gpu if loading else self._gpu) != gpu:
            return None
        with self._load_lock:
            model_id = self.current_model_id
            if model_id is None or self._in_use or self._resolved.keep_loaded:
                return None
            self._unload_current()
            return model_id

    def unload_idle(self) -> None:
        with self._load_lock:
            model_id = self.current_model_id
            if model_id is None or self._in_use or self._resolved.keep_loaded:
                return
            deadline = self._keep_until
            if deadline is None:
                idle = self._resolved.idle_unload_seconds
                if idle is None:
                    idle = self._idle_timeout
                if idle <= 0:
                    return
                deadline = self._last_used + idle
            if self._clock() >= deadline:
                self._unload_current()

    def refresh_settings(self) -> None:
        """Apply settings changed since the load; a new card or cap takes effect by unloading."""
        model_id = self.current_model_id
        if model_id is None or self._in_use:
            return
        wanted = resolve(self._specs[model_id], read_overrides())
        with self._load_lock:
            if self.current_model_id != model_id or self._in_use:
                return
            moved = wanted.gpu in settings.allowed_gpu_list and wanted.gpu != self._gpu
            recapped = wanted.memory_cap_gb != self._resolved.memory_cap_gb
            if not wanted.enabled or moved or recapped:
                self._unload_current()
            else:
                self._resolved = wanted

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
                    "gpu": self._loading_gpu if model_id == self.loading_model_id else self._gpu,
                    "busy": self._in_use > 0,
                    "since": self._since[model_id][1],
                    "vram_used_gb": memory.reserved_gb(self._ordinal),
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
                self.tick_once()
            except Exception:
                logger.exception("Model residency tick failed")

    def tick_once(self) -> None:
        self.check_hung()
        self.publish_heartbeat()
        # A load holds the load lock for minutes, and a hung one for ever (Fish's loader waits
        # without end when its thread fails). Waiting for it here would stop the hang check above,
        # so the steps that need it skip this tick; there is nothing to unload mid-load anyway.
        if not self._load_lock.acquire(blocking=False):
            return
        try:
            self.unload_idle()
            self.refresh_settings()  # last: a database outage must not stop the rest
        finally:
            self._load_lock.release()
