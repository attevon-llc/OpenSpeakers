"""configs/models.yaml is the one registry."""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.registry import get_registry, queue_for, resolve_model
from app.main import app

ALL_MODELS = {
    "kokoro",
    "vibevoice",
    "vibevoice-1.5b",
    "fish-speech-s2",
    "qwen3-tts",
    "f5-tts",
    "chatterbox",
    "orpheus-3b",
    "cosyvoice-2",
    "parler-tts",
    "dia-1b",
}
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
    assert set(get_registry()) == ALL_MODELS
    assert {model_id: queue_for(model_id) for model_id in ALL_MODELS} == QUEUES


@pytest.mark.parametrize("model_id", sorted(ALL_MODELS))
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
