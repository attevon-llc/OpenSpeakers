"""Data-derived pass threshold for cloned-voice speaker similarity.

Pure logic over speaker embeddings, so it works for any scorer. An *impostor* pair is a clip
against the reference of a different speaker; a *same-speaker* pair is a second clip of a
reference's own voice. The threshold is a high quantile of the impostor scores. A clone passes
when it scores above that threshold and its own source is the nearest reference.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from app.eval.similarity import cosine_similarity

IMPOSTOR_QUANTILE = 0.99
MIN_IMPOSTOR_PAIRS = 10


@dataclass(frozen=True)
class Distribution:
    n: int
    min: float
    median: float
    max: float

    @classmethod
    def of(cls, scores: list[float]) -> Distribution:
        return cls(len(scores), min(scores), float(np.median(scores)), max(scores))


@dataclass(frozen=True)
class Verdict:
    score: float
    nearest_other: str
    nearest_other_score: float
    nearest_is_own: bool
    passed: bool


@dataclass(frozen=True)
class Calibration:
    threshold: float
    impostor: Distribution
    same_speaker: Distribution
    # False when real same-speaker pairs do not all clear the threshold: distrust the verdicts.
    separable: bool
    clones: dict[str, Verdict]


def _against_references(
    embedding: np.ndarray, references: Mapping[str, np.ndarray]
) -> dict[str, float]:
    return {speaker: cosine_similarity(embedding, ref) for speaker, ref in references.items()}


def calibrate(
    references: Mapping[str, np.ndarray],
    same_speaker: list[tuple[str, np.ndarray]],
    clones: Mapping[str, tuple[str, np.ndarray]],
) -> Calibration:
    """Score every clone against every reference.

    Args:
        references: speaker -> embedding of the clip that was cloned.
        same_speaker: (speaker, embedding) of further real clips of those voices.
        clones: clone id -> (source speaker, embedding).

    Raises:
        ValueError: with fewer than two speakers or too few pairs to calibrate.
    """
    if len(references) < 2 or not same_speaker:
        raise ValueError("calibration needs two or more speakers and same-speaker pairs")

    positives: list[float] = []
    impostors: list[float] = []
    for speaker, embedding in same_speaker:
        scores = _against_references(embedding, references)
        positives.append(scores.pop(speaker))
        impostors.extend(scores.values())

    clone_scores = {
        clone_id: (speaker, _against_references(embedding, references))
        for clone_id, (speaker, embedding) in clones.items()
    }
    for speaker, scores in clone_scores.values():
        impostors.extend(score for other, score in scores.items() if other != speaker)

    if len(impostors) < MIN_IMPOSTOR_PAIRS:
        raise ValueError(f"only {len(impostors)} impostor pairs; need {MIN_IMPOSTOR_PAIRS}")
    threshold = float(np.quantile(impostors, IMPOSTOR_QUANTILE))

    verdicts: dict[str, Verdict] = {}
    for clone_id, (speaker, scores) in clone_scores.items():
        own = scores[speaker]
        other = max((s for s in scores if s != speaker), key=scores.__getitem__)
        nearest_is_own = own > scores[other]
        verdicts[clone_id] = Verdict(
            own, other, scores[other], nearest_is_own, nearest_is_own and own > threshold
        )

    return Calibration(
        threshold=threshold,
        impostor=Distribution.of(impostors),
        same_speaker=Distribution.of(positives),
        separable=min(positives) > threshold,
        clones=verdicts,
    )
