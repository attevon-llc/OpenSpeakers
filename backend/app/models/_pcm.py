"""Streamed audio is 16-bit PCM."""

from __future__ import annotations

import numpy as np


def pcm16(samples) -> bytes:
    """Mono float samples in [-1, 1] as PCM16 bytes."""
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
