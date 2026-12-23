"""Unit tests for :mod:`app.models._ref_audio`.

These tests are pure: they synthesise audio with numpy, write it to ``tmp_path``
via soundfile, and exercise the helper. No DB, no Celery, no GPU. They cover the
documented edge cases from the Phase 2 plan: stereo->mono, resampling, silence
trimming, all-silence rejection, loudness normalisation safety, length clipping
with fade-out, dead-channel detection, missing files, and on-disk caching.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.core.config import settings
from app.models._ref_audio import (
    ReferenceAudioError,
    check_length,
    prepare_reference,
    prepare_reference_to_file,
)


def _tone(seconds: float, sr: int, freq: float = 440.0, amplitude: float = 0.3) -> np.ndarray:
    """Synthesise a mono sine wave."""
    t = np.arange(int(seconds * sr)) / sr
    return (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _silence(seconds: float, sr: int) -> np.ndarray:
    return np.zeros(int(seconds * sr), dtype=np.float32)


def _write(path: Path, audio: np.ndarray, sr: int) -> Path:
    sf.write(str(path), audio, sr)
    return path


def test_stereo_to_mono(tmp_path: Path) -> None:
    sr = 24_000
    left = _tone(2.0, sr, freq=440.0)
    right = _tone(2.0, sr, freq=660.0)
    stereo = np.stack([left, right], axis=-1)
    src = _write(tmp_path / "stereo.wav", stereo, sr)

    audio, out_sr = prepare_reference(src, target_sr=sr, normalize_loudness=False)

    assert out_sr == sr
    assert audio.ndim == 1
    assert audio.dtype == np.float32
    assert np.all(np.isfinite(audio))


def test_resample_to_target_sr(tmp_path: Path) -> None:
    src_sr = 48_000
    target_sr = 24_000
    seconds = 2.0
    src = _write(tmp_path / "hi_sr.wav", _tone(seconds, src_sr), src_sr)

    audio, out_sr = prepare_reference(
        src,
        target_sr=target_sr,
        trim_silence=False,
        normalize_loudness=False,
    )

    assert out_sr == target_sr
    expected = int(seconds * target_sr)
    # Resampling can introduce a small filter-tail delta; allow a generous window.
    assert abs(len(audio) - expected) < 100


def test_silence_trim_removes_leading_silence(tmp_path: Path) -> None:
    sr = 24_000
    audio = np.concatenate([_silence(0.5, sr), _tone(1.0, sr)])
    src = _write(tmp_path / "leading_silence.wav", audio, sr)

    out, out_sr = prepare_reference(src, target_sr=sr, normalize_loudness=False)

    assert out_sr == sr
    duration = len(out) / sr
    assert 0.85 <= duration <= 1.15, f"trimmed duration {duration:.3f}s outside expected window"


def test_all_silence_raises(tmp_path: Path) -> None:
    sr = 24_000
    src = _write(tmp_path / "silent.wav", _silence(2.0, sr), sr)

    with pytest.raises(ReferenceAudioError):
        prepare_reference(src, target_sr=sr)


def test_loudness_normalization_no_clipping(tmp_path: Path) -> None:
    sr = 24_000
    # Low-amplitude tone; without the cap, scaling to RMS=0.1 from RMS~0.0007
    # would produce gain in the hundreds and clip badly.
    quiet = _tone(2.0, sr, amplitude=0.001)
    src = _write(tmp_path / "quiet.wav", quiet, sr)

    out, _ = prepare_reference(
        src,
        target_sr=sr,
        trim_silence=False,
        normalize_loudness=True,
        target_rms=0.1,
    )

    peak = float(np.max(np.abs(out)))
    assert peak <= 0.99 + 1e-6, f"loudness normalisation produced clipping: peak={peak}"


def test_max_seconds_clip(tmp_path: Path) -> None:
    sr = 24_000
    src = _write(tmp_path / "long.wav", _tone(20.0, sr), sr)

    out, _ = prepare_reference(
        src,
        target_sr=sr,
        max_seconds=10.0,
        trim_silence=False,
        normalize_loudness=False,
    )

    duration = len(out) / sr
    assert 9.9 <= duration <= 10.05, f"unexpected clipped duration {duration:.3f}s"
    # Last sample should be near zero from the cosine fade-out window.
    assert abs(float(out[-1])) < 0.05, f"fade-out not applied: tail sample={out[-1]:.4f}"


def test_dead_channel_picks_louder(tmp_path: Path) -> None:
    sr = 24_000
    seconds = 2.0
    left = _tone(seconds, sr, amplitude=0.3)
    right = _silence(seconds, sr)
    stereo = np.stack([left, right], axis=-1)
    src = _write(tmp_path / "dead_right.wav", stereo, sr)

    out, _ = prepare_reference(
        src,
        target_sr=sr,
        trim_silence=False,
        normalize_loudness=False,
    )

    # If we'd averaged, peak amplitude would be ~0.15 (half). Picking the louder
    # channel should preserve ~0.3.
    peak = float(np.max(np.abs(out)))
    assert peak > 0.25, f"dead-channel detection failed: peak={peak:.3f} suggests averaging"


def test_corrupt_path_raises(tmp_path: Path) -> None:
    bogus = tmp_path / "does_not_exist.wav"
    with pytest.raises(ReferenceAudioError):
        prepare_reference(bogus, target_sr=24_000)


def test_cache_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "AUDIO_OUTPUT_DIR", str(tmp_path))

    sr = 24_000
    src = _write(tmp_path / "ref.wav", _tone(2.0, sr), sr)

    first = prepare_reference_to_file(src, target_sr=sr, max_seconds=5.0)
    assert first.exists()
    first_bytes = first.read_bytes()
    first_mtime = first.stat().st_mtime

    second = prepare_reference_to_file(src, target_sr=sr, max_seconds=5.0)
    assert second == first
    # Same args + same source mtime → cache hit, file should not be rewritten.
    assert second.stat().st_mtime == first_mtime
    assert second.read_bytes() == first_bytes


# A compressed file bounds its bytes, not its samples. The peak is measured in a process of its
# own (this one's high-water mark is already set by other tests); VmHWM starts afresh at exec.
_PEAK_PROBE = """
import sys
from app.services.voices import short_reference

def peak_mib():
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM"):
            return int(line.split()[1]) / 1024

short_reference(sys.argv[1], 3.0)  # loads the audio libraries, so they are not counted
before = peak_mib()
problem = short_reference(sys.argv[2], 3.0)
print(peak_mib() - before)
print(problem)
"""


def _decode_growth(tmp_path: Path, long_file: Path) -> tuple[float, str]:
    """(peak memory growth in MiB, verdict) of the API's reference check on ``long_file``."""
    warm = _write(tmp_path / "warm.wav", _tone(4.0, 48_000), 48_000)
    child = subprocess.run(
        [sys.executable, "-c", _PEAK_PROBE, str(warm), str(long_file)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    )
    growth, verdict = child.stdout.strip().split("\n", 1)
    return float(growth), verdict


def _silent_flac(path: Path, seconds: int, sr: int, channels: int) -> Path:
    block = np.zeros((sr, channels), dtype=np.int16)
    with sf.SoundFile(str(path), "w", sr, channels, format="FLAC", subtype="PCM_16") as out:
        for _ in range(seconds):
            out.write(block)
    return path


def test_a_long_flac_is_not_decoded_whole(tmp_path: Path) -> None:
    long_file = _silent_flac(tmp_path / "long.flac", 20 * 60, 48_000, 2)
    assert long_file.stat().st_size < 1_000_000

    growth, verdict = _decode_growth(tmp_path, long_file)

    assert growth < 300
    assert "silent or too short" in verdict


def test_a_flac_declaring_a_huge_rate_is_bounded_too(tmp_path: Path) -> None:
    """A limit in seconds alone leaves the sample count to whoever wrote the header."""
    hostile = _silent_flac(tmp_path / "hostile.flac", 60, 655_350, 8)

    growth, verdict = _decode_growth(tmp_path, hostile)

    assert growth < 600
    assert "silent or too short" in verdict


def test_the_fallback_decoder_is_bounded_too(tmp_path: Path) -> None:
    """M4A is not a libsndfile format: librosa reads it through ffmpeg."""
    long_file = tmp_path / "long.m4a"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        + ["-t", "1200", "-c:a", "aac", str(long_file)],
        check=True,
        timeout=300,
    )

    growth, verdict = _decode_growth(tmp_path, long_file)

    assert growth < 300
    assert "silent or too short" in verdict


def test_a_short_clip_is_decoded_whole(tmp_path: Path) -> None:
    src = _write(tmp_path / "four.wav", _tone(4.0, 48_000), 48_000)

    audio, sr = prepare_reference(src, target_sr=24_000)

    assert len(audio) / sr == pytest.approx(4.0, abs=0.05)


def test_a_cut_recording_is_not_reported_as_its_full_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the first 120 s are decoded, so a longer source is "at least" that long."""
    monkeypatch.setattr(settings, "AUDIO_OUTPUT_DIR", str(tmp_path))
    source = _write(tmp_path / "long.wav", _tone(150.0, 16_000), 16_000)
    prepared = prepare_reference_to_file(source, 16_000, trim_silence=False)

    with pytest.raises(ReferenceAudioError, match="at least 120 s long"):
        check_length(str(prepared))


# -- the first upload does not pay for librosa's compile ------------------------------------


def test_warm_up_runs_the_resample_and_trim_a_first_upload_would(monkeypatch) -> None:
    from app.models import _ref_audio

    calls: list[str] = []
    real_resample, real_trim = _ref_audio.resample, _ref_audio._trim_silence
    monkeypatch.setattr(
        _ref_audio, "resample", lambda a, o, t: calls.append("resample") or real_resample(a, o, t)
    )
    monkeypatch.setattr(_ref_audio, "_trim_silence", lambda a: calls.append("trim") or real_trim(a))

    _ref_audio.warm_up()

    assert calls == ["resample", "trim"]


def test_the_backend_warms_reference_audio_at_start_off_the_request_path(monkeypatch) -> None:
    # librosa compiles its numba kernels on first use: 50 s on a busy machine, which the first
    # voice upload after every restart used to wait for.
    import asyncio
    import threading

    from app import main
    from app.db import migrations
    from app.models import _ref_audio

    ran_in: list[str] = []
    done = threading.Event()

    def warm_up() -> None:
        ran_in.append(threading.current_thread().name)
        done.set()

    monkeypatch.setattr(migrations, "run_migrations", lambda: None)
    monkeypatch.setattr(_ref_audio, "warm_up", warm_up)

    async def start() -> None:
        async with main.lifespan(main.app):
            pass

    asyncio.run(start())

    assert done.wait(10)
    assert ran_in and ran_in[0] != threading.main_thread().name
