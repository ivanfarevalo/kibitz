"""The index build: filters, aliases, sanity checks and the atomic swap."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from imdb_fixture import FIXTURE_YEAR, KEPT_IDS, write_imdb_fixture

from kibitz.indexing.imdb import BuildConfig, BuildError, build_index


def _query(db: Path, sql: str, *params: object) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(db)) as conn:
        return conn.execute(sql, params).fetchall()


def _config(tmp_path: Path, **overrides: object) -> BuildConfig:
    raw = write_imdb_fixture(tmp_path / "raw")
    base: dict[str, object] = {
        "raw_dir": raw,
        "out_path": tmp_path / "imdb.db",
        "min_titles": 1,
        "required_ids": (),
        "download": False,
        "this_year": FIXTURE_YEAR,
    }
    return BuildConfig(**{**base, **overrides})  # type: ignore[arg-type]


def test_keeps_only_rated_feature_titles(fixture_data_dir: Path) -> None:
    ids = {row[0] for row in _query(fixture_data_dir / "imdb.db", "SELECT imdb_id FROM titles")}
    # Adult, episode, short, unrated, below-min-votes and nameless titles are all dropped.
    assert ids == KEPT_IDS


def test_title_row_contents(fixture_data_dir: Path) -> None:
    row = _query(fixture_data_dir / "imdb.db", "SELECT * FROM titles WHERE imdb_id = 'tt0903747'")
    assert row == [
        (
            "tt0903747",
            "Breaking Bad",
            2008,
            2013,
            "tvSeries",
            49,
            "Crime,Drama,Thriller",
            9.5,
            2300000,
        )
    ]


def test_aliases_are_english_and_not_working_titles(fixture_data_dir: Path) -> None:
    names = {
        row[0]
        for row in _query(
            fixture_data_dir / "imdb.db", "SELECT norm_title FROM names WHERE imdb_id = 'tt6468322'"
        )
    }
    assert names == {"la casa de papel", "money heist"}


def test_original_title_is_searchable(fixture_data_dir: Path) -> None:
    rows = _query(
        fixture_data_dir / "imdb.db",
        "SELECT norm_title, is_primary FROM names WHERE imdb_id = 'tt0211915' ORDER BY norm_title",
    )
    assert rows == [
        ("amelie", 1),
        ("amelie from montmartre", 0),
        ("le fabuleux destin damelie poulain", 0),
    ]


def test_non_latin_title_is_rescued_by_english_alias(fixture_data_dir: Path) -> None:
    db = fixture_data_dir / "imdb.db"
    assert _query(db, "SELECT title FROM titles WHERE imdb_id = 'tt0245429'") == [
        ("Spirited Away",)
    ]
    assert _query(db, "SELECT norm_title, is_primary FROM names WHERE imdb_id = 'tt0245429'") == [
        ("spirited away", 1)
    ]


def test_fts_index_covers_every_name(fixture_data_dir: Path) -> None:
    db = fixture_data_dir / "imdb.db"
    names = _query(db, "SELECT count(*) FROM names")[0][0]
    fts = _query(db, "SELECT count(*) FROM names_fts")[0][0]
    assert names == fts > 0


def test_metadata(fixture_data_dir: Path) -> None:
    meta = dict(_query(fixture_data_dir / "imdb.db", "SELECT key, value FROM meta"))
    assert meta["schema_version"] == "1"
    assert meta["min_votes"] == "500"
    assert (meta["recent_min_votes"], meta["recent_since"]) == ("100", str(FIXTURE_YEAR - 1))
    assert int(meta["title_count"]) == len(KEPT_IDS)
    at_votes = json.loads(meta["titles_at_votes"])
    assert at_votes["100"] >= at_votes["500"] >= at_votes["5000"]


def test_report(tmp_path: Path) -> None:
    report = build_index(_config(tmp_path))
    assert report.titles == len(KEPT_IDS)
    assert report.skipped_unnormalisable == 1  # the Japanese title with no English alias
    assert set(report.seconds) == {"ratings", "basics", "akas", "write"}


def test_too_few_titles_fails_and_keeps_the_existing_index(tmp_path: Path) -> None:
    out = tmp_path / "imdb.db"
    out.write_bytes(b"previous index")
    with pytest.raises(BuildError, match="expected at least"):
        build_index(_config(tmp_path, min_titles=1000))
    assert out.read_bytes() == b"previous index"
    assert not (tmp_path / "imdb.db.new").exists()


def test_missing_required_title_fails(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="tt9999999"):
        build_index(_config(tmp_path, required_ids=("tt9999999",)))


def test_rebuild_is_idempotent(tmp_path: Path) -> None:
    config = _config(tmp_path)
    first = build_index(config)
    second = build_index(config)
    assert (first.titles, first.names) == (second.titles, second.names)


def test_recent_titles_need_fewer_votes(tmp_path: Path) -> None:
    report = build_index(_config(tmp_path))
    ids = {row[0] for row in _query(tmp_path / "imdb.db", "SELECT imdb_id FROM titles")}
    assert "tt0000016" in ids  # 2025, 150 votes: recent enough
    assert "tt0000017" not in ids  # 2026, 50 votes: below even the recent floor
    assert report.recent_titles == 1


def test_recent_floor_moves_with_the_year(tmp_path: Path) -> None:
    build_index(_config(tmp_path, this_year=FIXTURE_YEAR + 2))
    ids = {row[0] for row in _query(tmp_path / "imdb.db", "SELECT imdb_id FROM titles")}
    assert "tt0000016" not in ids  # no longer recent: needs the full 500 votes


def test_recent_floor_can_be_turned_off(tmp_path: Path) -> None:
    report = build_index(_config(tmp_path, recent_min_votes=500))
    assert report.recent_titles == 0
