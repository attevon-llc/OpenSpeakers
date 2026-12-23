"""Model listing, status, and load/unload requests.

The API never loads a model: it reads the state the workers publish and queues their work.
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.endpoints.system import gpu_stats
from app.core.config import settings
from app.core.database import get_db
from app.core.registry import ModelSpec, get_registry, model_info
from app.db import model_settings as settings_repository
from app.db.model_settings import Override
from app.gpu.state import read_model_states
from app.schemas.models import GpuMemory, ModelInfo, ModelsStatus, ModelState
from app.services.model_admin import default_settings
from app.services.model_settings import resolve
from app.services.script import MAX_SPEAKERS, MAX_TEXT_CHARS, speaker_note
from app.services.speech import require_worker
from app.tasks import residency_tasks

router = APIRouter(prefix="/models", tags=["models"])


def _describe(spec: ModelSpec, states: dict[str, dict], rows: dict[str, Override]) -> ModelInfo:
    info = model_info(spec)
    wanted = resolve(spec, rows)
    info.update(
        enabled=wanted.enabled,
        standby=wanted.keep_loaded,
        max_speakers=MAX_SPEAKERS,
        max_text_chars=MAX_TEXT_CHARS,
        requires_voice=spec.requires_voice,
        speaker_note=speaker_note(spec),
    )
    state = states.get(spec.id)
    if state:
        info["status"] = state["state"]
        info["is_loaded"] = state["state"] == "loaded"
        info["keep_alive_seconds_remaining"] = state.get("keep_alive_seconds_remaining")
    return ModelInfo(**info)


def _spec_or_404(model_id: str) -> ModelSpec:
    spec = get_registry().get(model_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Model {model_id!r} not found")
    return spec


@router.get("", response_model=list[ModelInfo])
def list_models(db: Session = Depends(get_db)) -> list[ModelInfo]:
    """List every registered model, disabled ones too, and its current status."""
    states, rows = read_model_states(), settings_repository.read_all(db)
    return [_describe(spec, states, rows) for spec in get_registry().values()]


@router.get("/status", response_model=ModelsStatus)
def models_status(db: Session = Depends(get_db)) -> ModelsStatus:
    """The default GPU's memory and every model's load state. Per-GPU detail: /v1/status."""
    gpu = gpu_stats(settings.default_gpu)
    states = read_model_states()
    return ModelsStatus(
        gpu=GpuMemory(
            index=settings.default_gpu,
            vram_used_gb=gpu.get("vram_used_gb"),
            vram_total_gb=gpu.get("vram_total_gb"),
        ),
        idle_unload_seconds=default_settings(db).effective.idle_unload_seconds,
        models=[
            ModelState(
                id=model_id,
                state=states.get(model_id, {}).get("state", "idle"),
                vram_used_gb=states.get(model_id, {}).get("vram_used_gb"),
                last_used_at=states.get(model_id, {}).get("last_used_at"),
            )
            for model_id in get_registry()
        ],
    )


@router.get("/{model_id}", response_model=ModelInfo)
def get_model(model_id: str, db: Session = Depends(get_db)) -> ModelInfo:
    """Get info and status for a specific model."""
    spec = _spec_or_404(model_id)
    return _describe(spec, read_model_states(), settings_repository.read_all(db))


class ModelLoadRequest(BaseModel):
    keep_alive: int | None = Field(
        None,
        description=(
            "Seconds to keep model in GPU VRAM. "
            "-1 = until another model needs the GPU, None or 0 = the idle timeout."
        ),
    )


@router.post("/{model_id}/load", response_model=ModelInfo, status_code=202)
def load_model(
    model_id: str,
    req: ModelLoadRequest = Body(default_factory=ModelLoadRequest),
    db: Session = Depends(get_db),
) -> ModelInfo:
    """Ask the model's worker to load it. Poll /api/models/status for progress."""
    spec = _spec_or_404(model_id)
    rows = settings_repository.read_all(db)
    if not resolve(spec, rows).enabled:
        raise HTTPException(status_code=409, detail=f"Model {model_id} is disabled")
    require_worker(spec)
    residency_tasks.load_model.apply_async(args=[model_id, req.keep_alive], queue=spec.queue)
    return _describe(spec, read_model_states(), rows)


@router.delete("/{model_id}/load", status_code=202)
def unload_model(model_id: str) -> None:
    """Ask the model's worker to unload it (standby models too)."""
    spec = _spec_or_404(model_id)
    residency_tasks.unload_model.apply_async(args=[model_id], queue=spec.queue)
