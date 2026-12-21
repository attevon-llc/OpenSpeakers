"""Model and GPU settings as the UI reads and writes them."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class GpuCard(BaseModel):
    """An allowed card; sizes are null when the API cannot read it."""

    index: int
    name: str
    vram_total_gb: float | None
    vram_free_gb: float | None


class GpuFit(GpuCard):
    problem: str | None = Field(description="Why this model cannot go on the card")


class DefaultsPatch(BaseModel):
    """A field left out is unchanged; null returns it to the value from the environment."""

    model_config = ConfigDict(extra="forbid")

    idle_unload_seconds: int | None = Field(None, ge=0, le=86_400, description="0 = never")
    memory_cap_gb: float | None = Field(None, ge=0, le=1000, description="0 = no cap")


class ModelSettingsPatch(DefaultsPatch):
    gpu: int | None = Field(None, description="Host index; null = automatic")
    enabled: bool | None = None
    keep_loaded: bool | None = None


class EffectiveDefaults(BaseModel):
    idle_unload_seconds: int
    memory_cap_gb: float | None


class DefaultSettings(BaseModel):
    idle_unload_seconds: int | None
    memory_cap_gb: float | None
    effective: EffectiveDefaults


class EffectiveModel(EffectiveDefaults):
    gpu: int


class ModelSettings(BaseModel):
    model_id: str
    vram_gb: float
    gpu: int | None
    enabled: bool
    keep_loaded: bool
    idle_unload_seconds: int | None = Field(description="Null = the global default")
    memory_cap_gb: float | None = Field(description="Null = the global default")
    effective: EffectiveModel
    gpus: list[GpuFit]
