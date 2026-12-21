"""Cards and settings that apply without a restart."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.registry import ModelSpec, get_registry
from app.schemas.settings import (
    DefaultSettings,
    DefaultsPatch,
    GpuCard,
    ModelSettings,
    ModelSettingsPatch,
)
from app.services import model_admin

router = APIRouter(tags=["settings"])


def _spec(model_id: str) -> ModelSpec:
    spec = get_registry().get(model_id)
    if spec is None:
        raise model_admin.SettingsError(404, f"Model {model_id!r} not found")
    return spec


@router.get("/gpus", response_model=list[GpuCard])
def list_gpus() -> list[GpuCard]:
    """The cards the stack may use (ALLOWED_GPUS), with their free memory."""
    return model_admin.gpus()


@router.get("/models/{model_id}/settings", response_model=ModelSettings)
def get_model_settings(model_id: str, db: Session = Depends(get_db)) -> ModelSettings:
    return model_admin.model_settings(db, _spec(model_id))


@router.patch("/models/{model_id}/settings", response_model=ModelSettings)
def patch_model_settings(
    model_id: str, patch: ModelSettingsPatch, db: Session = Depends(get_db)
) -> ModelSettings:
    return model_admin.change_model(db, _spec(model_id), patch)


@router.get("/settings/defaults", response_model=DefaultSettings)
def get_defaults(db: Session = Depends(get_db)) -> DefaultSettings:
    return model_admin.default_settings(db)


@router.patch("/settings/defaults", response_model=DefaultSettings)
def patch_defaults(patch: DefaultsPatch, db: Session = Depends(get_db)) -> DefaultSettings:
    return model_admin.change_defaults(db, patch.model_dump(exclude_unset=True))
