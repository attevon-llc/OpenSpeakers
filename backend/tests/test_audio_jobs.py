"""Voice conversion and speech editing: jobs made from an uploaded recording."""

from __future__ import annotations

import io
import sys
import types
import uuid
from pathlib import Path

import pytest

from app.core.config import settings
from app.db.models import JobStatus, TTSJob
from app.models import _ref_audio, chatterbox, cosyvoice
from app.models.base import GenerateRequest, GenerateResult
from app.models.f5_tts import edit_plan
from app.tasks import tts_tasks
from tests.sqlite_app import SqliteApp
from tests.test_job_lifecycle import Manager
from tests.test_script_jobs import _profile


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    monkeypatch.setattr(tts_tasks, "_pub", lambda *_a: None)
    return SqliteApp(tmp_path, monkeypatch)


class Editor(Manager):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list = []

    def _done(self) -> GenerateResult:
        return GenerateResult(b"RIFF", 24000, 2.0)

    def convert(self, source, target, request):
        self.calls.append(("convert", Path(source).read_bytes(), target, request.speed))
        return self._done()

    def edit(self, source, request, spans, durations):
        self.calls.append(("edit", Path(source).read_bytes(), request.text, spans, durations))
        return self._done()


def _post(api: SqliteApp, path: str, **data):
    return api.client.post(
        path, data=data, files={"file": ("take 1.wav", io.BytesIO(b"RIFFsource"), "audio/wav")}
    )


def _job(api: SqliteApp, job_id: str) -> TTSJob:
    with api.sessions() as db:
        return db.get(TTSJob, uuid.UUID(job_id))


def _run(monkeypatch: pytest.MonkeyPatch, manager: Manager, job_id: str) -> None:
    monkeypatch.setattr(tts_tasks.generate_tts, "_manager", manager)
    tts_tasks.generate_tts.run(job_id)


def test_conversion_job_reaches_the_model_and_its_source_is_removed_with_it(
    api: SqliteApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    voice = _profile(api, tmp_path, "ada")
    response = _post(api, "/api/tts/convert", model_id="chatterbox", voice_id=voice)
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    assert api.sent[-1] == ("generate_tts", [job_id], "tts.f5-tts")
    job = _job(api, job_id)
    assert job.text == "Voice conversion of take 1.wav"
    source = Path(job.parameters["source"])
    assert source.is_relative_to(Path(settings.AUDIO_OUTPUT_DIR).resolve())

    model = Editor()
    _run(monkeypatch, model, job_id)

    [(kind, audio, target, speed)] = model.calls
    assert (kind, audio, speed) == ("convert", b"RIFFsource", 1.0)
    assert target.endswith("ada.wav")
    assert _job(api, job_id).status is JobStatus.COMPLETE
    assert api.client.post("/api/tts/jobs/delete", json={"ids": [job_id]}).status_code == 204
    assert not source.exists()


def test_edit_job_passes_the_span_and_the_new_text(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = _post(
        api,
        "/api/tts/edit",
        model_id="f5-tts",
        text="Call me an optimist.",
        start="1.0",
        end="1.5",
        duration="0.75",
    )
    assert response.status_code == 202
    model = Editor()
    _run(monkeypatch, model, response.json()["job_id"])
    assert model.calls == [("edit", b"RIFFsource", "Call me an optimist.", [(1.0, 1.5)], [0.75])]


@pytest.mark.parametrize(
    ("path", "data", "status"),
    [
        ("/api/tts/convert", {"model_id": "kokoro", "voice_id": "x"}, 400),
        ("/api/tts/convert", {"model_id": "chatterbox", "voice_id": str(uuid.uuid4())}, 404),
        ("/api/tts/edit", {"model_id": "chatterbox", "text": "a", "start": 0, "end": 1}, 400),
        ("/api/tts/edit", {"model_id": "f5-tts", "text": "a", "start": 2, "end": 1}, 400),
    ],
)
def test_bad_audio_jobs_queue_nothing(api: SqliteApp, path: str, data: dict, status: int) -> None:
    assert _post(api, path, **data).status_code == status
    assert api.sent == []
    assert not list(Path(settings.AUDIO_OUTPUT_DIR).glob("sources/*"))


def test_capabilities_name_the_audio_features(api: SqliteApp) -> None:
    models = {m["id"]: m for m in api.client.get("/api/models").json()}
    assert "voice_conversion" in models["chatterbox"]["capabilities"]
    assert "voice_conversion" in models["cosyvoice-2"]["capabilities"]
    assert "speech_editing" in models["f5-tts"]["capabilities"]


def test_edit_plan_keeps_everything_but_the_span() -> None:
    plan = edit_plan(total=100, spans=[(0.2, 0.4)], durations=[0.3], rate=100.0)
    assert plan == [("keep", 0, 20), ("new", 30), ("keep", 40, 100)]


def test_cosyvoice_converts_with_the_library_call(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import soundfile as sf

    calls: list = []

    class Engine:
        sample_rate = 24000

        def inference_vc(self, *args, **kwargs):
            calls.append((args, kwargs))
            yield {"tts_speech": "audio"}

    source = tmp_path / "s.wav"
    sf.write(source, [0.1] * 16000, 16000)
    monkeypatch.setattr(cosyvoice, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    model = cosyvoice.CosyVoice2Model()
    model._model, model._loaded = Engine(), True
    monkeypatch.setattr(model, "_result", lambda _chunks: "done")

    assert model.convert(str(source), "target.wav", GenerateRequest(text="")) == "done"
    assert calls == [((str(source), "target.wav"), {"stream": False, "speed": 1.0})]


def test_chatterbox_conversion_reuses_its_loaded_decoder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list = []

    class VC:
        sr = 24000

        def __init__(self, s3gen, device) -> None:
            built.append((s3gen, device))

        def generate(self, audio, target_voice_path):
            return (audio, target_voice_path)

    module = types.ModuleType("chatterbox.vc")
    module.ChatterboxVC = VC
    monkeypatch.setitem(sys.modules, "chatterbox", types.ModuleType("chatterbox"))
    monkeypatch.setitem(sys.modules, "chatterbox.vc", module)
    monkeypatch.setattr(_ref_audio, "prepare_reference_to_file", lambda path, *_a, **_k: path)
    monkeypatch.setattr(_ref_audio, "check_length", lambda _path: None)
    model = chatterbox.ChatterboxModel()
    model._model, model._loaded = types.SimpleNamespace(s3gen="s3", sr=24000), True
    monkeypatch.setattr(model, "_result", lambda wav: wav)

    assert model.convert("in.wav", "me.wav", GenerateRequest(text="")) == ("in.wav", "me.wav")
    assert built == [("s3", "cuda")]
