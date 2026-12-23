from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ModelParam(BaseModel):
    """One setting of a model, sent in a request's ``extra`` under ``key``."""

    key: str
    label: str
    type: Literal["range", "text", "toggle", "voice"]
    min: float | None = None
    max: float | None = None
    step: float | None = None
    default: float | bool | None = None
    max_length: int | None = None
    placeholder: str | None = None
    hint: str | None = None
    examples: list[str] | None = None
    applies: Literal["preset", "clone"] | None = Field(
        None, description="Only used with a built-in voice, or only with a saved one"
    )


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
    enabled: bool = True
    status: str  # "available" | "loading" | "loaded" | "unloading" | "offline" (no worker)
    best_for: str = ""
    capabilities: list[str] = []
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
    params: list[ModelParam] = []
    tags: list[str] = []
    tag_hint: str = ""
    seed: bool = True
    reference_max_seconds: float | None = None
    reference_min_seconds: float | None = None
    keep_alive_seconds_remaining: float | None = None  # None = no TTL set; -1 or inf = indefinite


class GpuMemory(BaseModel):
    index: int
    vram_used_gb: float | None
    vram_total_gb: float | None


class ModelState(BaseModel):
    id: str
    state: str  # "idle" | "loading" | "loaded" | "unloading" | "offline" (no worker)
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
