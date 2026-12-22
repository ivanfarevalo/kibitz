from pathlib import Path

import pytest

from kibitz.config import Settings
from kibitz.evaluation.lab import (
    REPO_ROOT,
    LabNotFoundError,
    experiment_dir,
    inbox_dir,
    lab_dir,
    require_lab,
    screens_dir,
)


def test_defaults_to_lab_in_the_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LAB_DIR")
    assert lab_dir(Settings()) == REPO_ROOT / "lab"
    assert lab_dir(Settings(lab_dir="  ")) == REPO_ROOT / "lab"  # type: ignore[arg-type]


def test_lab_dir_comes_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LAB_DIR", str(tmp_path))
    assert lab_dir() == tmp_path


def test_home_is_expanded() -> None:
    assert lab_dir(Settings(lab_dir=Path("~/lab"))) == Path.home() / "lab"


def test_paths_inside_the_lab(tmp_path: Path) -> None:
    assert screens_dir(tmp_path) == tmp_path / "data" / "screens"
    assert inbox_dir(tmp_path) == tmp_path / "data" / "inbox"
    assert experiment_dir(tmp_path, "2026-12-19_x") == tmp_path / "experiments" / "2026-12-19_x"
    assert experiment_dir(tmp_path) == tmp_path / "experiments" / "scratch"


def test_a_lab_without_data_is_an_error_not_an_empty_lab(tmp_path: Path) -> None:
    with pytest.raises(LabNotFoundError, match=r"Set LAB_DIR in \.env"):
        require_lab(Settings(lab_dir=tmp_path))
    (tmp_path / "data").mkdir()
    assert require_lab(Settings(lab_dir=tmp_path)) == tmp_path
