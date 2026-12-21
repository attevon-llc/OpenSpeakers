"""Threshold and verdict logic of the cloning evaluation, on fake embeddings."""

from __future__ import annotations

import numpy as np
import pytest

from app.eval.calibration import IMPOSTOR_QUANTILE, calibrate

SPEAKERS = ("a", "b", "c", "d")


def _voice(speaker: str, noise: float = 0.0, toward: str | None = None) -> np.ndarray:
    """Orthogonal unit vector per speaker, optionally perturbed or pulled toward another."""
    vec = np.zeros(8, dtype=np.float32)
    vec[SPEAKERS.index(speaker)] = 1.0
    vec[4 + SPEAKERS.index(speaker)] = noise
    if toward:
        vec[SPEAKERS.index(toward)] += 2.0
    return vec / np.linalg.norm(vec)


REFERENCES = {s: _voice(s) for s in SPEAKERS}
SAME = [(s, _voice(s, noise=0.2)) for s in SPEAKERS]


def test_good_clone_passes_and_wrong_voice_fails() -> None:
    result = calibrate(
        REFERENCES,
        SAME,
        {"good": ("a", _voice("a", noise=0.5)), "wrong": ("b", _voice("c"))},
    )

    assert result.clones["good"].passed
    assert result.clones["good"].score == pytest.approx(1 / np.sqrt(1.25))
    wrong = result.clones["wrong"]
    assert not wrong.passed
    assert not wrong.nearest_is_own
    assert wrong.nearest_other == "c"
    assert result.separable


def test_clone_nearer_another_source_fails_even_above_threshold() -> None:
    # Enough honest clones that one outlier does not drag the 99th percentile up to its score.
    clones = {f"{s}{i}": (s, _voice(s, noise=0.3)) for s in SPEAKERS for i in range(20)}
    clones["mixed"] = ("a", _voice("a", toward="b"))

    result = calibrate(REFERENCES, SAME, clones)

    mixed = result.clones["mixed"]
    assert mixed.score > result.threshold
    assert not mixed.passed


def test_threshold_is_the_impostor_quantile() -> None:
    clones = {"x": ("a", _voice("a", toward="b"))}

    result = calibrate(REFERENCES, SAME, clones)

    # 4 same-speaker clips x 3 other references, plus the clone x 3 other references.
    assert result.impostor.n == 15
    impostors = [0.0] * 14 + [2 / np.sqrt(5)]
    assert result.threshold == pytest.approx(np.quantile(impostors, IMPOSTOR_QUANTILE))


def test_scorer_that_cannot_tell_speakers_apart_is_not_separable() -> None:
    same = np.ones(4) / 2
    result = calibrate(
        dict.fromkeys(SPEAKERS, same),
        [(s, same) for s in SPEAKERS],
        {"x": ("a", same)},
    )

    assert not result.separable
    assert not result.clones["x"].passed


@pytest.mark.parametrize("speakers", [("a",), ("a", "b")])
def test_too_little_data_is_refused(speakers: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="speakers|impostor"):
        calibrate({s: _voice(s) for s in speakers}, [(s, _voice(s)) for s in speakers], {})
