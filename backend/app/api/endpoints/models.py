"""Model listing, status, and load/unload requests.

The API never loads a model: it reads the state the workers publish and queues their work.
"""

from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel, Field

from app.api.endpoints.system import gpu_stats
from app.core.config import settings
from app.core.registry import ModelSpec, get_registry, model_info
from app.gpu.state import read_states
from app.schemas.models import GpuMemory, ModelInfo, ModelsStatus, ModelState
from app.services.script import MAX_SPEAKERS, MAX_TEXT_CHARS, speaker_note
from app.tasks import residency_tasks

router = APIRouter(prefix="/models", tags=["models"])


def _describe(spec: ModelSpec, states: dict[str, dict]) -> ModelInfo:
    info = model_info(spec)
    info.update(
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
def list_models() -> list[ModelInfo]:
    """List all enabled TTS models and their current status."""
    states = read_states()
    return [_describe(spec, states) for spec in get_registry().values()]


@router.get("/status", response_model=ModelsStatus)
def models_status() -> ModelsStatus:
    """The default GPU's memory and every model's load state. Per-GPU detail: /v1/status."""
    gpu = gpu_stats(settings.GPU_DEVICE_ID)
    states = read_states()
    return ModelsStatus(
        gpu=GpuMemory(
            index=settings.GPU_DEVICE_ID,
            vram_used_gb=gpu.get("vram_used_gb"),
            vram_total_gb=gpu.get("vram_total_gb"),
        ),
        idle_unload_seconds=settings.MODEL_IDLE_TIMEOUT,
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
def get_model(model_id: str) -> ModelInfo:
    """Get info and status for a specific model."""
    return _describe(_spec_or_404(model_id), read_states())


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
) -> ModelInfo:
    """Ask the model's worker to load it. Poll /api/models/status for progress."""
    spec = _spec_or_404(model_id)
    residency_tasks.load_model.apply_async(args=[model_id, req.keep_alive], queue=spec.queue)
    return _describe(spec, read_states())


@router.delete("/{model_id}/load", status_code=202)
def unload_model(model_id: str) -> None:
    """Ask the model's worker to unload it (standby models too)."""
    spec = _spec_or_404(model_id)
    residency_tasks.unload_model.apply_async(args=[model_id], queue=spec.queue)
