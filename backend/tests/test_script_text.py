"""Splitting long text and scripts, and joining the generated parts."""

from __future__ import annotations

import io

import numpy as np
import pytest
import soundfile as sf

from app.core.registry import get_registry
from app.services import stitch
from app.services.script import (
    native_chunks,
    split_marked,
    split_text,
    transcript,
    voice_error,
)


def test_short_text_is_one_piece_unchanged() -> None:
    assert split_text("Hello there.\nBye.", 100) == ["Hello there.\nBye."]


def test_long_text_splits_at_sentence_ends() -> None:
    text = "One two three. Four five six! Seven eight nine? Ten."
    pieces = split_text(text, 32)
    assert pieces == ["One two three. Four five six!", "Seven eight nine? Ten."]


@pytest.mark.parametrize(
    "text",
    ["word " * 200, "a, b, c, " * 50, "x" * 500, "一二三四五。" * 40],
    ids=["no-punctuation", "clauses", "one-word", "cjk"],
)
def test_pieces_never_exceed_the_limit_and_keep_every_character(text: str) -> None:
    pieces = split_text(text, 60)
    assert all(0 < len(p) <= 60 for p in pieces)
    assert "".join("".join(pieces).split()) == "".join(text.split())


def test_marked_text_keeps_the_speaker_on_every_piece() -> None:
    text = "[S1] One two three. Four five six. [S2] Seven eight."
    pieces = split_marked(text, 24)
    assert pieces == ["[S1] One two three.", "[S1] Four five six.", "[S2] Seven eight."]
    lines = split_marked("Speaker 0: Hi.\nSpeaker 1: Yo.", 200)
    assert lines == ["Speaker 0: Hi.\nSpeaker 1: Yo."]


def test_native_chunks_respect_length_and_speaker_count() -> None:
    turns = [(0, "a" * 10), (1, "b" * 10), (2, "c" * 10), (0, "d" * 10)]
    assert [[s for s, _ in c] for c in native_chunks(turns, 100, 2)] == [[0, 1], [2, 0]]
    assert [[s for s, _ in c] for c in native_chunks(turns, 25, 4)] == [[0, 1], [2, 0]]


def test_transcript_numbers_speakers_from_one() -> None:
    assert transcript([(0, "Hi."), (1, "Yo.")]) == "Speaker 1: Hi.\nSpeaker 2: Yo."


@pytest.mark.parametrize(
    ("model", "voiced", "problem"),
    [
        ("kokoro", [False, False, False, False], None),
        ("f5-tts", [True, False], None),
        ("cosyvoice-2", [True, False], "every speaker"),
        ("dia-1b", [False, False], None),
        ("dia-1b", [False, False, False], "2 speakers"),
        ("dia-1b", [True, False], "or none"),
        ("dia-1b", [True, True, True, True], None),
        ("vibevoice-1.5b", [False, False, False, False], None),
        ("fish-speech-s2", [True, False], "or none"),
    ],
)
def test_voice_rules(model: str, voiced: list[bool], problem: str | None) -> None:
    error = voice_error(get_registry()[model], voiced)
    assert (error is None) if problem is None else (problem in error)


def _wav(samples: np.ndarray, rate: int) -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, samples, rate, format="WAV", subtype="FLOAT")
    return buffer.getvalue()


def _tone(level: float, seconds: float, rate: int) -> np.ndarray:
    t = np.arange(int(seconds * rate)) / rate
    return (level * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def _part(speaker: int, level: float, rate: int = 24000) -> stitch.Part:
    return stitch.Part(speaker, *stitch.decode(_wav(_tone(level, 1.0, rate), rate)))


def test_join_resamples_and_adds_a_pause_between_speakers() -> None:
    audio, seconds, rate = stitch.join(
        [_part(0, 0.2), _part(1, 0.2, 44100), _part(1, 0.2)], match_levels=False
    )
    samples, read_rate = sf.read(io.BytesIO(audio), dtype="float32")
    assert rate == read_rate == 24000
    assert seconds == pytest.approx(3.0 + stitch.TURN_GAP + stitch.PART_GAP, abs=0.01)
    assert len(samples) / rate == pytest.approx(seconds, abs=0.01)


def test_join_brings_speakers_to_one_level() -> None:
    audio, _seconds, rate = stitch.join([_part(0, 0.8), _part(1, 0.02)], match_levels=True)
    samples, _ = sf.read(io.BytesIO(audio), dtype="float32")
    loud, quiet = samples[:rate], samples[-rate:]
    assert np.abs(loud).max() == pytest.approx(np.abs(quiet).max(), rel=0.05)
    assert np.abs(samples).max() <= 1.0
