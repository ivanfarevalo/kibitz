"""Where the recognition lab lives: datasets and experiment runs, shared by every checkout.

`KIBITZ_LAB_DIR` points at the lab folder (set it in your shell profile, not `.env`, so every
git worktree sees the same data). Unset, the lab is `lab/` in this checkout, ignored by git.

    <lab>/data/screens/<service>/   labelled photos + JSON sidecars
    <lab>/data/inbox/               photos waiting to be imported
    <lab>/experiments/<name>/runs/  evaluation reports (`scratch/` when no experiment is named)
"""

import os
from collections.abc import Mapping
from pathlib import Path

ENV_VAR = "KIBITZ_LAB_DIR"
SCRATCH = "scratch"

# backend/src/kibitz/evaluation/lab.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[4]


def lab_dir(environ: Mapping[str, str] = os.environ) -> Path:
    raw = environ.get(ENV_VAR, "").strip()
    return Path(raw).expanduser() if raw else REPO_ROOT / "lab"


def screens_dir(environ: Mapping[str, str] = os.environ) -> Path:
    return lab_dir(environ) / "data" / "screens"


def inbox_dir(environ: Mapping[str, str] = os.environ) -> Path:
    return lab_dir(environ) / "data" / "inbox"


def experiment_dir(name: str | None = None, environ: Mapping[str, str] = os.environ) -> Path:
    return lab_dir(environ) / "experiments" / (name or SCRATCH)
