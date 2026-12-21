"""Each model's effective settings: stored values over the defaults from env and the registry.

The API and the workers both read them here; workers before every load, so nothing restarts.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from app.core import database
from app.core.config import settings
from app.core.registry import ModelSpec, get_registry, gpu_env_name
from app.db import model_settings as repository
from app.db.model_settings import Override
from app.gpu.inventory import GpuInfo

DEFAULTS_ID = "*"  # the row holding the defaults for every model
_GB = 1e9


class ModelDisabledError(RuntimeError):
    def __init__(self, model_id: str) -> None:
        super().__init__(f"Model {model_id} is disabled")


class DoesNotFitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Resolved:
    enabled: bool
    gpu: int | None  # None = automatic
    keep_loaded: bool
    idle_unload_seconds: int | None  # None = MODEL_IDLE_TIMEOUT
    memory_cap_gb: float | None  # None = no cap


def _first(*values):
    return next((value for value in values if value is not None), None)


def resolve(spec: ModelSpec, rows: dict[str, Override]) -> Resolved:
    own, shared = rows.get(spec.id, Override()), rows.get(DEFAULTS_ID, Override())
    cap = _first(own.memory_cap_gb, shared.memory_cap_gb, settings.GPU_MEMORY_LIMIT_GB)
    return Resolved(
        enabled=_first(own.enabled, True),
        gpu=own.gpu,
        keep_loaded=_first(own.keep_loaded, spec.standby),
        idle_unload_seconds=_first(own.idle_unload_seconds, shared.idle_unload_seconds),
        memory_cap_gb=cap or None,  # 0 lifts a cap set further down
    )


def read_overrides() -> dict[str, Override]:
    """For callers without a request session."""
    with database.SessionLocal() as db:
        return repository.read_all(db)


def choose_gpu(
    spec: ModelSpec, wanted: int | None, cards: list[GpuInfo], *, current: int | None = None
) -> int:
    """The host index to use; always one of ALLOWED_GPUS.

    Automatic stays where the model already is, else takes the worker's GPU_DEVICE_ID_<GROUP>,
    else the card with the most free memory among those large enough.
    """
    allowed = settings.allowed_gpu_list
    for choice in (wanted, current, os.environ.get(gpu_env_name(spec.queue))):
        if choice not in (None, "") and int(choice) in allowed:
            return int(choice)
    large = [c for c in cards if c.index in allowed and spec.vram_gb <= c.total_bytes / _GB]
    if large:
        return max(large, key=lambda c: c.free_bytes).index
    return settings.default_gpu


def fit_error(
    spec: ModelSpec,
    cap_gb: float | None,
    card: GpuInfo | None,
    reclaimable_gb: float | None = None,
) -> str | None:
    """Why the model cannot go on ``card``. Free memory counts only with ``reclaimable_gb``."""
    need = spec.vram_gb
    if cap_gb and need > cap_gb:
        return f"Needs {need:g} GB; the memory cap is {cap_gb:g} GB"
    if card is None:
        return None
    total, free = card.total_bytes / _GB, card.free_bytes / _GB
    if need > total:
        return f"Needs {need:g} GB; this card has {total:.3g} GB"
    if reclaimable_gb is not None and need > free + reclaimable_gb:
        return f"Needs {need:g} GB; only {free + reclaimable_gb:.3g} GB can be freed on this card"
    return None


def reclaimable_gb(card: int, rows: dict[str, Override], states: dict[str, dict]) -> float:
    """What eviction would give back on ``card``: its loaded models that are not kept."""
    registry = get_registry()
    return sum(
        spec.vram_gb
        for model_id, state in states.items()
        if (spec := registry.get(model_id))
        and state.get("gpu") == card
        and not resolve(spec, rows).keep_loaded
    )
