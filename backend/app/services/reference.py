"""Shorten a reference clip to a model's limit at a sentence end, with the matching transcript.

Cloning models pair the reference audio with its text; a hard clip would leave the two out of step.
"""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)

_SENTENCE_END = (".", "!", "?", "。", "！", "？")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?。！？])\s*")


def _words(segments: list[dict]) -> list[dict]:
    """Timed words; a segment without word timing counts as one."""
    words: list[dict] = []
    for seg in segments:
        words.extend(seg.get("words") or [{**seg, "word": seg["text"]}])
    return words


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_SPLIT.split(text.strip()) if s]


def _join(words: list[dict]) -> str:
    # faster-whisper words carry their leading space; some servers' words do not.
    spaced = any(w["word"].startswith(" ") for w in words)
    return ("" if spaced else " ").join(w["word"] for w in words).strip()


def sentence_cut(segments: list[dict], max_seconds: float) -> tuple[float, str] | None:
    """(end time, text) of the longest whole sentences within ``max_seconds``.

    Falls back to whole words when no sentence fits. None when nothing needs cutting.
    """
    words = _words(segments)
    if not words or words[-1]["end"] <= max_seconds:
        return None
    fit = [w for w in words if w["end"] <= max_seconds]
    if not fit:
        return None
    ends = [i for i, w in enumerate(fit) if w["word"].rstrip().endswith(_SENTENCE_END)]
    kept = fit[: ends[-1] + 1] if ends else fit
    return kept[-1]["end"], _join(kept)


def fit_reference(
    path: str, segments: list[dict], edited_text: str | None, max_seconds: float
) -> tuple[str, str] | None:
    """A shortened copy of the clip and its transcript, or None to use the original.

    ``edited_text`` is the user's correction; its sentences are kept when they line up.
    """
    cut = sentence_cut(segments, max_seconds)
    if cut is None:
        return None
    end, text = cut
    if edited_text:
        edited = _sentences(edited_text)
        if len(edited) == len(_sentences(_join(_words(segments)))):
            text = " ".join(edited[: len(_sentences(text))])

    target = Path(settings.AUDIO_OUTPUT_DIR) / "voices" / "_clean"
    target.mkdir(parents=True, exist_ok=True)
    target = target / f"{Path(path).stem}-{int(end * 1000)}ms.wav"
    if not target.exists():
        command = ["ffmpeg", "-y", "-i", path, "-t", f"{end:.3f}", str(target)]
        if subprocess.run(command, capture_output=True, timeout=120).returncode != 0:
            logger.warning("Could not shorten the reference %s", path)
            return None
    return str(target), text
