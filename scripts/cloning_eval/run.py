"""Cloning evaluation entry point; run it through run.sh, which sets up the venv.

Writes manifest.json, report.json and report.md to the work folder. Exit 1 if any clone fails.
"""

from __future__ import annotations

import json
import sys
from argparse import ArgumentParser
from pathlib import Path

from generate import default_models, generate
from report import build_report, load_embedders, to_markdown


def main() -> int:
    parser = ArgumentParser(description="Clone preset voices with every model and score them")
    parser.add_argument("--work", type=Path, required=True, help="Folder for clips and reports")
    parser.add_argument(
        "--models", default="", help="Comma-separated (default: every English cloner)"
    )
    parser.add_argument("--timeout", type=int, default=600, help="Seconds per generation job")
    parser.add_argument("--asr-timeout", type=int, default=180, help="Seconds per transcription")
    parser.add_argument("--score-only", action="store_true", help="Rescore the last run's clips")
    args = parser.parse_args()

    # Load both scorers first: a missing model must not surface after an hour of generation.
    embedders = load_embedders()
    manifest_path = args.work / "manifest.json"
    if args.score_only:
        manifest = json.loads(manifest_path.read_text())
    else:
        models = args.models.split(",") if args.models else default_models()
        manifest = generate(args.work, models, args.timeout, args.asr_timeout)
        manifest_path.write_text(json.dumps(manifest, indent=2))

    report = build_report(args.work, manifest, embedders)
    (args.work / "report.json").write_text(json.dumps(report, indent=2))
    markdown = to_markdown(report)
    (args.work / "report.md").write_text(markdown)
    print(markdown)
    print(f"Report: {args.work / 'report.md'}")
    return 0 if all(c["passed"] for c in report["clones"]) else 1


if __name__ == "__main__":
    sys.exit(main())
