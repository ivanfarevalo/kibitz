"""TitleIndex backed by the SQLite file that `kibitz.indexing` builds.

Opens a short-lived read-only connection per call: connections are cheap (~0.1 ms), it is
thread-safe without locking, and a nightly atomic swap of the file is picked up automatically.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from kibitz.domain.errors import IndexUnavailableError
from kibitz.domain.models import Candidate, IndexInfo, Title, TitleType

_TITLE_COLUMNS = "imdb_id, title, year, end_year, type, runtime, genres, rating, votes"


def trigram_query(query: str) -> str | None:
    """An FTS5 MATCH expression: any of the query's trigrams. None if shorter than 3 chars.

    `query` is normalised (only [a-z0-9 ]), so quoting each trigram is injection-safe.
    """
    grams = dict.fromkeys(query[i : i + 3] for i in range(len(query) - 2))
    return " OR ".join(f'"{gram}"' for gram in grams) if grams else None


def _row_to_title(row: sqlite3.Row) -> Title:
    type_: TitleType = row["type"]
    return Title(
        imdb_id=row["imdb_id"],
        title=row["title"],
        year=row["year"],
        end_year=row["end_year"],
        type=type_,
        runtime=row["runtime"],
        genres=tuple(row["genres"].split(",")) if row["genres"] else (),
        rating=row["rating"],
        votes=row["votes"],
    )


class SqliteTitleIndex:
    def __init__(self, path: Path) -> None:
        self._path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if not self._path.is_file():
            raise IndexUnavailableError("The title index has not been built yet.")
        uri = f"{self._path.resolve().as_uri()}?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True)
        except sqlite3.Error as exc:
            raise IndexUnavailableError("The title index could not be opened.") from exc
        conn.row_factory = sqlite3.Row
        with closing(conn):
            yield conn

    def search(self, query: str, limit: int) -> list[Candidate]:
        with self._connect() as conn:
            # Exact name matches first: catches very short titles ("Us") trigrams can't.
            hits: dict[tuple[str, str], bool] = {
                (row["imdb_id"], row["norm_title"]): bool(row["is_primary"])
                for row in conn.execute(
                    "SELECT imdb_id, norm_title, is_primary FROM names WHERE norm_title = ?",
                    (query,),
                )
            }
            match_expr = trigram_query(query)
            if match_expr:
                rows = conn.execute(
                    "SELECT imdb_id, norm_title, is_primary FROM names_fts "
                    "WHERE names_fts MATCH ? "
                    "ORDER BY rank LIMIT ?",
                    (match_expr, limit),
                )
                for row in rows:
                    hits.setdefault((row["imdb_id"], row["norm_title"]), bool(row["is_primary"]))
            titles = self._titles(conn, {imdb_id for imdb_id, _ in hits})
        return [
            Candidate(titles[imdb_id], norm, is_primary)
            for (imdb_id, norm), is_primary in hits.items()
            if imdb_id in titles
        ]

    def get(self, imdb_id: str) -> Title | None:
        with self._connect() as conn:
            return self._titles(conn, {imdb_id}).get(imdb_id)

    def info(self) -> IndexInfo | None:
        try:
            with self._connect() as conn:
                meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        except (IndexUnavailableError, sqlite3.Error):
            return None
        return IndexInfo(
            title_count=int(meta["title_count"]),
            name_count=int(meta["name_count"]),
            built_at=datetime.fromisoformat(meta["built_at"]),
            min_votes=int(meta["min_votes"]),
            schema_version=int(meta["schema_version"]),
        )

    @staticmethod
    def _titles(conn: sqlite3.Connection, imdb_ids: set[str]) -> dict[str, Title]:
        if not imdb_ids:
            return {}
        placeholders = ",".join("?" * len(imdb_ids))
        sql = f"SELECT {_TITLE_COLUMNS} FROM titles WHERE imdb_id IN ({placeholders})"  # noqa: S608 - placeholders only
        return {row["imdb_id"]: _row_to_title(row) for row in conn.execute(sql, tuple(imdb_ids))}
