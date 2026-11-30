"""Route handlers, mounted under /api/v1."""

from typing import Annotated, Any

from fastapi import APIRouter, Query

from kibitz import __version__
from kibitz.api.deps import LookupServiceDep, SettingsDep, TitleIndexDep
from kibitz.api.schemas import ErrorResponse, Health, TitleMatch

router = APIRouter()

_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "No confident match"},
    503: {"model": ErrorResponse, "description": "Title index unavailable"},
}


@router.get("/health", tags=["ops"])
def health(settings: SettingsDep, index: TitleIndexDep) -> Health:
    """Liveness, build info and title-index status ("degraded" if the index is missing)."""
    info = index.info()
    return Health(
        status="ok" if info else "degraded",
        version=__version__,
        git_sha=settings.git_sha,
        env=settings.env,
        imdb_titles=info.title_count if info else 0,
        imdb_built_at=info.built_at if info else None,
    )


# Plain `def` (not async): SQLite and fuzzy scoring are blocking, so FastAPI runs this in
# its threadpool instead of on the event loop.
@router.get("/lookup", tags=["titles"], responses=_ERRORS)
def lookup(
    service: LookupServiceDep,
    title: Annotated[str, Query(min_length=1, max_length=200, examples=["Stranger Things"])],
    year: Annotated[int | None, Query(ge=1870, le=2100)] = None,
) -> TitleMatch:
    """Best confident title match for free text, with its IMDb rating."""
    return TitleMatch.from_match(service.lookup(title, year))
