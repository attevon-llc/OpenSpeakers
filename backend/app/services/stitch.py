"""Join separately generated speech into one WAV."""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np

from app.models._ref_audio import resample

TURN_GAP = 0.35  # seconds of silence between speakers
PART_GAP = 0.15  # between two parts of one speaker
_TARGET_RMS = 0.1
_MAX_GAIN = 10.0
_PEAK = 0.99
_SILENCE = 0.05  # of the peak; quieter samples do not count towards a voice's level


@dataclass
class Part:
    speaker: int
    samples: np.ndarray  # mono float32
    rate: int


def decode(wav: bytes) -> tuple[np.ndarray, int]:
    import soundfile as sf

    samples, rate = sf.read(io.BytesIO(wav), dtype="float32", always_2d=True)
    return samples.mean(axis=1), rate


def _gains(parts: list[Part]) -> dict[int, float]:
    """One gain per speaker, so that all reach the same level and a voice keeps its dynamics."""
    gains = {}
    for speaker in {p.speaker for p in parts}:
        audio = np.concatenate([p.samples for p in parts if p.speaker == speaker])
        peak = float(np.abs(audio).max(initial=0.0))
        if not peak:
            gains[speaker] = 1.0
            continue
        active = audio[np.abs(audio) > _SILENCE * peak].astype(np.float64)
        gain = min(_TARGET_RMS / float(np.sqrt(np.mean(active**2))), _MAX_GAIN)
        gains[speaker] = min(gain, _PEAK / peak)
    return gains


def silence(speaker_changed: bool, rate: int) -> np.ndarray:
    return np.zeros(int((TURN_GAP if speaker_changed else PART_GAP) * rate), np.float32)


def join(parts: list[Part], *, match_levels: bool) -> tuple[bytes, float, int]:
    """(WAV bytes, seconds, sample rate) of the parts in order, at the first part's rate."""
    import soundfile as sf

    rate = parts[0].rate
    gains = _gains(parts) if match_levels else {}
    pieces: list[np.ndarray] = []
    for index, part in enumerate(parts):
        if index:
            pieces.append(silence(part.speaker != parts[index - 1].speaker, rate))
        samples = resample(part.samples, part.rate, rate) * gains.get(part.speaker, 1.0)
        pieces.append(samples)
    audio = np.clip(np.concatenate(pieces), -1.0, 1.0)
    buffer = io.BytesIO()
    sf.write(buffer, audio, rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue(), len(audio) / rate, rate
