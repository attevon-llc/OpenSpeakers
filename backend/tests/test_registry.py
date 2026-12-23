"""configs/models.yaml is the one registry."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.registry import get_registry, queue_for, resolve_model
from app.main import app
from tests.model_store import DEFAULT_MODELS, install

QUEUES = {
    "kokoro": "tts.kokoro",
    "vibevoice": "tts",
    "vibevoice-1.5b": "tts",
    "fish-speech-s2": "tts.fish-speech",
    "qwen3-tts": "tts.qwen3",
    "orpheus-3b": "tts.orpheus",
    "f5-tts": "tts.f5-tts",
    "chatterbox": "tts.f5-tts",
    "cosyvoice-2": "tts.f5-tts",
    "parler-tts": "tts.f5-tts",
    "dia-1b": "tts.dia",
}


def test_registry_lists_every_model_with_its_queue() -> None:
    assert set(get_registry()) == DEFAULT_MODELS
    assert {model_id: queue_for(model_id) for model_id in DEFAULT_MODELS} == QUEUES


@pytest.mark.parametrize("model_id", sorted(DEFAULT_MODELS))
def test_registry_flags_match_what_the_class_implements(model_id: str) -> None:
    spec = get_registry()[model_id]
    module, _, name = spec.class_path.rpartition(".")
    cls = getattr(importlib.import_module(module), name)
    assert cls.model_id == model_id
    assert cls.supports_voice_cloning == spec.supports_cloning
    assert cls.supports_streaming == spec.supports_streaming
    assert sorted(cls.supported_languages) == sorted(spec.languages)


def test_live_tier_is_the_small_fast_models() -> None:
    live = {m for m, spec in get_registry().items() if spec.tier == "live"}
    assert live == {"kokoro", "vibevoice"}


def test_aliases_resolve_and_unknown_names_do_not() -> None:
    assert resolve_model("tts-1").id == "kokoro"
    assert resolve_model("tts-1-hd").id == "orpheus-3b"
    assert resolve_model("nope") is None


def test_enabled_models_setting_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ENABLED_MODELS", "kokoro,f5-tts")
    assert set(get_registry()) == {"kokoro", "f5-tts"}


def test_api_models_exposes_registry_fields() -> None:
    body = TestClient(app).get("/api/models").json()
    kokoro = next(m for m in body if m["id"] == "kokoro")
    assert kokoro["tier"] == "live"
    assert kokoro["group"] == "kokoro"
    assert kokoro["license"] == "Apache-2.0"
    assert kokoro["vram_gb"] == 0.5
    assert kokoro["load_seconds"] is None
    assert kokoro["supports_cloning"] is False
    assert kokoro["languages"][0] == "en"
    assert kokoro["queue"] == "tts.kokoro"
    assert kokoro["description"]


def test_an_empty_store_lists_no_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(tmp_path / "empty"))
    assert get_registry() == {}


def test_a_kokoro_only_store_lists_only_kokoro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(tmp_path / "only", "kokoro")
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(tmp_path / "only"))
    assert set(get_registry()) == {"kokoro"}


def _class_estimates() -> dict[str, float]:
    """Each model class's own memory figure, read from its source: importing it needs the worker's ML stack."""
    import ast

    estimates: dict[str, float] = {}
    for spec_id, spec in get_registry().items():
        module, _, name = spec.class_path.rpartition(".")
        source = Path(__file__).parents[1] / (module.replace(".", "/") + ".py")
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node, ast.ClassDef) and node.name == name:
                for item in node.body:
                    target = getattr(item, "targets", [getattr(item, "target", None)])[0]
                    if getattr(target, "id", "") == "vram_gb_estimate" and item.value is not None:
                        estimates[spec_id] = ast.literal_eval(item.value)
    return estimates


def test_the_fit_check_and_each_model_agree_on_its_memory() -> None:
    # The fit check reads the registry. Fish was listed at 8 GB but needs 22, so it was let onto a
    # card with 15 GB free and ran out of memory instead of being refused.
    estimates = _class_estimates()
    assert estimates, "no class declares vram_gb_estimate: the scan is broken"
    registry = get_registry()
    wrong = {i: (registry[i].vram_gb, e) for i, e in estimates.items() if registry[i].vram_gb != e}
    assert wrong == {}
