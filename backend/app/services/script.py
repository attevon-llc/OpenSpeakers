"""Long text and multi-speaker scripts: limits, splitting and per-model speaker rules.

Pure functions, shared by the API (validation) and the worker (planning). Splitting is by hand
because no sentence library is in the worker lock files.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from app.core.registry import ModelSpec

MAX_SPEAKERS = 4
MAX_TURNS = 500
MAX_TEXT_CHARS = 20_000  # about 25 minutes of speech

Turn = tuple[int, str]  # (speaker index from 0, text)

# Where to cut, best first: sentence ends and newlines, then clauses, then spaces.
_CUTS = (
    re.compile(r"(?<=[.!?…])[\"')\]]*\s+|(?<=[。！？])|\n+"),
    re.compile(r"(?<=[,;:])\s+|(?<=[，、；：])"),
    re.compile(r"\s+"),
)
_MARKER = re.compile(r"(\[S\d\]|Speaker\s*\d+\s*:)")


def _atoms(text: str, limit: int, level: int = 0) -> list[str]:
    """Pieces of ``text`` within ``limit``, each keeping its trailing whitespace."""
    if len(text) <= limit:
        return [text]
    if level == len(_CUTS):
        return [text[i : i + limit] for i in range(0, len(text), limit)]
    ends = [m.end() for m in _CUTS[level].finditer(text) if 0 < m.end() < len(text)]
    bounds = [0, *ends, len(text)]
    return [
        atom
        for start, end in zip(bounds, bounds[1:], strict=False)
        for atom in _atoms(text[start:end], limit, level + 1)
    ]


def split_text(text: str, limit: int) -> list[str]:
    """``text`` as pieces of at most ``limit`` characters, cut at sentence ends where possible."""
    if len(text) <= limit:
        return [text]
    pieces = [""]
    for atom in _atoms(text, limit):
        if len((pieces[-1] + atom).strip()) > limit:
            pieces.append("")
        pieces[-1] += atom
    return [p.strip() for p in pieces if p.strip()]


def split_marked(text: str, limit: int) -> list[str]:
    """Like ``split_text`` for text with ``[S1]`` or ``Speaker 0:`` markers: each piece keeps
    the marker of the speaker it belongs to."""
    if len(text) <= limit:
        return [text]
    parts = _MARKER.split(text)
    lines = [("", parts[0]), *zip(parts[1::2], parts[2::2], strict=True)]
    pieces: list[str] = []
    for marker, body in lines:
        for piece in split_text(body.strip(), max(1, limit - len(marker) - 1)):
            if piece:
                pieces.append(f"{marker} {piece}".strip())
    joiner = "\n" if "Speaker" in text else " "
    chunks = pieces[:1]
    for previous, piece in zip(pieces, pieces[1:], strict=False):
        marked = _MARKER.match(previous) is not None and _MARKER.match(piece) is not None
        same_speaker = marked and previous.split()[0] == piece.split()[0]
        if not same_speaker and len(chunks[-1]) + len(joiner) + len(piece) <= limit:
            chunks[-1] += joiner + piece
        else:
            chunks.append(piece)
    return chunks


def split_turns(turns: Sequence[Turn], limit: int) -> list[Turn]:
    return [(speaker, piece) for speaker, text in turns for piece in split_text(text, limit)]


def native_chunks(turns: Sequence[Turn], limit: int, max_speakers: int) -> list[list[Turn]]:
    """Group turns into calls of at most ``limit`` characters and ``max_speakers`` voices."""
    chunks: list[list[Turn]] = []
    size = 0
    speakers: set[int] = set()
    for speaker, text in split_turns(turns, limit):
        if not chunks or size + len(text) > limit or len(speakers | {speaker}) > max_speakers:
            chunks.append([])
            size, speakers = 0, set()
        chunks[-1].append((speaker, text))
        size += len(text)
        speakers.add(speaker)
    return chunks


def two_speaker_clip(speakers: Sequence) -> bool:
    """Two speakers sharing one saved clip whose transcript marks both, as [S1] and [S2]."""
    if len(speakers) != 2 or not speakers[0].voice_id:
        return False
    text = speakers[0].extra.get("ref_text", "")
    return speakers[0].voice_id == speakers[1].voice_id and "[S1]" in text and "[S2]" in text


def transcript(turns: Sequence[Turn], name: Callable[[int], str] | None = None) -> str:
    """The script as the job's readable text."""
    name = name or (lambda speaker: f"Speaker {speaker + 1}")
    return "\n".join(f"{name(speaker)}: {text}" for speaker, text in turns)


def voice_error(spec: ModelSpec, voiced: Sequence[bool]) -> str | None:
    """Why this model cannot speak a script whose speakers have (or lack) these voices."""
    if spec.requires_voice and not all(voiced):
        return f"Model {spec.id} needs a saved voice for every speaker"
    if len(voiced) < 2 or not spec.native_speakers:
        return None
    if any(voiced) and not all(voiced):
        return f"Model {spec.id}: give every speaker a saved voice, or none"
    if not any(voiced) and len(voiced) > spec.native_speakers:
        return (
            f"Model {spec.id} can invent voices for only {spec.native_speakers} speakers; "
            "give each speaker a saved voice"
        )
    return None


def speaker_note(spec: ModelSpec) -> str:
    """The rule of ``voice_error`` in words, for the UI."""
    if spec.requires_voice:
        return "Every speaker needs a saved voice."
    if not spec.native_speakers:
        return ""
    invented = f"up to {spec.native_speakers} invented voices"
    note = f"Give every speaker a saved voice, or none for {invented}."
    if not spec.native_voices:
        note += (
            " One saved clip of two people, with [S1] and [S2] in its transcript, voices both "
            "when chosen for both speakers."
        )
    return note
