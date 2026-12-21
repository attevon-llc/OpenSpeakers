"""Score a manifest's clips with both speaker models and write the JSON and markdown report."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

import jiwer
import numpy as np

from app.eval import similarity
from app.eval.calibration import IMPOSTOR_QUANTILE, Calibration, calibrate

PYANNOTE_MODEL = "pyannote/wespeaker-voxceleb-resnet34-LM"
_WORDS = jiwer.Compose(
    [
        jiwer.ToLowerCase(),
        jiwer.RemovePunctuation(),
        jiwer.RemoveMultipleSpaces(),
        jiwer.Strip(),
        jiwer.ReduceToListOfListOfWords(),
    ]
)

Embedder = Callable[[Path], np.ndarray]


def _pyannote_embedder() -> Embedder:
    # https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM (whole-file embedding);
    # the in-memory {"waveform", "sample_rate"} input is pyannote.audio.core.io.AudioFile.
    import torch
    from pyannote.audio import Inference, Model

    model = Model.from_pretrained(os.environ.get("PYANNOTE_EMBEDDING", PYANNOTE_MODEL))
    inference = Inference(model, window="whole")

    def embed(path: Path) -> np.ndarray:
        waveform = torch.from_numpy(similarity.load_audio_mono_16k(path)).unsqueeze(0)
        return np.asarray(inference({"waveform": waveform, "sample_rate": 16000})).reshape(-1)

    return embed


def load_embedders() -> dict[str, Embedder]:
    return {"ecapa": similarity.speaker_embedding, "wespeaker": _pyannote_embedder()}


def word_error_rate(expected: str, heard: str | None) -> float | None:
    if not heard:
        return None
    heard = re.sub(r"\[S\d\]", "", heard)
    return float(
        jiwer.wer(expected, heard, reference_transform=_WORDS, hypothesis_transform=_WORDS)
    )


def _calibrate_scorer(work: Path, manifest: dict, embed: Embedder) -> Calibration:
    sources = manifest["sources"]
    references = {s: embed(work / info["reference"]) for s, info in sources.items()}
    same = [(s, embed(work / clip)) for s, info in sources.items() for clip in info["same_speaker"]]
    clones = {
        f"{c['model']}/{c['source']}": (c["source"], embed(work / c["audio"]))
        for c in manifest["clones"]
        if c["audio"]
    }
    return calibrate(references, same, clones)


def build_report(work: Path, manifest: dict, embedders: dict[str, Embedder]) -> dict:
    """A clone passes only if it was generated and passes under every scorer."""
    scorers = {name: _calibrate_scorer(work, manifest, fn) for name, fn in embedders.items()}
    clones = []
    for clone in manifest["clones"]:
        key = f"{clone['model']}/{clone['source']}"
        verdicts = {n: asdict(c.clones[key]) for n, c in scorers.items() if key in c.clones}
        # Manifests written before per-model references have no reference_text.
        source_text = clone.get("reference_text") or manifest["sources"][clone["source"]]["text"]
        clones.append(
            clone
            | {
                "scores": verdicts,
                "wer": word_error_rate(clone["text"], clone.get("transcript")),
                "source_wer": word_error_rate(source_text, clone.get("source_transcript")),
                "passed": bool(verdicts) and all(v["passed"] for v in verdicts.values()),
            }
        )
    calibration = {}
    for name, result in scorers.items():
        calibration[name] = asdict(result)
        del calibration[name]["clones"]
    return {
        "impostor_quantile": IMPOSTOR_QUANTILE,
        "calibration": calibration,
        "sources": manifest["sources"],
        "clones": clones,
    }


def _number(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def to_markdown(report: dict) -> str:
    lines = [
        "# Cloning evaluation",
        "",
        f"Threshold = {report['impostor_quantile']:.0%} quantile of the impostor scores (other-speaker"
        " source clips and clones against the wrong reference). A clone passes a scorer when it"
        " is above that and its own source is the nearest of the references.",
        "",
        "| Scorer | Threshold | Impostor n / median / max | Same speaker n / min / median |"
        " Separable |",
        "|---|---|---|---|---|",
    ]
    for name, c in report["calibration"].items():
        imp, same = c["impostor"], c["same_speaker"]
        lines.append(
            f"| {name} | {c['threshold']:.3f} | {imp['n']} / {imp['median']:.3f} / {imp['max']:.3f}"
            f" | {same['n']} / {same['min']:.3f} / {same['median']:.3f}"
            f" | {'yes' if c['separable'] else 'NO: verdicts unreliable'} |"
        )
    names = list(report["calibration"])
    headers = " | ".join(f"{name} (best other)" for name in names)
    lines += [
        "",
        f"| Model | Source | {headers} | Clone WER | Source WER | Result |",
        "|---" * (len(names) + 5) + "|",
    ]
    for clone in report["clones"]:
        cells = []
        for name in names:
            v = clone["scores"].get(name)
            cells.append(f"{v['score']:.3f} ({v['nearest_other_score']:.3f})" if v else "-")
        lines.append(
            f"| {clone['model']} | {clone['source']} | {' | '.join(cells)} |"
            f" {_number(clone['wer'])} | {_number(clone['source_wer'])} |"
            f" {'pass' if clone['passed'] else 'FAIL'} |"
        )
    errors = [c for c in report["clones"] if c.get("error")]
    if errors:
        lines += ["", "## Errors", ""]
        lines += [f"- {c['model']}/{c['source']}: {c['error']}" for c in errors]
    return "\n".join(lines) + "\n"
