"""Small builders for domain objects in tests."""

from kibitz.domain.models import Candidate, Title, TitleType
from kibitz.domain.normalize import normalize


def make_title(
    imdb_id: str = "tt0000001",
    title: str = "Some Title",
    *,
    year: int | None = 2020,
    votes: int = 10_000,
    rating: float = 7.0,
    type_: TitleType = "movie",
) -> Title:
    return Title(
        imdb_id=imdb_id,
        title=title,
        year=year,
        end_year=None,
        type=type_,
        runtime=100,
        genres=("Drama",),
        rating=rating,
        votes=votes,
    )


def candidate(
    title: Title, matched_text: str | None = None, *, is_primary: bool = True
) -> Candidate:
    return Candidate(
        title=title,
        matched_text=matched_text or normalize(title.title),
        is_primary=is_primary,
    )
