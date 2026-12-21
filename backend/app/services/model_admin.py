"""Reading and changing settings for the API, which never loads a model."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.registry import ModelSpec
from app.db import model_settings as repository
from app.db.model_settings import Override
from app.gpu import inventory
from app.gpu.state import read_states
from app.schemas.settings import (
    DefaultSettings,
    EffectiveDefaults,
    EffectiveModel,
    GpuCard,
    GpuFit,
    ModelSettings,
    ModelSettingsPatch,
)
from app.services.model_settings import (
    DEFAULTS_ID,
    choose_gpu,
    fit_error,
    reclaimable_gb,
    resolve,
)
from app.tasks import residency_tasks

# A change to one of these takes effect only on a fresh load.
_NEEDS_RELOAD = ("gpu", "enabled", "memory_cap_gb")


class SettingsError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _gb(value: int) -> float:
    return round(value / 1e9, 1)


def gpus() -> list[GpuCard]:
    """Every allowed card, readable or not."""
    seen = {card.index: card for card in inventory.visible_gpus()}
    return [
        GpuCard(
            index=index,
            name=card.name if (card := seen.get(index)) else "",
            vram_total_gb=_gb(card.total_bytes) if card else None,
            vram_free_gb=_gb(card.free_bytes) if card else None,
        )
        for index in settings.allowed_gpu_list
    ]


def _problem(
    spec: ModelSpec,
    index: int,
    cap: float | None,
    rows: dict[str, Override],
    states: dict[str, dict],
) -> str | None:
    card = next((c for c in inventory.visible_gpus() if c.index == index), None)
    # A model already on the card holds its own memory.
    loaded_here = states.get(spec.id, {}).get("gpu") == index
    free = None if loaded_here else reclaimable_gb(index, rows, states)
    return fit_error(spec, cap, card, free)


def model_settings(db: Session, spec: ModelSpec) -> ModelSettings:
    rows, states = repository.read_all(db), read_states()
    own, wanted = rows.get(spec.id, Override()), resolve(spec, rows)
    current = states.get(spec.id, {}).get("gpu")
    idle = wanted.idle_unload_seconds
    return ModelSettings(
        model_id=spec.id,
        vram_gb=spec.vram_gb,
        gpu=own.gpu,
        enabled=wanted.enabled,
        keep_loaded=wanted.keep_loaded,
        idle_unload_seconds=own.idle_unload_seconds,
        memory_cap_gb=own.memory_cap_gb,
        effective=EffectiveModel(
            gpu=choose_gpu(spec, wanted.gpu, inventory.visible_gpus(), current=current),
            idle_unload_seconds=settings.MODEL_IDLE_TIMEOUT if idle is None else idle,
            memory_cap_gb=wanted.memory_cap_gb,
        ),
        gpus=[
            GpuFit(
                **card.model_dump(),
                problem=_problem(spec, card.index, wanted.memory_cap_gb, rows, states),
            )
            for card in gpus()
        ],
    )


def change_model(db: Session, spec: ModelSpec, patch: ModelSettingsPatch) -> ModelSettings:
    values = patch.model_dump(exclude_unset=True)
    allowed = settings.allowed_gpu_list
    if values.get("gpu") is not None and values["gpu"] not in allowed:
        raise SettingsError(422, f"GPU {values['gpu']} is not allowed; choose one of {allowed}")
    rows = repository.read_all(db)
    rows[spec.id] = Override(**{**rows.get(spec.id, Override()).__dict__, **values})
    wanted = resolve(spec, rows)
    if wanted.enabled and any(name in values for name in _NEEDS_RELOAD):
        states = read_states()
        if wanted.gpu in allowed:
            problem = _problem(spec, wanted.gpu, wanted.memory_cap_gb, rows, states)
        else:
            cards = {c.index: c for c in inventory.visible_gpus()}
            problems = [fit_error(spec, wanted.memory_cap_gb, cards.get(i)) for i in allowed]
            problem = None if None in problems else problems[0]
        if problem:
            raise SettingsError(409, problem)
    repository.save(db, spec.id, values)
    if any(name in values for name in _NEEDS_RELOAD):
        # Queued on the model's own queue: it runs between jobs, before any job sent later.
        residency_tasks.unload_model.apply_async(args=[spec.id], queue=spec.queue)
    return model_settings(db, spec)


def default_settings(db: Session) -> DefaultSettings:
    own = repository.read_all(db).get(DEFAULTS_ID, Override())
    idle, cap = own.idle_unload_seconds, own.memory_cap_gb
    return DefaultSettings(
        idle_unload_seconds=idle,
        memory_cap_gb=cap,
        effective=EffectiveDefaults(
            idle_unload_seconds=settings.MODEL_IDLE_TIMEOUT if idle is None else idle,
            memory_cap_gb=(settings.GPU_MEMORY_LIMIT_GB if cap is None else cap) or None,
        ),
    )


def change_defaults(db: Session, values: dict) -> DefaultSettings:
    repository.save(db, DEFAULTS_ID, values)
    return default_settings(db)
