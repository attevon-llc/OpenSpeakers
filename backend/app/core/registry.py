"""The model registry, read from ``configs/models.yaml``.

Shared by the API (listing, routing, validation) and the workers (loading). Imports no ML
library: model classes import theirs inside ``load()``.
"""

from __future__ import annotations

import importlib
import logging
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from app.core.config import settings

logger = logging.getLogger(__name__)

ASR_QUEUE = "tts.asr"  # transcription; no model of models.yaml uses it

_CONFIG_PATHS = (
    Path("/app/configs/models.yaml"),  # inside a container
    Path(__file__).resolve().parents[3] / "configs" / "models.yaml",  # checkout
)


@dataclass(frozen=True)
class ModelSpec:
    id: str
    class_path: str
    queue: str
    group: str
    tier: str
    hf_repo: str
    supports_cloning: bool
    supports_streaming: bool
    languages: list[str]
    license: str
    vram_gb: float
    load_seconds: float | None = None
    description: str = ""
    enabled: bool = True
    standby: bool = False
    exit_on_unload: bool = False
    requires_voice: bool = False
    free_voice: bool = False
    default_voice: str | None = None
    reference_max_seconds: float | None = None  # longest reference clip the model takes
    reference_min_seconds: float | None = None  # shortest, not counting silence at the ends
    max_chunk_chars: int = 500  # longest text of one generation call
    native_speakers: int = 0  # speakers one call can voice; 0 = turn by turn
    native_voices: bool = False  # the multi-speaker call takes a reference per speaker
    voice_pattern: str | None = None
    voices: list[str] = field(default_factory=list)
    voice_meta: dict[str, dict] = field(default_factory=dict)  # name, language, gender, ...
    params: list[dict] = field(default_factory=list)  # settings sent in ``extra``
    tags: list[str] = field(default_factory=list)  # inline markers the model reads
    tag_hint: str = ""
    seed: bool = True  # whether a seed changes the output
    aliases: list[str] = field(default_factory=list)
    openai_voices: dict[str, str] = field(default_factory=dict)
    requires: list[str] = field(default_factory=list)  # globs under MODEL_STORE_ROOT
    best_for: str = ""
    voice_design: bool = False  # speaks in a voice invented from a written description
    supports_conversion: bool = False  # says a recording in another voice
    supports_editing: bool = False  # re-speaks part of a recording
    multi_reference: bool = False  # clones from several clips of one voice

    def load_class(self) -> type:
        module, _, name = self.class_path.rpartition(".")
        return getattr(importlib.import_module(module), name)


def _config_path() -> Path:
    override = os.environ.get("MODELS_CONFIG")
    for path in (Path(override),) if override else _CONFIG_PATHS:
        if path.is_file():
            return path
    raise FileNotFoundError("configs/models.yaml not found (mount ./configs at /app/configs)")


@lru_cache
def _all_specs() -> dict[str, ModelSpec]:
    data = yaml.safe_load(_config_path().read_text())
    specs = {}
    for model_id, raw in data["models"].items():
        raw = dict(raw)
        voices = raw.pop("voices", [])
        raw["voices"] = [voice["id"] for voice in voices]
        raw["voice_meta"] = {voice["id"]: voice for voice in voices}
        specs[model_id] = ModelSpec(id=model_id, class_path=raw.pop("class"), **raw)
    return specs


@lru_cache
def _in_store(root: str, patterns: tuple[str, ...]) -> bool:
    """Checked once per process: newly downloaded weights show up after a restart."""
    return all(any(Path(root).glob(pattern)) for pattern in patterns)


def model_spec(model_id: str) -> ModelSpec:
    """One model's entry, whether or not it is enabled here."""
    return _all_specs()[model_id]


def get_registry() -> dict[str, ModelSpec]:
    """Enabled models whose weights are present, in file order."""
    wanted = settings.enabled_model_list
    return {
        model_id: spec
        for model_id, spec in _all_specs().items()
        if spec.enabled
        and (not wanted or model_id in wanted)
        and _in_store(settings.MODEL_STORE_ROOT, tuple(spec.requires))
    }


def resolve_model(name: str) -> ModelSpec | None:
    """Look up an enabled model by id or alias."""
    registry = get_registry()
    if name in registry:
        return registry[name]
    return next((spec for spec in registry.values() if name in spec.aliases), None)


def queue_for(model_id: str) -> str:
    return get_registry()[model_id].queue


def gpu_env_name(queue: str) -> str:
    """The variable that places a queue's worker: ``tts`` is MAIN, ``tts.f5-tts`` is F5."""
    group = queue.partition(".")[2].split("-")[0] or "main"
    return f"GPU_DEVICE_ID_{group.upper()}"


def gpu_for(spec: ModelSpec) -> int:
    """Host GPU index of the model's worker; GPU_DEVICE_ID unless the worker has its own."""
    return int(os.environ.get(gpu_env_name(spec.queue)) or settings.GPU_DEVICE_ID)


def queue_names() -> list[str]:
    return sorted({spec.queue for spec in _all_specs().values()})


def capabilities(spec: ModelSpec) -> list[str]:
    flags = {
        "speech": True,
        "voice_cloning": spec.supports_cloning,
        "streaming": spec.supports_streaming,
        "multi_speaker": spec.native_speakers > 1,
        "voice_design": spec.voice_design,
        "voice_conversion": spec.supports_conversion,
        "speech_editing": spec.supports_editing,
        "multi_reference": spec.multi_reference,
    }
    return [name for name, on in flags.items() if on]


def model_info(spec: ModelSpec) -> dict:
    """API metadata: the class's UI hints, with the registry's facts on top."""
    info: dict = {}
    try:
        info = spec.load_class()().get_info()
    except ImportError as exc:
        logger.warning("No class metadata for %s: %s", spec.id, exc)
    info.update(
        id=spec.id,
        name=info.get("name") or spec.id,
        description=spec.description,
        best_for=spec.best_for,
        capabilities=capabilities(spec),
        group=spec.group,
        queue=spec.queue,
        tier=spec.tier,
        license=spec.license,
        languages=spec.languages,
        supported_languages=spec.languages,
        hf_repo=spec.hf_repo,
        vram_gb=spec.vram_gb,
        vram_gb_estimate=spec.vram_gb,
        load_seconds=spec.load_seconds,
        supports_cloning=spec.supports_cloning,
        supports_voice_cloning=spec.supports_cloning,
        supports_streaming=spec.supports_streaming,
        standby=spec.standby,
        params=spec.params,
        tags=spec.tags,
        tag_hint=spec.tag_hint,
        seed=spec.seed,
        reference_max_seconds=spec.reference_max_seconds,
        reference_min_seconds=spec.reference_min_seconds,
        is_loaded=False,
        status="available",
    )
    info.setdefault("supports_speed", False)
    info.setdefault("supports_pitch", False)
    info.setdefault("supports_dialogue", False)
    info.setdefault("dialogue_format", "")
    info.setdefault("help_text", "")
    return info
