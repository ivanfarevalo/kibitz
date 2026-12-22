"""Where the recognition lab lives: datasets and experiment runs, shared by every checkout.

`LAB_DIR` (in `.env`, which `just setup` links into every git worktree) points at the lab folder.
Unset, the lab is `lab/` in this checkout, ignored by git.

    <lab>/data/screens/<service>/   labelled photos + JSON sidecars
    <lab>/data/inbox/               photos waiting to be imported
    <lab>/experiments/<name>/runs/  evaluation reports (`scratch/` when no experiment is named)
"""

from pathlib import Path

from kibitz.config import Settings

SCRATCH = "scratch"

# backend/src/kibitz/evaluation/lab.py -> repository root
REPO_ROOT = Path(__file__).resolve().parents[4]


class LabNotFoundError(Exception):
    """The lab folder has no data/: usually LAB_DIR is missing from this checkout's .env."""


def lab_dir(settings: Settings | None = None) -> Path:
    configured = (settings or Settings()).lab_dir
    return configured.expanduser() if configured is not None else REPO_ROOT / "lab"


def require_lab(settings: Settings | None = None) -> Path:
    """The lab folder, or a clear error instead of silently starting an empty one."""
    lab = lab_dir(settings)
    if not (lab / "data").is_dir():
        raise LabNotFoundError(
            f"no lab data at {lab / 'data'}. Set LAB_DIR in .env to your lab folder "
            "(`just setup` links .env into worktrees), or create that folder to start a lab here."
        )
    return lab


def screens_dir(lab: Path) -> Path:
    return lab / "data" / "screens"


def inbox_dir(lab: Path) -> Path:
    return lab / "data" / "inbox"


def experiment_dir(lab: Path, name: str | None = None) -> Path:
    return lab / "experiments" / (name or SCRATCH)
