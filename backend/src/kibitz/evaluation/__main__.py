"""CLI: python -m kibitz.evaluation --recognizer NAME [--dataset DIR] [--out FILE]

Scores a recognizer over labelled frames (format: lab/README.md), prints a summary and
writes the full report as JSON (default: lab/runs/, which is gitignored).
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from kibitz.adapters.baseline_recognizers import NullRecognizer, OracleRecognizer
from kibitz.adapters.folder_dataset import DatasetError, FolderDataset
from kibitz.config import Settings
from kibitz.evaluation.report import build_report, format_text
from kibitz.ports import Recognizer
from kibitz.services.evaluation import evaluate

# backend/src/kibitz/evaluation/__main__.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[4]

# Wiring: the only place that picks concrete recognizers. Real ones (OCR, vision LLM, ...)
# are added here as their adapters land.
RECOGNIZERS: dict[str, Callable[[FolderDataset], Recognizer]] = {
    "oracle": OracleRecognizer,
    "null": lambda _dataset: NullRecognizer(),
}


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 - developer tool, git on PATH
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return Settings().git_sha


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m kibitz.evaluation", description="Score a recognizer on labelled frames."
    )
    parser.add_argument("--recognizer", choices=sorted(RECOGNIZERS), required=True)
    parser.add_argument("--dataset", type=Path, default=REPO_ROOT / "lab" / "data" / "screens")
    parser.add_argument(
        "--out", type=Path, help="report JSON (default: lab/runs/<time>_<name>.json)"
    )
    args = parser.parse_args(argv)

    try:
        dataset = FolderDataset(args.dataset)
        recognizer = RECOGNIZERS[args.recognizer](dataset)
        outcomes = evaluate(recognizer, dataset)
    except DatasetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not outcomes:
        print(f"error: no labelled frames in {args.dataset} (see lab/README.md)", file=sys.stderr)
        return 1

    report = build_report(
        recognizer=recognizer.name,
        dataset=str(args.dataset),
        outcomes=outcomes,
        unlabelled=[p.name for p in dataset.unlabelled()],
        git_sha=_git_sha(),
    )
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    out = args.out or REPO_ROOT / "lab" / "runs" / f"{stamp}_{recognizer.name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(format_text(report))
    print(f"\nSaved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
