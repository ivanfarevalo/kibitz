"""The `python -m kibitz.indexing` entry point, as the nightly job runs it."""

from pathlib import Path

import pytest
from imdb_fixture import write_imdb_fixture

from kibitz.indexing.__main__ import main
from kibitz.indexing.imdb import DEFAULT_MIN_TITLES


def _args(tmp_path: Path, *extra: str) -> list[str]:
    raw = write_imdb_fixture(tmp_path / "raw")
    return ["--raw-dir", str(raw), "--out", str(tmp_path / "imdb.db"), "--no-download", *extra]


def test_cli_builds_and_prints_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # The recent-title floor is off: whether a fixture title counts as recent depends on the year.
    assert main(_args(tmp_path, "--min-titles", "1", "--recent-min-votes", "500")) == 0
    assert (tmp_path / "imdb.db").is_file()
    assert '"titles": 11' in capsys.readouterr().out


def test_cli_applies_the_default_floor_and_exits_nonzero(tmp_path: Path) -> None:
    # The fixture has 11 titles, far below the default floor: the build must refuse.
    assert main(_args(tmp_path)) == 1
    assert not (tmp_path / "imdb.db").exists()


def test_default_floor_is_below_a_real_build() -> None:
    # A real 500-vote build had 96,546 titles on 2026-11-30 (docs/experiments/). The floor
    # must leave headroom for normal drift, or every nightly build fails.
    assert DEFAULT_MIN_TITLES <= 0.9 * 96_546
