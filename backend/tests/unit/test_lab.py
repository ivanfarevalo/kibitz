from pathlib import Path

from kibitz.evaluation.lab import REPO_ROOT, experiment_dir, inbox_dir, lab_dir, screens_dir


def test_defaults_to_lab_in_the_checkout() -> None:
    assert lab_dir({}) == REPO_ROOT / "lab"
    assert lab_dir({"KIBITZ_LAB_DIR": "  "}) == REPO_ROOT / "lab"


def test_env_var_points_every_path_at_the_shared_lab(tmp_path: Path) -> None:
    env = {"KIBITZ_LAB_DIR": str(tmp_path)}
    assert screens_dir(env) == tmp_path / "data" / "screens"
    assert inbox_dir(env) == tmp_path / "data" / "inbox"
    assert experiment_dir("2026-12-19_x", env) == tmp_path / "experiments" / "2026-12-19_x"
    assert experiment_dir(None, env) == tmp_path / "experiments" / "scratch"


def test_home_is_expanded() -> None:
    assert lab_dir({"KIBITZ_LAB_DIR": "~/lab"}) == Path.home() / "lab"
