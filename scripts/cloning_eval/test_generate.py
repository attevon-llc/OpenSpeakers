"""Run with: PYTHONPATH=scripts:scripts/cloning_eval pytest scripts/cloning_eval"""

from __future__ import annotations

from pathlib import Path

import generate
import numpy as np
import pytest
import soundfile as sf


def test_a_model_with_a_minimum_clones_a_longer_reference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploaded: dict[str, float] = {}

    def speak(_model: str, _text: str, _voice: str, dest: Path, _timeout: int) -> None:
        sf.write(dest, np.full(int(16000 * 4.6), 0.1, dtype=np.float32), 16000)

    def upload(model_id: str, clip: Path, _timeout: int, _voices: list) -> tuple:
        if clip.name.startswith("source-"):
            uploaded[model_id] = sf.info(clip).duration
        return "voice", "words", "ready"

    models = [{"id": "turbo", "reference_min_seconds": 5.5}, {"id": "dia-1b"}]
    monkeypatch.setattr(generate.api, "api_get", lambda _path: models)
    monkeypatch.setattr(generate, "_speak", speak)
    monkeypatch.setattr(generate, "_upload_and_transcribe", upload)

    monkeypatch.setattr(generate, "_transcribe", lambda _clip: "words")

    manifest = generate.generate(tmp_path, ["turbo", "dia-1b"], 1, 1)

    assert uploaded["turbo"] == pytest.approx(9.2)
    assert uploaded["dia-1b"] == pytest.approx(4.6)
    texts = {c["model"]: c["reference_text"] for c in manifest["clones"]}
    assert texts["turbo"].endswith(generate.EXTRA_REFERENCE_TEXT)
    assert texts["dia-1b"] == generate.SOURCE_TEXTS[0]
    # The clone itself is transcribed, not saved as a voice (it can be under the minimum).
    assert all(c["transcript"] == "words" and "error" not in c for c in manifest["clones"])


def test_the_default_models_are_the_listed_english_cloners(monkeypatch: pytest.MonkeyPatch) -> None:
    def model(model_id: str, clones: bool, languages: list[str]) -> dict:
        return {
            "id": model_id,
            "supports_voice_cloning": clones,
            "supported_languages": languages,
        }

    listed = [
        model("new-cloner", True, ["de", "en"]),
        model("preset-only", False, ["en"]),
        model("german-only", True, ["de"]),
    ]
    monkeypatch.setattr(generate.api, "fetch_models", lambda: listed)

    assert generate.default_models() == ["new-cloner"]
