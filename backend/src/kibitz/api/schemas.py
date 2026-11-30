"""Pydantic request/response models: the single source of truth for the API contract."""

from typing import Literal

from pydantic import BaseModel

from kibitz.config import Environment


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    git_sha: str
    env: Environment


class ErrorDetail(BaseModel):
    code: str  # stable snake_case, e.g. "image_too_large"
    message: str


class ErrorResponse(BaseModel):
    """Every error response has this shape: {"error": {"code": ..., "message": ...}}."""

    error: ErrorDetail
