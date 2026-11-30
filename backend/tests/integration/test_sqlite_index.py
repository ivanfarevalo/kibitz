from pathlib import Path

import pytest

from kibitz.adapters.sqlite_index import SqliteTitleIndex, trigram_query
from kibitz.domain.errors import IndexUnavailableError


@pytest.fixture
def index(fixture_data_dir: Path) -> SqliteTitleIndex:
    return SqliteTitleIndex(fixture_data_dir / "imdb.db")


def test_trigram_query() -> None:
    assert trigram_query("dune") == '"dun" OR "une"'
    assert trigram_query("aaaa") == '"aaa"'  # deduplicated
    assert trigram_query("us") is None


def test_search_finds_exact_and_fuzzy(index: SqliteTitleIndex) -> None:
    ids = {c.title.imdb_id for c in index.search("stranger thngs", limit=10)}
    assert "tt4574334" in ids


def test_search_short_title_uses_exact_lookup(index: SqliteTitleIndex) -> None:
    hits = index.search("us", limit=10)
    assert {c.title.imdb_id for c in hits} == {"tt6857112", "tt9000001"}
    assert {c.matched_text for c in hits} == {"us"}


def test_search_matches_aliases(index: SqliteTitleIndex) -> None:
    hits = index.search("money heist", limit=10)
    alias = [c for c in hits if c.matched_text == "money heist"]
    assert [(c.title.imdb_id, c.is_primary) for c in alias] == [("tt6468322", False)]


def test_search_nothing(index: SqliteTitleIndex) -> None:
    assert index.search("zz", limit=10) == []


def test_get(index: SqliteTitleIndex) -> None:
    title = index.get("tt0903747")
    assert title is not None
    assert title.title == "Breaking Bad"
    assert title.genres == ("Crime", "Drama", "Thriller")
    assert index.get("tt0000000") is None


def test_info(index: SqliteTitleIndex) -> None:
    info = index.info()
    assert info is not None
    assert info.title_count == 11
    assert info.schema_version == 1


def test_missing_file(tmp_path: Path) -> None:
    index = SqliteTitleIndex(tmp_path / "nope.db")
    assert index.info() is None
    with pytest.raises(IndexUnavailableError):
        index.search("anything", limit=5)


def test_index_is_opened_read_only(index: SqliteTitleIndex, fixture_data_dir: Path) -> None:
    import sqlite3

    with index._connect() as conn, pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM titles")
