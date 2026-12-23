"""What the TTS task does with its audio: transcode it, then queue its scoring."""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import pytest

from app.core.config import settings
from app.db.models import TTSJob
from app.services.audio import FORMATS
from app.tasks import eval_tasks, tts_tasks


@pytest.fixture
def output_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(settings, "AUDIO_OUTPUT_DIR", str(tmp_path))
    return tmp_path


def _ffmpeg(monkeypatch: pytest.MonkeyPatch, outcome: int | type[Exception]) -> list[list[str]]:
    """ffmpeg that writes its target and then exits with ``outcome``, or times out."""
    commands: list[list[str]] = []

    def run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
        commands.append(command)
        Path(command[-1]).write_bytes(b"partial")
        if outcome is subprocess.TimeoutExpired:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.CompletedProcess(command, outcome)

    monkeypatch.setattr(tts_tasks.subprocess, "run", run)
    return commands


@pytest.mark.parametrize(
    ("output_format", "arguments"),
    [
        ("mp3", ["-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3"]),
        ("ogg", ["-c:a", "libvorbis", "-f", "ogg"]),
    ],
)
def test_the_worker_encodes_with_the_shared_arguments(
    output_dir: Path, monkeypatch: pytest.MonkeyPatch, output_format: str, arguments: list[str]
) -> None:
    commands = _ffmpeg(monkeypatch, 0)

    path = tts_tasks._save_audio("job", b"RIFF", "wav", output_format)

    assert list(FORMATS[output_format][1] or ()) == arguments
    assert commands[0][4:-1] == arguments
    assert path == output_dir / f"job.{output_format}"
    assert not (output_dir / "job.wav").exists()


@pytest.mark.parametrize("outcome", [1, subprocess.TimeoutExpired])
def test_a_failed_transcode_keeps_the_wav(
    output_dir: Path, monkeypatch: pytest.MonkeyPatch, outcome: int | type[Exception]
) -> None:
    _ffmpeg(monkeypatch, outcome)

    path = tts_tasks._save_audio("job", b"RIFF", "wav", "mp3")

    assert path == output_dir / "job.wav"
    assert path.read_bytes() == b"RIFF"
    assert not (output_dir / "job.mp3").exists()


def test_no_transcode_for_the_format_it_already_has(
    output_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = _ffmpeg(monkeypatch, 0)

    assert tts_tasks._save_audio("job", b"RIFF", "wav", "wav") == output_dir / "job.wav"
    assert commands == []


@pytest.mark.parametrize("enabled", ["", "f5-tts"])
def test_scoring_is_queued_whether_or_not_kokoro_is_enabled(
    monkeypatch: pytest.MonkeyPatch, enabled: str
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(settings, "ENABLED_MODELS", enabled)
    monkeypatch.setattr(
        eval_tasks.compute_similarity, "apply_async", lambda **task: sent.append(task["queue"])
    )
    job = TTSJob(id=uuid.uuid4(), voice_profile_id=uuid.uuid4(), output_path="/tmp/out.wav")

    tts_tasks._score_similarity(job)

    assert sent == ["tts.kokoro"]
