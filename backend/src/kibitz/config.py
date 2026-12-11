"""Typed application settings, read once from environment variables.

Settings never read a .env file themselves: `just` and Docker Compose load `.env` into the
environment, and production injects real environment variables. One source, no surprises.
"""

from enum import StrEnum
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


class Settings(BaseSettings):
    """Every runtime knob. Keep `.env.example` in sync with this class."""

    model_config = SettingsConfigDict(extra="ignore", frozen=True)

    env: Environment = Environment.DEV
    log_level: str = "INFO"
    # Commit the running image was built from; set at docker build time.
    git_sha: str = "local"
    # Holds imdb.db (the title index) and raw downloads; a mounted volume in production.
    data_dir: Path = Path("data")
    # Claude model for the vision recognizer (evaluation only, for now).
    vision_model: str = "claude-opus-5-5"

    @property
    def is_prod(self) -> bool:
        return self.env is Environment.PROD

    @property
    def imdb_db_path(self) -> Path:
        return self.data_dir / "imdb.db"
