"""Pydantic request/response models: the single source of truth for the API contract."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from kibitz.config import Environment
from kibitz.domain.models import Match, TitleType


class Health(BaseModel):
    status: Literal["ok", "degraded"]  # degraded: running, but the title index is unavailable
    version: str
    git_sha: str
    env: Environment
    imdb_titles: int
    imdb_built_at: datetime | None


class Ratings(BaseModel):
    imdb: float | None
    imdb_votes: int | None


class TitleMatch(BaseModel):
    imdb_id: str = Field(pattern=r"^tt\d+$")
    title: str
    year: int | None
    type: TitleType
    confidence: float = Field(ge=0, le=1)
    matched_name: str = Field(description="The normalised title or alias that matched.")
    ratings: Ratings

    @classmethod
    def from_match(cls, match: Match) -> "TitleMatch":
        title = match.title
        return cls(
            imdb_id=title.imdb_id,
            title=title.title,
            year=title.year,
            type=title.type,
            confidence=match.confidence,
            matched_name=match.matched_text,
            ratings=Ratings(imdb=title.rating, imdb_votes=title.votes),
        )


class ErrorDetail(BaseModel):
    code: str  # stable snake_case, e.g. "image_too_large"
    message: str


class ErrorResponse(BaseModel):
    """Every error response has this shape: {"error": {"code": ..., "message": ...}}."""

    error: ErrorDetail
