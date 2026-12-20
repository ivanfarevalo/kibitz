"""A tiny fake IMDb dataset covering every filter rule, written as real .tsv.gz files."""

import gzip
from pathlib import Path

N = "\\N"

BASICS = [
    ("tconst", "titleType", "primaryTitle", "originalTitle", "isAdult", "startYear", "endYear", "runtimeMinutes", "genres"),
    ("tt0903747", "tvSeries", "Breaking Bad", "Breaking Bad", "0", "2008", "2013", "49", "Crime,Drama,Thriller"),
    ("tt4574334", "tvSeries", "Stranger Things", "Stranger Things", "0", "2016", "2025", "51", "Drama,Fantasy,Horror"),
    ("tt0111161", "movie", "The Shawshank Redemption", "The Shawshank Redemption", "0", "1994", N, "142", "Drama"),
    ("tt6857112", "movie", "Us", "Us", "0", "2019", N, "116", "Horror,Mystery,Thriller"),
    ("tt9000001", "tvMiniSeries", "Us", "Us", "0", "2020", "2020", "60", "Drama"),
    ("tt0386676", "tvSeries", "The Office", "The Office", "0", "2005", "2013", "22", "Comedy"),
    ("tt0290978", "tvSeries", "The Office", "The Office", "0", "2001", "2003", "30", "Comedy"),
    ("tt0211915", "movie", "Amélie", "Le fabuleux destin d'Amélie Poulain", "0", "2001", N, "122", "Comedy,Romance"),
    ("tt6468322", "tvSeries", "La casa de papel", "La casa de papel", "0", "2017", "2021", "70", "Action,Crime"),
    ("tt1013752", "movie", "Fast & Furious", "Fast & Furious", "0", "2009", N, "107", "Action,Crime"),
    ("tt0245429", "movie", "千と千尋の神隠し", "千と千尋の神隠し", "0", "2001", N, "125", "Animation"),  # rescued by its US alias
    ("tt0000016", "tvSeries", "Fresh Show", "Fresh Show", "0", "2025", N, "50", "Drama"),  # recent: lower floor
    # Filtered out:
    ("tt0000010", "movie", "Adult Thing", "Adult Thing", "1", "2010", N, "90", "Adult"),
    ("tt0000011", "tvEpisode", "Pilot", "Pilot", "0", "2010", N, "45", "Drama"),
    ("tt0000012", "movie", "Obscure Film", "Obscure Film", "0", "2010", N, "90", N),
    ("tt0000013", "short", "A Short", "A Short", "0", "2010", N, "9", "Short"),
    ("tt0000014", "movie", "Unrated Film", "Unrated Film", "0", "2010", N, "90", "Drama"),
    ("tt0000015", "movie", "東京物語", "東京物語", "0", "1953", N, "136", "Drama"),  # no English alias
    ("tt0000017", "movie", "Fresh Flop", "Fresh Flop", "0", "2026", N, "90", "Drama"),  # recent, too few votes
]  # fmt: skip

RATINGS = [
    ("tconst", "averageRating", "numVotes"),
    ("tt0903747", "9.5", "2300000"),
    ("tt4574334", "8.6", "1400000"),
    ("tt0111161", "9.3", "3000000"),
    ("tt6857112", "6.8", "330000"),
    ("tt9000001", "7.1", "8000"),
    ("tt0386676", "9.0", "700000"),
    ("tt0290978", "8.5", "170000"),
    ("tt0211915", "8.3", "800000"),
    ("tt6468322", "8.2", "540000"),
    ("tt1013752", "6.5", "310000"),
    ("tt0245429", "8.6", "900000"),
    ("tt0000010", "5.0", "9000"),
    ("tt0000011", "8.0", "9000"),
    ("tt0000012", "6.0", "300"),  # below min_votes
    ("tt0000013", "7.0", "9000"),
    ("tt0000015", "8.1", "70000"),
    ("tt0000016", "7.5", "150"),  # recent, above the recent floor
    ("tt0000017", "4.0", "50"),  # recent, below it
    # tt0000014 has no rating at all
]

AKAS = [
    ("titleId", "ordering", "title", "region", "language", "types", "attributes", "isOriginalTitle"),
    ("tt6468322", "1", "La casa de papel", N, N, "original", N, "1"),
    ("tt6468322", "2", "Money Heist", "US", N, "imdbDisplay", N, "0"),
    ("tt6468322", "3", "Haus des Geldes", "DE", N, "imdbDisplay", N, "0"),  # not an English region
    ("tt6468322", "4", "Heist Project", "US", N, "working", N, "0"),  # working title: skipped
    ("tt0211915", "1", "Amelie", "GB", N, "imdbDisplay", N, "0"),  # normalises to the primary
    ("tt0211915", "2", "Amelie from Montmartre", "XWW", "en", "alternative", N, "0"),
    ("tt0245429", "1", "Spirited Away", "US", N, "imdbDisplay", N, "0"),
    ("tt0000012", "1", "Obscure Alias", "US", N, N, N, "0"),  # title not kept
]  # fmt: skip


def write_tsv_gz(path: Path, rows: list[tuple[str, ...]]) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.writelines("\t".join(row) + "\n" for row in rows)


def write_imdb_fixture(raw_dir: Path) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    write_tsv_gz(raw_dir / "title.basics.tsv.gz", BASICS)
    write_tsv_gz(raw_dir / "title.ratings.tsv.gz", RATINGS)
    write_tsv_gz(raw_dir / "title.akas.tsv.gz", AKAS)
    return raw_dir


# The first 12 data rows are kept (with the build's year pinned to FIXTURE_YEAR); everything
# after "Filtered out" is dropped.
FIXTURE_YEAR = 2026
KEPT_IDS = {row[0] for row in BASICS[1:13]}
