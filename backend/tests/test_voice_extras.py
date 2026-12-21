"""Saving a designed voice, extra reference clips and Dia's two-speaker clip."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.core.config import settings
from app.core.registry import get_registry
from app.db.models import JobStatus, TTSJob, VoiceProfile
from app.models import dia_tts, fish_speech
from app.models.base import GenerateRequest, SpeakerVoice
from app.services.script import two_speaker_clip
from app.tasks import asr_tasks, tts_tasks
from app.tasks.synthesis import plan_script
from tests.sqlite_app import SqliteApp
from tests.test_script_jobs import _profile


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "API_TOKEN", "")
    return SqliteApp(tmp_path, monkeypatch)


def _wav(seconds: float = 2.0) -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, np.full(int(seconds * 8000), 0.1, np.float32), 8000, format="WAV")
    return buffer.getvalue()


def _finished_job(api: SqliteApp, **fields) -> str:
    folder = Path(settings.AUDIO_OUTPUT_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4()
    path = folder / f"{job_id}.wav"
    path.write_bytes(_wav())
    values = {"status": JobStatus.COMPLETE, "output_path": str(path), "parameters": {}} | fields
    job = TTSJob(id=job_id, model_id="qwen3-voice-design", text="A designed line.", **values)
    with api.sessions() as db:
        db.add(job)
        db.commit()
    return str(job_id)


def _save(api: SqliteApp, job_id: str, model_id: str = "qwen3-tts"):
    body = {"job_id": job_id, "name": "Narrator", "model_id": model_id}
    return api.client.post("/api/voices/from-job", json=body)


def test_a_result_becomes_a_saved_voice_with_its_transcript(api: SqliteApp) -> None:
    job_id = _finished_job(api)
    response = _save(api, job_id)
    assert response.status_code == 201
    voice = response.json()
    assert voice["reference_text"] == "A designed line."
    assert voice["reference_text_status"] == "manual"
    with api.sessions() as db:
        clip = Path(db.get(VoiceProfile, uuid.UUID(voice["id"])).reference_audio_path)
        output = Path(db.get(TTSJob, uuid.UUID(job_id)).output_path)
    assert clip != output and clip.read_bytes() == output.read_bytes()
    assert ("align_reference", [voice["id"]], "tts.asr") in api.sent


@pytest.mark.parametrize(
    ("fields", "model_id", "status"),
    [
        ({"status": JobStatus.FAILED}, "qwen3-tts", 409),
        ({"parameters": {"script": {}}}, "qwen3-tts", 400),
        ({}, "kokoro", 400),
    ],
)
def test_only_a_finished_single_voice_result_can_be_saved(
    api: SqliteApp, fields: dict, model_id: str, status: int
) -> None:
    assert _save(api, _finished_job(api, **fields), model_id).status_code == status


def _add_clip(api: SqliteApp, voice: str, seconds: float = 2.0, **data):
    files = {"reference_audio": ("more.wav", io.BytesIO(_wav(seconds)), "audio/wav")}
    return api.client.post(f"/api/voices/{voice}/clips", data=data, files=files)


def test_extra_clips_are_listed_without_paths_and_removed(
    api: SqliteApp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list = []
    monkeypatch.setattr(
        asr_tasks.transcribe_clip, "apply_async", lambda args, **_options: sent.append(args)
    )
    voice = _profile(api, tmp_path, "ada")
    typed = _add_clip(api, voice, reference_text="Second take.").json()["extra_references"]
    listed = _add_clip(api, voice).json()["extra_references"]
    assert [c["reference_text"] for c in listed] == ["Second take.", None]
    assert set(listed[0]) == {"id", "reference_text"}
    assert sent == [[voice, listed[1]["id"]]]

    with api.sessions() as db:
        path = Path(db.get(VoiceProfile, uuid.UUID(voice)).extra_references[0]["path"])
    assert path.exists()
    assert api.client.delete(f"/api/voices/{voice}/clips/{typed[0]['id']}").status_code == 204
    assert not path.exists()
    remaining = api.client.get(f"/api/voices/{voice}").json()["extra_references"]
    assert [c["id"] for c in remaining] == [listed[1]["id"]]


def test_a_long_extra_clip_is_refused(api: SqliteApp, tmp_path: Path) -> None:
    voice = _profile(api, tmp_path, "ada")
    assert _add_clip(api, voice, seconds=16).status_code == 400
    assert api.client.get(f"/api/voices/{voice}").json()["extra_references"] == []


def test_extra_clips_come_from_the_profile_never_from_the_request(
    api: SqliteApp, tmp_path: Path
) -> None:
    voice = _profile(api, tmp_path, "ada")
    _add_clip(api, voice, reference_text="Second take.")
    with api.sessions() as db:
        _voice, extra = tts_tasks._voice_inputs(
            db,
            "fish-speech-s2",
            voice,
            uuid.UUID(voice),
            {"extra_references": [["/etc/passwd", "x"]]},
        )
        assert [text for _path, text in extra["extra_references"]] == ["Second take."]
        _voice, extra = tts_tasks._voice_inputs(
            db, "kokoro", "en-female-1", None, {"extra_references": [["/etc/passwd", "x"]]}
        )
        assert "extra_references" not in extra


def _fish(monkeypatch: pytest.MonkeyPatch) -> tuple:
    model = fish_speech.FishSpeechModel()
    seen: list = []
    monkeypatch.setattr(model, "_reference", lambda path, text: (path, text))
    monkeypatch.setattr(model, "_render", lambda text, refs, _r: seen.append((text, refs)))
    return model, seen


def test_fish_tags_every_clip_with_its_speaker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model, seen = _fish(monkeypatch)
    main = tmp_path / "a.wav"
    main.write_bytes(b"x")
    extra = {"ref_text": "One.", "extra_references": [("b.wav", "Two.")]}
    model.generate(GenerateRequest(text="Hi.", voice_id=str(main), extra=extra))
    voices = [
        SpeakerVoice("a.wav", "One.", (("b.wav", "Two."),)),
        SpeakerVoice("c.wav", "Three."),
    ]
    model.generate_dialogue([(0, "Hi."), (1, "Yo.")], voices, GenerateRequest(text=""))

    assert seen[0][1] == [(str(main), "<|speaker:0|>One."), ("b.wav", "<|speaker:0|>Two.")]
    assert [text for _path, text in seen[1][1]] == [
        "<|speaker:0|>One.",
        "<|speaker:0|>Two.",
        "<|speaker:1|>Three.",
    ]


def _speakers(*voices: tuple[str | None, str]) -> list[GenerateRequest]:
    return [GenerateRequest(text="", voice_id=v, extra={"ref_text": text}) for v, text in voices]


def test_dia_speaks_both_parts_from_one_two_speaker_clip() -> None:
    clip = ("both.wav", "[S1] Hello. [S2] Hi there.")
    [call] = plan_script(get_registry()["dia-1b"], [(1, "Yo."), (0, "Hey.")], _speakers(clip, clip))
    assert call.turns == [(1, "Yo."), (0, "Hey.")]
    assert call.voices == [SpeakerVoice(*clip)]
    assert two_speaker_clip(_speakers(clip, clip))


def test_dia_goes_turn_by_turn_with_an_ordinary_clip() -> None:
    clip = ("one.wav", "Hello.")
    calls = plan_script(get_registry()["dia-1b"], [(0, "Yo."), (1, "Hey.")], _speakers(clip, clip))
    assert [c.turns for c in calls] == [None, None]


def test_dia_voices_the_dialogue_from_the_clip(monkeypatch: pytest.MonkeyPatch) -> None:
    model = dia_tts.DiaTTSModel()
    requests: list = []
    monkeypatch.setattr(model, "generate", requests.append)
    voice = SpeakerVoice("both.wav", "[S1] Hello. [S2] Hi.")
    model.generate_dialogue([(1, "Yo."), (0, "Hey.")], [voice], GenerateRequest(text=""))
    assert requests[0].text == "[S2] Yo. [S1] Hey."
    assert requests[0].voice_id == "both.wav"
    assert requests[0].extra["ref_text"] == voice.ref_text
