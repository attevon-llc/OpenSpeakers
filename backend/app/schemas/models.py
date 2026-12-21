from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ModelInfo(BaseModel):
    id: str
    name: str
    description: str
    supports_voice_cloning: bool
    supports_streaming: bool
    supports_speed: bool = False
    supports_pitch: bool = False
    supports_dialogue: bool = False
    dialogue_format: str = ""
    help_text: str = ""
    supported_languages: list[str]
    hf_repo: str
    vram_gb_estimate: float
    is_loaded: bool
    status: str  # "available" | "loading" | "loaded" | "unloading"
    group: str
    queue: str
    tier: str  # "live" | "quality"
    license: str
    languages: list[str]
    vram_gb: float
    load_seconds: float | None = None
    supports_cloning: bool
    standby: bool = False  # if True, model stays loaded between requests
    max_speakers: int  # speakers in a script
    max_text_chars: int
    requires_voice: bool
    speaker_note: str  # this model's rule for speakers' voices, empty if none
    keep_alive_seconds_remaining: float | None = None  # None = no TTL set; -1 or inf = indefinite


class GpuMemory(BaseModel):
    index: int
    vram_used_gb: float | None
    vram_total_gb: float | None


class ModelState(BaseModel):
    id: str
    state: str  # "idle" | "loading" | "loaded" | "unloading"
    vram_used_gb: float | None = None
    last_used_at: str | None = None


class ModelsStatus(BaseModel):
    gpu: GpuMemory
    idle_unload_seconds: int
    models: list[ModelState]


class FeedModel(BaseModel):
    """One model in the status feed a gateway merges with its own."""

    id: str
    name: str
    kind: str = "speech"
    state: Literal["stopped", "loading", "ready", "unloading"]
    gpu: int
    vram_mb: int
    expected_load_s: float | None
    since: int | None = Field(description="Epoch seconds of the last state change")
    busy: bool
    available: bool = True
    reason: str | None = None
    source: str = "openspeakers"


class FeedPool(BaseModel):
    """One GPU that workers are placed on. Sizes are null when the API cannot read it."""

    name: str
    gpu: int
    limit_mb: int | None
    used_mb: int | None


class StatusFeed(BaseModel):
    updated_at: int
    pools: list[FeedPool]
    models: list[FeedModel]
