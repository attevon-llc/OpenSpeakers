"""Each model offers the settings, voices and tags of its pinned upstream release."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.registry import get_registry
from app.main import app
from app.services.speech import is_builtin_voice
from tests.sqlite_app import SqliteApp
from tests.test_openai_api import Worker

# The .pt files of VibeVoice's demo/voices/streaming_model.
VIBEVOICE_PRESETS = [
    "de-Spk0_man",
    "de-Spk1_woman",
    "en-Carter_man",
    "en-Davis_man",
    "en-Emma_woman",
    "en-Frank_man",
    "en-Grace_woman",
    "en-Mike_man",
    "fr-Spk0_man",
    "fr-Spk1_woman",
    "in-Samuel_man",
    "it-Spk0_woman",
    "it-Spk1_man",
    "jp-Spk0_man",
    "jp-Spk1_woman",
    "kr-Spk0_woman",
    "kr-Spk1_man",
    "nl-Spk0_man",
    "nl-Spk1_woman",
    "pl-Spk0_man",
    "pl-Spk1_woman",
    "pt-Spk0_woman",
    "pt-Spk1_man",
    "sp-Spk0_woman",
    "sp-Spk1_man",
]

# https://github.com/nari-labs/dia#generation-guidelines
DIA_TAGS = """(laughs) (clears throat) (sighs) (gasps) (coughs) (singing) (sings) (mumbles) (beep)
(groans) (sniffs) (claps) (screams) (inhales) (exhales) (applause) (burps) (humming) (sneezes)
(chuckle) (whistles)"""


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


def _models(client: TestClient) -> dict[str, dict]:
    return {m["id"]: m for m in client.get("/api/models").json()}


def _params(client: TestClient, model_id: str) -> dict[str, dict]:
    return {p["key"]: p for p in _models(client)[model_id]["params"]}


def _voices(client: TestClient, model_id: str) -> dict[str, dict]:
    return {v["id"]: v for v in client.get(f"/api/voices/builtin/{model_id}").json()}


def test_every_default_is_inside_its_own_range(client: TestClient) -> None:
    ranges = [
        (model_id, param)
        for model_id, model in _models(client).items()
        for param in model["params"]
        if param["type"] == "range"
    ]
    assert ranges
    for model_id, param in ranges:
        assert param["min"] <= param["default"] <= param["max"], (model_id, param["key"])


@pytest.mark.parametrize(
    ("model_id", "defaults"),
    [
        ("vibevoice-1.5b", {"cfg_scale": 1.3, "ddpm_steps": 10}),
        ("vibevoice", {"cfg_scale": 1.5, "ddpm_steps": 5}),
        ("fish-speech-s2", {"temperature": 0.8, "top_p": 0.8, "chunk_length": 300}),
        ("orpheus-3b", {"top_p": 0.8, "repetition_penalty": 1.3, "max_tokens": 1200}),
        (
            "qwen3-tts",
            {"temperature": 0.9, "top_p": 1.0, "top_k": 50, "max_new_tokens": 8192},
        ),
        ("f5-tts", {"nfe_step": 32, "cross_fade_duration": 0.15}),
        ("dia-1b", {"cfg_scale": 4.0, "temperature": 1.8, "max_tokens": 3072}),
        ("parler-tts", {"temperature": 1.0}),
    ],
)
def test_defaults_are_upstreams(client: TestClient, model_id: str, defaults: dict) -> None:
    params = _params(client, model_id)
    assert {key: params[key]["default"] for key in defaults} == defaults


def test_dead_and_unsupported_options_are_gone(client: TestClient) -> None:
    models = _models(client)
    assert "speaker_id" not in _params(client, "vibevoice-1.5b")
    assert models["vibevoice-1.5b"]["languages"] == ["en", "zh"]
    assert models["f5-tts"]["languages"] == ["en", "zh"]
    assert not {"ko", "pl"} & set(models["kokoro"]["languages"])
    assert sorted(models["cosyvoice-2"]["languages"]) == sorted(
        ["zh", "en", "fr", "es", "ja", "ko", "it", "ru", "de"]
    )
    assert models["chatterbox"]["tags"] == []  # tags belong to Chatterbox Turbo
    assert len(models["fish-speech-s2"]["languages"]) > 70


def test_tags_and_seed(client: TestClient) -> None:
    models = _models(client)
    assert " ".join(models["dia-1b"]["tags"]) == " ".join(DIA_TAGS.split())
    assert {"[laughter]", "[breath]", "[cough]", "<strong></strong>"} <= set(
        models["cosyvoice-2"]["tags"]
    )
    assert {"<sniffle>", "<groan>"} <= set(models["orpheus-3b"]["tags"])
    assert {m for m, info in models.items() if not info["seed"]} == {"kokoro", "orpheus-3b"}
    assert models["cosyvoice-2"]["supports_speed"] is True
    assert models["f5-tts"]["reference_max_seconds"] == 12


def test_kokoro_lists_all_voices_once(client: TestClient) -> None:
    voices = _voices(client, "kokoro")
    assert len(voices) == 54
    assert "en-female-1" not in voices  # still accepted, not listed twice
    assert voices["ef_dora"] == {
        "id": "ef_dora",
        "name": "Dora",
        "language": "es",
        "gender": "female",
        "description": None,
        "model_id": "kokoro",
    }
    spec = get_registry()["kokoro"]
    assert is_builtin_voice(spec, "en-female-1")
    assert is_builtin_voice(spec, "af_heart,af_bella")


def test_vibevoice_lists_every_preset_file(client: TestClient) -> None:
    from app.models.vibevoice import BUILTIN_VOICES

    assert sorted(BUILTIN_VOICES.values()) == sorted(VIBEVOICE_PRESETS)
    assert set(_voices(client, "vibevoice")) == set(BUILTIN_VOICES)


def test_speakers_carry_language_gender_and_description(client: TestClient) -> None:
    qwen = _voices(client, "qwen3-tts")
    assert qwen["Uncle_Fu"]["language"] == "zh"
    assert qwen["Uncle_Fu"]["gender"] == "male"
    assert "Sichuan" in qwen["Eric"]["description"]
    assert {"tara", "dan"} <= set(_voices(client, "orpheus-3b"))
    parler = _voices(client, "parler-tts")
    assert {"Jon", "Lea", "Jenna", "default-female"} <= set(parler)
    assert len(parler) == 6 + 34


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/tts/generate", {"model_id": "f5-tts", "text": "Hi."}),
        ("/api/tts/batch", {"model_id": "f5-tts", "lines": ["Hi."]}),
        (
            "/api/tts/script",
            {
                "model_id": "f5-tts",
                "speakers": [{}],
                "turns": [{"speaker": 0, "text": "Hi."}],
            },
        ),
        ("/v1/audio/speech", {"model": "f5-tts", "input": "Hi."}),
    ],
)
def test_a_setting_out_of_range_is_refused(api: SqliteApp, path: str, body: dict) -> None:
    response = api.client.post(path, json={**body, "extra": {"nfe_step": 4000}})
    assert response.status_code == 400
    assert "nfe_step" in response.text
    assert api.sent == []


def test_wrong_type_is_refused(api: SqliteApp) -> None:
    body = {"model_id": "f5-tts", "text": "Hi.", "extra": {"remove_silence": "yes"}}
    assert api.client.post("/api/tts/generate", json=body).status_code == 400


@pytest.mark.parametrize(
    ("body", "language", "extra"),
    [
        ({"model": "kokoro", "voice": "ff_siwis"}, "fr", {}),
        ({"model": "kokoro", "voice": "alloy"}, "en", {}),
        ({"model": "qwen3-tts", "voice": "Sohee"}, "ko", {}),
        (
            {"model": "qwen3-tts", "voice": "Ryan", "language": "de", "extra": {"top_k": 20}},
            "de",
            {"top_k": 20},
        ),
    ],
)
def test_openai_speech_takes_language_and_settings(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch, body: dict, language: str, extra: dict
) -> None:
    from app.tasks import tts_tasks

    worker = Worker(api)
    monkeypatch.setattr(tts_tasks.generate_tts, "apply_async", worker)

    response = api.client.post(
        "/v1/audio/speech", json={"input": "Hi.", "response_format": "wav", **body}
    )

    assert response.status_code == 200
    parameters = worker.jobs[0][0].parameters
    assert (parameters["language"], parameters["extra"]) == (language, extra)
