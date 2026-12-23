"""``scripts/test_all_models.py --cloning`` covers every model the API says can clone."""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from app.core import registry
from app.core.config import settings
from app.main import app
from tests.model_store import install

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "test_all_models.py"


@pytest.fixture
def smoke(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    if not SCRIPT.is_file():
        pytest.fail(f"{SCRIPT} is missing: run the unit tier from a repository checkout")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")  # the script sets it when absent
    spec = importlib.util.spec_from_file_location("smoke_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)  # dataclasses look it up
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """``GET /api/models`` of an install holding every model's weights."""
    store = tmp_path / "every"
    for model_id in registry._all_specs():
        install(store, model_id)
    monkeypatch.setattr(settings, "MODEL_STORE_ROOT", str(store))
    return TestClient(app).get("/api/models").json()


def _run(
    smoke: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    listed: list[dict],
    references: dict[str, str] | None = None,
    **args,
):
    """Run the cloning suite with the network steps replaced; return the targets.

    ``references`` collects the language of the reference each model was cloned from.
    """
    ran: list[dict] = []
    made: list[str] = []

    def fake_reference(language, _timeout):
        made.append(language)
        return smoke.Reference(Path(f"ref-{language}.wav"), "text", language)

    def fake_run(model, reference, _timeout, _keep):
        ran.append(model)
        if references is not None:
            references[model["id"]] = reference.language
        return smoke.CloningResult(model_id=model["id"], status="pass")

    monkeypatch.setattr(smoke, "fetch_models", lambda: listed)
    monkeypatch.setattr(smoke, "generate_kokoro_reference", fake_reference)
    monkeypatch.setattr(smoke, "run_cloning_test", fake_run)
    monkeypatch.setattr(smoke.time, "sleep", lambda _s: None)
    options = {"models": "", "skip": "", "timeout": 1, "keep": False, **args}
    assert smoke.run_cloning_suite(argparse.Namespace(**options)) == 0
    assert len(made) == len(set(made)), "each reference is made once"
    return ran


def test_cloning_suite_runs_every_model_that_clones(
    smoke: ModuleType, listed: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    cloners = {k for k, s in registry._all_specs().items() if s.enabled and s.supports_cloning}
    assert cloners
    assert {m["id"] for m in _run(smoke, monkeypatch, listed)} == cloners


def test_cloning_suite_honours_models_and_skip(
    smoke: ModuleType, listed: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _run(smoke, monkeypatch, listed, models="f5-tts,dia-1b,kokoro", skip="dia-1b")
    assert [m["id"] for m in ran] == ["f5-tts"]


def test_each_target_is_asked_to_speak_a_language_it_has(
    smoke: ModuleType, listed: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict] = []

    def post(_path, payload):
        sent.append(payload)
        return {"job_id": "j"}

    monkeypatch.setattr(smoke, "api_post", post)
    targets = smoke.cloning_targets(listed)
    for model in targets:
        smoke.submit_clone_job(model, "voice")
    assert len(sent) == len(targets) > 0
    for model, payload in zip(targets, sent, strict=True):
        assert payload["language"] in model["supported_languages"], model["id"]
        if "en" not in model["supported_languages"]:
            assert payload["text"] != smoke.CLONING_GEN_TEXT, model["id"]


def test_a_language_checkpoint_clones_from_a_reference_in_its_language(
    smoke: ModuleType, listed: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Speaker similarity across languages measures the transfer, not the cloning: a French model fed
    # an English reference scored 0.28 while it spoke clear French.
    references: dict[str, str] = {}
    _run(smoke, monkeypatch, listed, references, models="f5-tts,f5-tts-fr,f5-tts-de,f5-tts-ja")

    assert references == {"f5-tts": "en", "f5-tts-fr": "fr", "f5-tts-de": "en", "f5-tts-ja": "ja"}


def test_a_model_that_needs_a_voice_is_left_to_the_cloning_run(
    smoke: ModuleType, listed: list[dict]
) -> None:
    # The API refuses it without one (400), so the generation run would always fail it.
    generated = {m["id"] for m in smoke.generation_targets(listed)}
    cloned = {m["id"] for m in smoke.cloning_targets(listed)}
    needs_voice = {m["id"] for m in listed if m["requires_voice"]}

    assert needs_voice and not needs_voice & generated
    assert needs_voice <= cloned
    assert generated | cloned == {m["id"] for m in listed}


def test_the_generation_run_honours_models_and_skip(smoke: ModuleType, listed: list[dict]) -> None:
    chosen = smoke.generation_targets(listed, "kokoro,f5-tts,f5-tts-fr", "f5-tts")
    assert [m["id"] for m in chosen] == ["kokoro"]
