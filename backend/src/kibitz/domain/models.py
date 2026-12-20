"""Domain objects: plain frozen dataclasses, no I/O."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

TitleType = Literal["movie", "tvSeries", "tvMiniSeries", "tvMovie"]
TITLE_TYPES: frozenset[str] = frozenset({"movie", "tvSeries", "tvMiniSeries", "tvMovie"})

# What a screen or a reader can tell apart: a streaming UI says "Show" or "Movie", not "tvMovie".
TitleKind = Literal["movie", "series"]
SERIES_TYPES: frozenset[str] = frozenset({"tvSeries", "tvMiniSeries"})


def kind_of(title_type: str) -> TitleKind:
    return "series" if title_type in SERIES_TYPES else "movie"


@dataclass(frozen=True, slots=True)
class Title:
    """One movie or show from the title index, with its IMDb rating."""

    imdb_id: str  # 'tt0903747'
    title: str
    year: int | None
    end_year: int | None
    type: TitleType
    runtime: int | None  # minutes
    genres: tuple[str, ...]
    rating: float
    votes: int


@dataclass(frozen=True, slots=True)
class Candidate:
    """A title the index returned for a query, and which of its names matched."""

    title: Title
    matched_text: str  # normalised primary title or alias
    is_primary: bool  # True if matched_text is the title's main name, False for an alias


@dataclass(frozen=True, slots=True)
class Match:
    """A scored candidate. `similarity` decides acceptance; `rank_score` orders candidates."""

    title: Title
    matched_text: str
    similarity: float  # 0-100 text similarity, after any year penalty
    rank_score: float  # similarity + popularity and year boosts

    @property
    def confidence(self) -> float:
        return round(max(0.0, min(1.0, self.similarity / 100)), 3)


@dataclass(frozen=True, slots=True)
class IndexInfo:
    """Build metadata for the title index."""

    title_count: int
    name_count: int  # primary titles + aliases
    built_at: datetime
    min_votes: int
    schema_version: int
