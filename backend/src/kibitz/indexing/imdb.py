"""Build the title index (SQLite + FTS5 trigram) from IMDb's non-commercial datasets.

Pipeline: download -> stream-parse ratings, basics, akas -> filter -> write `imdb.db.new`
-> sanity checks -> atomic swap to `imdb.db`. Idempotent: safe to rerun at any time. A failed
check never replaces the current index (fail loud on invariants).
"""

import csv
import gzip
import json
import logging
import sqlite3
import time
import urllib.request
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from kibitz.domain.models import TITLE_TYPES
from kibitz.domain.normalize import normalize

logger = logging.getLogger(__name__)

BASE_URL = "https://datasets.imdbws.com"
DATASETS = ("title.ratings", "title.basics", "title.akas")
SCHEMA_VERSION = 1
NULL = "\\N"
# Alternate titles worth matching for an English-language streaming catalogue.
ALIAS_REGIONS = frozenset({"US", "GB", "CA", "AU", "IE", "NZ", "XWW"})
# Reported in the build metadata so the min_votes choice is backed by numbers.
VOTE_THRESHOLDS: tuple[int, ...] = (100, 250, 500, 1000, 5000)
# A real build without these is broken: Breaking Bad, Stranger Things, The Shawshank Redemption.
# Sanity floor: ~17% below the 96.5k titles a 500-vote build had on 2026-11-30, so a
# truncated download or broken parse fails loudly while normal day-to-day drift passes.
DEFAULT_MIN_TITLES = 80_000
RECENT_MIN_VOTES = 100
KNOWN_TITLES = ("tt0903747", "tt4574334", "tt0111161")

SCHEMA = """
CREATE TABLE titles (
  imdb_id  TEXT PRIMARY KEY,
  title    TEXT NOT NULL,
  year     INTEGER,
  end_year INTEGER,
  type     TEXT NOT NULL CHECK (type IN ('movie','tvSeries','tvMiniSeries','tvMovie')),
  runtime  INTEGER,
  genres   TEXT,
  rating   REAL NOT NULL,
  votes    INTEGER NOT NULL
);
-- Every searchable name: the primary title, the original title and English-region aliases.
CREATE TABLE names (
  imdb_id    TEXT NOT NULL REFERENCES titles(imdb_id),
  norm_title TEXT NOT NULL,
  is_primary INTEGER NOT NULL,
  PRIMARY KEY (imdb_id, norm_title)
) WITHOUT ROWID;
CREATE VIRTUAL TABLE names_fts USING fts5(
  norm_title, imdb_id UNINDEXED, is_primary UNINDEXED, tokenize = 'trigram'
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class BuildError(Exception):
    """The build produced something unusable; the existing index was left in place."""


@dataclass(frozen=True, slots=True)
class BuildConfig:
    raw_dir: Path
    out_path: Path
    min_votes: int = 500
    # New releases haven't had time to collect votes: titles that started this year or last
    # (`recent_years`) need only `recent_min_votes`. Set it to `min_votes` to turn this off.
    recent_min_votes: int = RECENT_MIN_VOTES
    recent_years: int = 2
    this_year: int | None = None  # None: the build date's year (tests pin it)
    min_titles: int = DEFAULT_MIN_TITLES
    required_ids: tuple[str, ...] = KNOWN_TITLES
    download: bool = True
    max_age_hours: float = 20.0  # reuse downloads younger than this (IMDb refreshes daily)


@dataclass(slots=True)
class BuildReport:
    titles: int = 0
    recent_titles: int = 0  # kept only thanks to the lower floor for new releases
    names: int = 0
    skipped_unnormalisable: int = 0
    titles_at_votes: dict[int, int] = field(default_factory=dict[int, int])
    seconds: dict[str, float] = field(default_factory=dict[str, float])
    db_megabytes: float = 0.0


@dataclass(frozen=True, slots=True)
class _TitleRow:
    imdb_id: str
    title: str
    year: int | None
    end_year: int | None
    type: str
    runtime: int | None
    genres: str | None
    rating: float
    votes: int


# ------------------------------------------------------------------ download


def download(raw_dir: Path, max_age_hours: float) -> None:
    """Fetch each dataset unless a fresh enough copy exists. Writes atomically."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name in DATASETS:
        path = raw_dir / f"{name}.tsv.gz"
        if path.exists() and (time.time() - path.stat().st_mtime) / 3600 < max_age_hours:
            logger.info("reusing %s", path.name)
            continue
        url = f"{BASE_URL}/{name}.tsv.gz"
        logger.info("downloading %s", url)
        partial = path.with_suffix(".partial")
        request = urllib.request.Request(url, headers={"User-Agent": "kibitz-index-builder"})  # noqa: S310
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:  # noqa: S310 - fixed https URL
            while chunk := response.read(1 << 20):
                out.write(chunk)
        partial.replace(path)


# ------------------------------------------------------------------ parse


def _rows(path: Path) -> Iterator[list[str]]:
    """Rows of an IMDb .tsv.gz, header skipped. IMDb TSVs are unquoted; '\\N' means null."""
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)
        next(reader, None)
        yield from reader


def _int(value: str) -> int | None:
    return None if value == NULL else int(value)


def load_ratings(path: Path, floor: int) -> dict[str, tuple[float, int]]:
    """imdb_id -> (rating, votes) for titles with at least `floor` votes."""
    ratings: dict[str, tuple[float, int]] = {}
    for imdb_id, rating, votes in _rows(path):
        if int(votes) >= floor:
            ratings[imdb_id] = (float(rating), int(votes))
    return ratings


def load_titles(
    path: Path,
    ratings: dict[str, tuple[float, int]],
    min_votes: int,
    report: BuildReport,
    recent: tuple[int, int] | None = None,
) -> tuple[dict[str, _TitleRow], dict[str, dict[str, bool]]]:
    """Kept titles and their names (norm_title -> is_primary).

    `recent` is (since_year, min_votes): titles starting in or after since_year need only that
    many votes.
    """
    titles: dict[str, _TitleRow] = {}
    names: dict[str, dict[str, bool]] = {}
    at_votes = dict.fromkeys(VOTE_THRESHOLDS, 0)
    for row in _rows(path):
        imdb_id, type_, primary, original, adult, start, end, runtime, genres = row
        if type_ not in TITLE_TYPES or adult == "1" or imdb_id not in ratings:
            continue
        rating, votes = ratings[imdb_id]
        for threshold in VOTE_THRESHOLDS:
            if votes >= threshold:
                at_votes[threshold] += 1
        if votes < min_votes:
            start_year = _int(start)
            if not (
                recent and start_year is not None and start_year >= recent[0] and votes >= recent[1]
            ):
                continue
            report.recent_titles += 1
        titles[imdb_id] = _TitleRow(
            imdb_id, primary, _int(start), _int(end), type_, _int(runtime),
            None if genres == NULL else genres, rating, votes,
        )  # fmt: skip
        # A non-Latin primary title normalises to "": kept for now, an English alias may rescue it.
        title_names: dict[str, bool] = {}
        if norm_primary := normalize(primary):
            title_names[norm_primary] = True
        if norm_original := normalize(original):
            title_names.setdefault(norm_original, False)
        names[imdb_id] = title_names
    report.titles_at_votes = at_votes
    return titles, names


def load_aliases(
    path: Path, titles: dict[str, _TitleRow], names: dict[str, dict[str, bool]]
) -> None:
    """Add English-region alternate titles to `names`, in place.

    A title whose primary name has no Latin text (e.g. Japanese) takes its first English alias
    as both its display title and its primary searchable name.
    """
    for imdb_id, _ordering, title, region, language, types, _attrs, _original in _rows(path):
        title_names = names.get(imdb_id)
        if title_names is None or "working" in types:
            continue
        if (region in ALIAS_REGIONS or language == "en") and (norm := normalize(title)):
            if not any(title_names.values()):
                titles[imdb_id] = replace(titles[imdb_id], title=title)
                title_names[norm] = True
            else:
                title_names.setdefault(norm, False)


def drop_nameless(
    titles: dict[str, _TitleRow], names: dict[str, dict[str, bool]], report: BuildReport
) -> None:
    """Remove titles that ended up with no searchable name at all."""
    for imdb_id in [i for i, n in names.items() if not n]:
        del titles[imdb_id], names[imdb_id]
        report.skipped_unnormalisable += 1


# ------------------------------------------------------------------ write + check


def write_db(path: Path, titles: dict[str, _TitleRow], names: dict[str, dict[str, bool]]) -> None:
    path.unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode = OFF")  # a scratch file: no need for crash safety
        conn.execute("PRAGMA synchronous = OFF")
        conn.executescript(SCHEMA)
        with conn:
            conn.executemany(
                "INSERT INTO titles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tuple(asdict(t).values()) for t in titles.values()),
            )
            conn.executemany(
                "INSERT INTO names VALUES (?, ?, ?)",
                (
                    (imdb_id, norm, int(is_primary))
                    for imdb_id, title_names in names.items()
                    for norm, is_primary in title_names.items()
                ),
            )
            conn.execute("CREATE INDEX names_by_norm ON names (norm_title)")
            conn.execute(
                "INSERT INTO names_fts (norm_title, imdb_id, is_primary) "
                "SELECT norm_title, imdb_id, is_primary FROM names"
            )
        conn.execute("INSERT INTO names_fts (names_fts) VALUES ('optimize')")
        conn.commit()  # sqlite3 opened an implicit transaction; VACUUM can't run inside one
        conn.execute("VACUUM")
    finally:
        conn.close()


def write_meta(path: Path, report: BuildReport, config: BuildConfig) -> None:
    meta = {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "schema_version": str(SCHEMA_VERSION),
        "source": BASE_URL,
        "min_votes": str(config.min_votes),
        "recent_min_votes": str(config.recent_min_votes),
        "recent_since": str(_recent_since(config)),
        "title_count": str(report.titles),
        "name_count": str(report.names),
        "titles_at_votes": json.dumps(report.titles_at_votes),
    }
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())


def check(path: Path, config: BuildConfig) -> None:
    """Fail loudly if the new index looks wrong. Runs before the swap."""
    with closing(sqlite3.connect(path)) as conn:
        count = conn.execute("SELECT count(*) FROM titles").fetchone()[0]
        if count < config.min_titles:
            raise BuildError(f"only {count} titles, expected at least {config.min_titles}")
        for imdb_id in config.required_ids:
            if (
                conn.execute("SELECT 1 FROM titles WHERE imdb_id = ?", (imdb_id,)).fetchone()
                is None
            ):
                raise BuildError(f"required title {imdb_id} is missing")
        fts_hits = conn.execute(
            "SELECT count(*) FROM names_fts WHERE names_fts MATCH ?", ('"the"',)
        ).fetchone()[0]
        if count and not fts_hits:
            raise BuildError("full-text index is empty")


# ------------------------------------------------------------------ orchestrate


def _recent_since(config: BuildConfig) -> int:
    this_year = config.this_year if config.this_year is not None else datetime.now(UTC).year
    return this_year - config.recent_years + 1


def build_index(config: BuildConfig) -> BuildReport:
    report = BuildReport()
    started = time.perf_counter()

    def lap(stage: str) -> None:
        nonlocal started
        now = time.perf_counter()
        report.seconds[stage] = round(now - started, 1)
        started = now

    if config.download:
        download(config.raw_dir, config.max_age_hours)
        lap("download")

    floor = min((*VOTE_THRESHOLDS, config.min_votes, config.recent_min_votes))
    ratings = load_ratings(config.raw_dir / "title.ratings.tsv.gz", floor)
    lap("ratings")
    recent = (_recent_since(config), config.recent_min_votes)
    titles, names = load_titles(
        config.raw_dir / "title.basics.tsv.gz", ratings, config.min_votes, report, recent
    )
    lap("basics")
    load_aliases(config.raw_dir / "title.akas.tsv.gz", titles, names)
    drop_nameless(titles, names, report)
    lap("akas")
    report.titles = len(titles)
    report.names = sum(len(n) for n in names.values())

    config.out_path.parent.mkdir(parents=True, exist_ok=True)
    scratch = config.out_path.with_suffix(".db.new")
    try:
        write_db(scratch, titles, names)
        write_meta(scratch, report, config)
        check(scratch, config)
    except BaseException:
        scratch.unlink(missing_ok=True)
        raise
    lap("write")
    scratch.replace(config.out_path)  # atomic: readers see the old file or the new one
    report.db_megabytes = round(config.out_path.stat().st_size / 1e6, 1)
    logger.info("built %s: %d titles, %d names", config.out_path, report.titles, report.names)
    return report
