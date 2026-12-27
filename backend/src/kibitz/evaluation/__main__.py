"""CLI: python -m kibitz.evaluation --recognizer NAME [--dataset DIR] [--experiment NAME]

Scores a recognizer over labelled frames (format: lab/README.md), prints a summary and
writes the full report as JSON to the experiment's `runs/` folder in the lab (`LAB_DIR`;
`experiments/scratch/` when no experiment is named).
"""

import argparse
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from kibitz.adapters.baseline_recognizers import NullRecognizer, OracleRecognizer
from kibitz.adapters.folder_dataset import DatasetError, FolderDataset
from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.config import Settings
from kibitz.domain.text_filter import keep_title_like
from kibitz.evaluation.lab import (
    SCRATCH,
    LabNotFoundError,
    experiment_dir,
    require_lab,
    screens_dir,
)
from kibitz.evaluation.report import build_report, format_text
from kibitz.ports import Recognizer, TextReader
from kibitz.services.evaluation import evaluate
from kibitz.services.lookup import LookupService
from kibitz.services.recognition import TextLookupRecognizer

# backend/src/kibitz/evaluation/__main__.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[4]


class SetupError(Exception):
    """A recognizer can't be built (missing index or package). The message says how to fix it."""


def _lookup() -> LookupService:
    index = SqliteTitleIndex(Settings().imdb_db_path)
    if index.info() is None:
        raise SetupError(
            f"title index not found at {Settings().imdb_db_path}; run `just build-index`"
        )
    return LookupService(index)


def _rapidocr(_dataset: FolderDataset) -> Recognizer:
    lookup = _lookup()
    try:
        from kibitz.adapters.rapidocr_reader import RapidOcrReader

        reader = RapidOcrReader()
    except ImportError as exc:
        raise SetupError("RapidOCR isn't installed; run `uv sync` (the ocr group)") from exc
    return TextLookupRecognizer("rapidocr+lookup", reader, lookup, region_filter=keep_title_like)


def _claude_cli(_dataset: FolderDataset, crop: bool = False) -> Recognizer:
    """Claude reads the titles via `claude -p` on your subscription (development only).

    No UI-text filter: Claude is asked for titles only, and the filter would drop number titles.
    With `crop`, the photo is first cropped to the TV (`ScreenCropReader`).
    """
    lookup = _lookup()
    if shutil.which("claude") is None:
        raise SetupError("the Claude Code CLI (`claude`) isn't on PATH; install it and sign in")
    from kibitz.adapters.claude_cli_reader import ClaudeCliReader

    settings = Settings()
    model = settings.vision_model
    reader: TextReader = ClaudeCliReader(model=model, config_dir=settings.vision_claude_config_dir)
    if crop:
        try:
            from kibitz.adapters.screen_crop import ScreenCropReader
        except ImportError as exc:
            raise SetupError("OpenCV isn't installed; run `uv sync` (the vision group)") from exc
        reader = ScreenCropReader(reader)
    name = "claude-crop" if crop else "claude-cli"
    return TextLookupRecognizer(f"{name}:{model}+lookup", reader, lookup)


# Wiring: the only place that picks concrete recognizers. Add new strategies here as their
# adapters land (an Anthropic API reader next, for deployment).
RECOGNIZERS: dict[str, Callable[[FolderDataset], Recognizer]] = {
    "oracle": OracleRecognizer,
    "null": lambda _dataset: NullRecognizer(),
    "rapidocr": _rapidocr,
    "claude-cli": _claude_cli,
    "claude-crop": lambda dataset: _claude_cli(dataset, crop=True),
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


def _runs_dir(experiment: str | None) -> Path:
    """`<lab>/experiments/<name>/runs`; the experiment folder must exist (scratch is made)."""
    folder = experiment_dir(require_lab(), experiment)
    if experiment not in (None, SCRATCH) and not folder.is_dir():
        raise LabNotFoundError(f"no experiment folder {folder}")
    return folder / "runs"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m kibitz.evaluation", description="Score a recognizer on labelled frames."
    )
    parser.add_argument("--recognizer", choices=sorted(RECOGNIZERS), required=True)
    parser.add_argument(
        "--dataset", type=Path, help="labelled frames (default: <lab>/data/screens)"
    )
    parser.add_argument(
        "--experiment",
        help="experiment folder in the lab (e.g. 2026-12-19_netflix-recognition); default: scratch",
    )
    parser.add_argument(
        "--out", type=Path, help="report JSON (default: <experiment>/runs/<time>_<name>.json)"
    )
    args = parser.parse_args(argv)

    try:
        dataset_root = args.dataset or screens_dir(require_lab())
        dataset = FolderDataset(dataset_root)
        if dataset.validate() == 0:
            print(
                f"error: no labelled frames in {dataset_root} (see lab/README.md)", file=sys.stderr
            )
            return 1
        recognizer = RECOGNIZERS[args.recognizer](dataset)
        out_dir = None if args.out else _runs_dir(args.experiment)
        outcomes = evaluate(recognizer, dataset)
    except (LabNotFoundError, DatasetError, SetupError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    report = build_report(
        recognizer=recognizer.name,
        dataset=str(dataset_root),
        outcomes=outcomes,
        unlabelled=[p.relative_to(dataset.root).as_posix() for p in dataset.unlabelled()],
        git_sha=_git_sha(),
    )
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    out = args.out or (out_dir or Path()) / f"{stamp}_{recognizer.name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(format_text(report))
    print(f"\nSaved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
